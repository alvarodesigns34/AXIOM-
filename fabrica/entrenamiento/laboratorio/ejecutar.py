"""Ejecuta el plan T1 integrado, o un fixture generado para F0."""
import argparse
from collections import Counter
import json
import re
import resource
import subprocess
import platform
from dataclasses import asdict
from pathlib import Path
from statistics import median
from time import process_time, monotonic

import numpy as np

from calibracion import ajustar_politica, cruzar
from exportacion import afine, exportar, predecir_json
from metodos import ajustar
from metricas import elegible, medir, pesos_mezcla
import paquetes
from paquetes import DESCONOCIDO, RAIZ, cargar, distribucion, exigir_fase, recepcion_integrada, registro, validar_uso
from receta import LOCAL, SALIDA, artefacto, axiom3, entorno, escribir_json, exigir_ruta, leer_json

CARPETA = Path(__file__).resolve().parent
PLAN = CARPETA / "plan-f2.json"
CRITERIOS = RAIZ / "fabrica/evaluacion/criterios.json"
DETERMINISTAS = {"prototipos", "1-nn", "k-nn", "lineal"}
RECEPCION_T1B = "coordinacion/solicitudes/claude-20261205-recepcion-t1b.json"
CERTIFICACION_T1B = "coordinacion/solicitudes/claude-20261205-certificacion-t1b.md"


RECEPCION_T1D = "coordinacion/solicitudes/claude-20261205-recepcion-t1d.json"
CERTIFICACION_T1D = "coordinacion/solicitudes/claude-20261205-certificacion-t1d.md"
# Versión del plan -> (recepción, certificación, versión de la recepción, origen, hito).
CORRIDAS = {
    **{v: (RECEPCION_T1B, CERTIFICACION_T1B, "1.1.0", "fabrica/evaluacion/registro-t1b/", "F2-T1b")
       for v in ("0.4.0", "0.5.0", "0.6.0")},
    "0.7.0": (RECEPCION_T1D, CERTIFICACION_T1D, "1.2.0", "fabrica/evaluacion/registro-t1d/", "F2-T1d"),
    "0.8.0": (RECEPCION_T1D, CERTIFICACION_T1D, "1.2.0", "fabrica/evaluacion/registro-t1d/", "F2-T2"),
    "0.9.0": (RECEPCION_T1D, CERTIFICACION_T1D, "1.2.0", "fabrica/evaluacion/registro-t1d/", "F2-T2"),
}


def autorizar_t1b(plan, recepcion):
    exigir_fase("F2", "Entrenamiento T1b")
    if plan["version"] not in CORRIDAS or recepcion != CORRIDAS[plan["version"]][0]:
        raise PermissionError("El plan requiere su recepción certificada específica")
    _, certificacion, version_recepcion, origen, id_hito = CORRIDAS[plan["version"]]
    for ruta in (PLAN.relative_to(RAIZ).as_posix(), certificacion, "coordinacion/hitos.json"):
        integrado = subprocess.check_output(["git", "show", f"origin/axiom3/integracion:{ruta}"], cwd=RAIZ)
        if integrado != (RAIZ / ruta).read_bytes():
            raise PermissionError(f"T1b requiere que {ruta} coincida con integración")
    if plan != leer_json(PLAN):
        raise PermissionError("La ejecución T1b debe usar el plan íntegro")
    e = recepcion_integrada(recepcion, "F2-T1")
    if (e.get("version") != version_recepcion or e.get("certificacion") != certificacion
            or e.get("origen_archivos") != origen):
        raise PermissionError(f"La recepción integrada no es la certificación {version_recepcion}")
    hito = next(h for h in leer_json(RAIZ / "coordinacion/hitos.json")["hitos"] if h["id"] == id_hito)
    if (recepcion not in hito["criterios"] or not hito.get("autorizacion")):
        raise PermissionError("Falta la autorización integrada para la corrida T1b")
    return e


def pesos_presentes(dominio, desconocidas, mezcla):
    """Pesos de la mezcla (plan 0.5.0). Con los tres estratos presentes coincide con `pesos_mezcla`; si en un
    subconjunto falta alguno (fixtures o pliegues pequeños), la mezcla se renormaliza entre los presentes."""
    estratos = {"vocabulario": dominio, "fuera_vocabulario": ~dominio & ~desconocidas, "desconocido": desconocidas}
    if all(f.any() for f in estratos.values()):
        return pesos_mezcla(dominio, desconocidas, mezcla)
    total = sum(mezcla[k] for k, f in estratos.items() if f.any())
    peso = np.zeros(len(dominio), dtype=float)
    for k, f in estratos.items():
        if f.any():
            peso[f] = len(peso) * mezcla[k] / total / f.sum()
    return peso


def guardar_modelo(ruta, modelo):
    parametros = dict(modelo.parametros)
    if "grupos" in parametros:
        for i, grupo in enumerate(parametros.pop("grupos")):
            parametros[f"prototipos_{i}"] = grupo
    np.savez(ruta, metodo=modelo.metodo, clases=modelo.clases, centros=modelo.centros, **parametros)


def separar(paquete, nombre, campo_grupo="grupo"):
    # La ordenación canónica evita que cambien las semillas al reempaquetar.
    orden = sorted(paquete.indices(nombre), key=lambda i: paquete.filas[i]["id"])
    filas = [paquete.filas[i] for i in orden]
    return (paquete.vectores[orden], np.array([f["clase"] for f in filas]),
            np.array([f'{f["conjunto"]}/{f.get(campo_grupo, f["grupo"])}' for f in filas]))


def ejecutar(paquete, destino, plan, *, fixture=False, probar_exportacion=False):
    negativos_regla = plan.get("negativos_lineal")
    mezcla = plan.get("mezcla_interna")
    if negativos_regla is not None and not fixture:
        evidencia = autorizar_t1b(plan, paquete.identidad.get("recepcion"))
        if paquete.identidad.get("registro_sha256") != evidencia["digests"]:
            raise PermissionError("El paquete vectorial no corresponde al registro certificado de T1b")
    inicio, reloj = process_time(), monotonic()
    hijos_antes = resource.getrusage(resource.RUSAGE_CHILDREN)
    criterios = leer_json(CRITERIOS)["T1"]
    if plan["criterios_t1_version"] != criterios["version"]:
        raise ValueError("El prerregistro debe corresponder a la versión vigente de T1")
    # Plan 0.3.0: el umbral de abstención se fija con el límite inferior de Wilson ≥ min_precision. Solo afecta a la
    # elección del umbral; el filtro interno y la aceptación siguen usando los criterios T1 sin cambios.
    criterios_umbral = dict(criterios)
    if plan.get("umbral") == "wilson-precision":
        criterios_umbral["min_wilson_precision"] = max(criterios["min_wilson_precision"], criterios["min_precision"])
    # Plan 0.9.0: el umbral de abstención exige en calibración un límite de Wilson más alto (margen frente a desconocidos
    # de clases nuevas). Los criterios de aceptación y el filtro interno no cambian.
    if plan.get("umbral_objetivo") is not None:
        criterios_umbral["min_wilson_precision"] = max(criterios_umbral["min_wilson_precision"], plan["umbral_objetivo"])
    elif plan.get("umbral") is not None:
        raise ValueError("Regla de umbral desconocida en el plan")
    destino.mkdir(parents=True, exist_ok=False)
    procedencia = entorno(("numpy", "onnx", "onnxruntime", "jsonschema"), plan["semillas"])
    with Path("/proc/cpuinfo").open(encoding="utf-8") as cpuinfo:
        procedencia["cpu"] = next((l.split(":", 1)[1].strip() for l in cpuinfo
                                   if l.startswith("model name")), platform.processor())
    if probar_exportacion and not fixture:
        raise ValueError("La exportación de humo requiere un fixture")
    universo = None if fixture else {c["id"] for c in axiom3.clases_activas()}
    x, y, grupos = separar(paquete, "entrenamiento", campo_grupo="instancia_fisica")
    fuera = Counter()
    negativos = None
    cuenta_negativos = Counter()
    vocabulario = paquete.identidad.get("vocabulario")
    if not fixture or vocabulario is not None:
        if plan.get("vocabulario") != "registro_certificado":
            raise ValueError("El plan debe obtener el vocabulario del registro")
        seleccion = np.isin(y, vocabulario)
        origen_negativo = ("fixture/" if fixture and paquete.identidad.get("formato") == "fixture"
                           else "openimages-v7/")
        # Plan 0.7.0: los desconocidos de entrenamiento también empujan a la abstención, con la misma pérdida.
        admitidos = (np.ones(len(y), dtype=bool) if plan.get("negativos_desconocidos", False)
                     else y != DESCONOCIDO)
        para_negativos = (~seleccion & admitidos & np.char.startswith(grupos, origen_negativo)
                          if negativos_regla is not None else np.zeros(len(y), dtype=bool))
        if negativos_regla is not None:
            etiquetas_neg = y
            if plan.get("negativos_desconocidos", False):
                # Cada clase de origen de un desconocido cuenta como una clase en el equilibrado de la pérdida.
                orden = sorted(paquete.indices("entrenamiento"), key=lambda i: paquete.filas[i]["id"])
                origen = np.array([f'{DESCONOCIDO}:{paquete.filas[i].get("clase_origen", "")}' for i in orden])
                etiquetas_neg = np.where(y == DESCONOCIDO, origen, y)
            negativos = (x[para_negativos], etiquetas_neg[para_negativos], grupos[para_negativos])
            cuenta_negativos = Counter(negativos[1].tolist())
        fuera = Counter(y[~seleccion & ~para_negativos].tolist())
        x, y, grupos = x[seleccion], y[seleccion], grupos[seleccion]
    xc, yc, gc = separar(paquete, "calibracion")
    desconocidas = yc == DESCONOCIDO if plan.get("estratificacion_desconocidos", False) else None
    if not fixture:
        clases = np.unique(y)
        if len(clases) < 2:
            raise ValueError("Se necesitan al menos dos clases de entrenamiento")
        conocidas = np.isin(yc, clases)
        if len(np.unique(gc[conocidas])) < plan["pliegues"]:
            raise ValueError("Calibración sin grupos suficientes dentro del vocabulario")
        if not any(f["particion"] == "desarrollo" and f["clase"] in clases for f in paquete.filas):
            raise ValueError("Desarrollo sin ejemplos dentro del vocabulario")
    resultados = []
    opciones = []
    por_metodo = Counter(h["metodo"] for h in plan["comparaciones"])
    cache = {}
    carpeta_modelos = destino / "modelos"
    carpeta_modelos.mkdir()
    for hipotesis in plan["comparaciones"]:
        metodo = hipotesis["metodo"]
        nombre = hipotesis["id"]
        if not re.fullmatch(r"[a-z0-9-]+", nombre):
            raise ValueError("Identificador de hipótesis inválido")
        regla = {k: hipotesis.get(k, v) for k, v in plan["politica_base"].items()}
        detalle = []
        salida_hipotesis = destino / nombre
        salida_hipotesis.mkdir()
        for semilla in plan["semillas"]:
            t0 = process_time()
            semilla_ajuste = None if metodo in DETERMINISTAS else semilla
            clave = (metodo, semilla_ajuste)
            reutilizado = clave in cache
            if reutilizado:
                modelo, logits, distancia, ficha_modelo = cache[clave]
            else:
                modelo = ajustar(metodo, x, y, grupos, semilla, plan["ajuste"],
                                negativos=negativos, regla_negativos=negativos_regla)
                logits, distancia = modelo.puntuar(xc)
                modelo_ruta = carpeta_modelos / f"{metodo}-{semilla_ajuste if semilla_ajuste is not None else 'determinista'}.npz"
                guardar_modelo(modelo_ruta, modelo)
                ficha_modelo = artefacto(modelo_ruta, "otro")
                if por_metodo[metodo] > 1 or semilla_ajuste is None:
                    cache[clave] = modelo, logits, distancia, ficha_modelo
            peso_c, pesos_ajuste = None, None
            if plan.get("calibracion_mezcla"):
                # Plan 0.5.0: calibrador y umbral se ajustan con la misma mezcla con la que se miden.
                if mezcla is None:
                    raise ValueError("calibracion_mezcla exige mezcla_interna")
                dom_c, desc_c = np.isin(yc, modelo.clases), yc == DESCONOCIDO
                peso_c = pesos_presentes(dom_c, desc_c, mezcla)
                pesos_ajuste = lambda filas: pesos_presentes(dom_c[filas], desc_c[filas], mezcla)  # noqa: E731
            pred = cruzar(logits, distancia, yc, gc, modelo.clases, regla, criterios_umbral, plan["pliegues"], semilla,
                          desconocidas, pesos_ajuste)
            metricas = medir(yc, gc, modelo.clases, pred, remuestreos=plan["remuestreos"], universo=universo, mezcla=mezcla)
            politica = ajustar_politica(logits, distancia, yc, gc, modelo.clases, regla, criterios_umbral, peso_c)
            politica_ruta = salida_hipotesis / f"{semilla}.json"
            escribir_json(politica_ruta, asdict(politica))
            detalle.append({
                "semilla": semilla, "calibracion_cruzada": metricas, "elegible": elegible(metricas, criterios),
                "cpu_s": process_time() - t0, "rss_max_proceso_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                "ajuste_y_puntuaciones_reutilizados": reutilizado,
                "artefactos": [ficha_modelo, artefacto(politica_ruta, "json")],
            })
            if semilla == plan["semilla_exportable"]:
                seleccionado = (hipotesis, modelo, politica)
        mediana_cobertura = median((d["calibracion_cruzada"]["cobertura_correcta"] or 0) for d in detalle)
        mediana_ece = median(d["calibracion_cruzada"]["ece_top1"] for d in detalle)
        exportable = afine(hipotesis["metodo"], regla)
        resultados.append({"configuracion": hipotesis, "politica": regla, "exportable": exportable,
                           "mediana_cobertura_correcta": mediana_cobertura, "mediana_ece": mediana_ece,
                           "semillas": detalle})
        if exportable and all(d["elegible"] for d in detalle):
            # Conservar solo parámetros afines pequeños, nunca las memorias de k-NN.
            opciones.append((-mediana_cobertura, mediana_ece, len(resultados), seleccionado))
        por_metodo[metodo] -= 1
        if por_metodo[metodo] == 0:
            cache.pop((metodo, None), None)
            for semilla in plan["semillas"]:
                cache.pop((metodo, semilla), None)

    elegido = None
    if opciones and (not fixture or probar_exportacion):
        _, _, _, (hipotesis, modelo, politica) = min(opciones, key=lambda opcion: opcion[:3])
        logits, _ = modelo.puntuar(xc)
        muestras_paridad = np.arange(min(32, len(xc)))
        if politica.global_ is not None:
            al_umbral = np.argsort(np.abs(logits.max(axis=1).astype(np.float64) - politica.global_), kind="stable")[:32]
            muestras_paridad = np.unique(np.r_[muestras_paridad, al_umbral])
        exportados = exportar(destino, modelo, politica, xc[muestras_paridad], procedencia,
                              id_="t1-fixture" if fixture else "t1-f2-afine", version=plan["version"])
        xd, yd, gd = separar(paquete, "desarrollo")
        pred = predecir_json(leer_json(destino / "cabeza.json"), xd)
        desarrollo = medir(yd, gd, modelo.clases, pred,
                           remuestreos=plan["remuestreos"], universo=universo, mezcla=mezcla)
        elegido = {"id": hipotesis["id"], "semilla": plan["semilla_exportable"], "exportacion": exportados,
                   "desarrollo_fresco": desarrollo, "pasa_filtro_interno_desarrollo": elegible(desarrollo, criterios)}
    hijos_despues = resource.getrusage(resource.RUSAGE_CHILDREN)
    cpu_hijos = (hijos_despues.ru_utime - hijos_antes.ru_utime) + (hijos_despues.ru_stime - hijos_antes.ru_stime)
    informe = {
        "sellado": False, "fixture": fixture, "paquete": paquete.identidad, "plan": plan,
        "criterios_sha256": axiom3.sha256_archivo(CRITERIOS), "entorno": procedencia,
        "particiones": distribucion(paquete.filas), "experimentos": resultados, "elegido": elegido,
        "negativos_ajuste_solo_lineal": dict(sorted(cuenta_negativos.items())),
        "filas_ajuste_fuera_vocabulario_no_usadas": dict(sorted(fuera.items())),
        "cpu_s": process_time() - inicio + cpu_hijos, "cpu_hijos_s": cpu_hijos, "pared_s": monotonic() - reloj,
        "rss_max_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "rss_max_hijos_kib": hijos_despues.ru_maxrss,
        "limitaciones": ["La calibración cruzada guía selección interna, sin decisión de promoción.",
                         "Las políticas de margen, distancia, temperatura, isotónica o por clase requieren evolución del contrato.",
                         "La RSS por experimento es el máximo acumulado del proceso."],
    }
    escribir_json(destino / "resultado.json", informe)
    return informe


def presupuesto_cpu(horas):
    segundos = int(horas * 3600)
    if segundos <= 0:
        raise ValueError("Presupuesto CPU inválido")
    anterior, duro = resource.getrlimit(resource.RLIMIT_CPU)
    topes = [x for x in (segundos, anterior, duro) if x != resource.RLIM_INFINITY]
    resource.setrlimit(resource.RLIMIT_CPU, (min(topes), duro))


def principal():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--paquete", type=Path, required=True)
    p.add_argument("--recepcion")
    p.add_argument("--recortes", type=Path)
    p.add_argument("--preparar-cls-disponibles", action="store_true")
    p.add_argument("--salida", type=lambda r: exigir_ruta(r, SALIDA))
    args = p.parse_args()
    if args.preparar_cls_disponibles:
        if not (args.recepcion and args.recortes) or args.salida is not None:
            p.error("El checkpoint requiere recepción y recortes; no genera salida de entrenamiento")
    elif args.salida is None:
        p.error("El entrenamiento requiere --salida")
    fase = exigir_fase("F2", "Entrenamiento T1")
    presupuesto_cpu(fase["max_cpu_horas_por_trabajo"])
    ruta_relativa = PLAN.relative_to(RAIZ).as_posix()
    registrado = subprocess.check_output(["git", "show", f"origin/axiom3/integracion:{ruta_relativa}"], cwd=RAIZ)
    if registrado != PLAN.read_bytes():
        raise PermissionError("El plan local debe coincidir con el prerregistro integrado")
    plan = json.loads(registrado)
    # Plan 0.6.0: representación de la cabeza (CLS o media de parches del mismo extractor).
    paquetes.usar_representacion(plan.get("representacion", "cls"))
    evidencia_t1b = autorizar_t1b(plan, args.recepcion) if plan.get("negativos_lineal") is not None else None
    if len(plan["semillas"]) != 5 or plan["semilla_exportable"] != plan["semillas"][0]:
        raise ValueError("El plan real requiere cinco semillas y exportación prefijada")
    if args.preparar_cls_disponibles:
        from regenerar import preparar_disponibles
        carpeta = exigir_ruta(args.paquete, LOCAL)
        recortes = exigir_ruta(args.recortes, LOCAL)
        e = evidencia_t1b or recepcion_integrada(args.recepcion, "F2-T1")
        filas, digest = registro(carpeta, e, plan["pliegues"])
        validar_uso(e)
        n = preparar_disponibles(carpeta, recortes, filas, digest, int(fase["max_datos_gb"] * 10**9))
        print(json.dumps({"cls_certificados_locales": n, "filas_registro": len(filas)}))
        return
    paquete = cargar(args.paquete, pliegues=plan["pliegues"], recepcion=args.recepcion, recortes=args.recortes)
    informe = ejecutar(paquete, args.salida, plan)
    print(json.dumps({"elegido": informe["elegido"], "cpu_s": informe["cpu_s"]}, ensure_ascii=False))


if __name__ == "__main__":
    principal()
