"""Fixtures de F0: métodos, diagnósticos, exportación y garantías de datos."""
import hashlib
from pathlib import Path
import tempfile
from subprocess import CompletedProcess
from unittest.mock import patch

import numpy as np
from jsonschema import ValidationError

import adaptacion
from calibracion import Politica, pliegues, intervalo
from deteccion import propuestas, sugerir_regiones
import diagnosticos
import diagnosticos_f1
import paquetes
import ejecutar
import evolucion
import humo_registro
from exportacion import exportar
from metodos import ajustar, vecinos_estables
from metricas import medir
from paquetes import (DESCONOCIDO, ESPACIO, Paquete, cargar_matriz, comprobar_filas, comprobar_auditoria,
                      comprobar_soporte, exigir_fase, particiones_f1)
from receta import SALIDA, axiom3, entorno, escribir_json, leer_json, sesion_cpu
from robustez import Serie, comparar, cuantizar_fixture, perfilar
import t1 as evaluador_t1


CLASES = ("lata", "mando", "taza", "tijeras", DESCONOCIDO)
FIJAS = set(CLASES) - {DESCONOCIDO}


def falla(f, error=ValueError):
    try:
        f()
    except error:
        return
    raise AssertionError(f"Se esperaba {error.__name__}")


def fixture():
    rng = np.random.default_rng(20261204)
    filas, x = [], []
    for particion in ("entrenamiento", "calibracion", "desarrollo"):
        clases = CLASES[:-1] if particion == "entrenamiento" else CLASES
        for c, clase in enumerate(clases):
            for grupo in range(12):
                origen = f"{particion}/{clase}/{grupo}"
                huella = hashlib.sha256(origen.encode()).hexdigest()
                for vista in range(3):
                    v = rng.normal(0, .04, 384).astype(np.float32)
                    v[c] += 1
                    x.append(v)
                    filas.append({
                        "id": f"{origen}/{vista}", "imagen": origen, "grupo": origen, "sha256": huella,
                        "particion": particion, "clase": clase, "conjunto": "fixture",
                        "origen": "generador", "licencia": "sintetica",
                        "privacidad": {"apta": True, "interseccion_sensible": False, "solape_persona": 0.0},
                    })
    comprobar_filas(filas, FIJAS, fixture=True)
    mutadas = [dict(f) for f in filas]
    mutadas[0]["particion"] = "calibracion"
    falla(lambda: comprobar_filas(mutadas, FIJAS, fixture=True))
    mutadas[0] = {**filas[0], "privacidad": {**filas[0]["privacidad"], "solape_persona": .1}}
    falla(lambda: comprobar_filas(mutadas, FIJAS, fixture=True))
    mutadas[0] = {**filas[0], "clase": "arma"}
    falla(lambda: comprobar_filas(mutadas, FIJAS, fixture=True))
    matriz = np.asarray(x)
    return Paquete(matriz, tuple(filas), {
        "formato": "fixture", "version": "1.0.0", "espacio": ESPACIO, "vocabulario": list(CLASES[:3]),
        "semilla": 20261204, "vectores_sha256": hashlib.sha256(matriz.tobytes()).hexdigest(),
    })


def transporte(destino, paquete):
    ids = [f["id"] for f in paquete.filas]
    base = destino / "vectores"
    cabecera = axiom3.escribir_vectores(
        base, paquete.vectores, ids, espacio=ESPACIO, modelo="fixture@1.0.0", normalizada_l2=False,
    )
    rutas = {f"vectores.{ext}": base.with_suffix(f".{ext}") for ext in ("npy", "jsonl")}
    x, orden = cargar_matriz(cabecera, rutas, ids)
    assert orden == ids and isinstance(x, np.memmap) and not x.flags.writeable
    np.testing.assert_array_equal(x, paquete.vectores)
    falla(lambda: cargar_matriz({**cabecera, "dimension": 12}, rutas, ids))
    falla(lambda: cargar_matriz(cabecera, rutas, ids[:-1]))
    falla(lambda: cargar_matriz(cabecera, rutas, ids[::-1]))
    rutas["vectores.jsonl"].write_text('{"id":"alterado"}\n', encoding="utf-8")
    falla(lambda: cargar_matriz(cabecera, rutas, ids))


def escala(destino):
    carpeta = destino / "escala"
    carpeta.mkdir()
    matriz = carpeta / "vectores.npy"
    filas, dimension = 40_000, 384
    x = np.lib.format.open_memmap(matriz, mode="w+", dtype="<f4", shape=(filas, dimension))
    x[:, 0] = 1
    x.flush()
    del x
    ids = [f"sintetico-{i}" for i in range(filas)]
    ruta_ids = carpeta / "vectores.jsonl"
    with ruta_ids.open("w", encoding="utf-8") as salida:
        for i in range(filas):
            salida.write(f'{{"id":"sintetico-{i}"}}\n')
    cabecera = {"filas": filas, "dimension": dimension,
                "npy": {"ruta": matriz.name, "sha256": axiom3.sha256_archivo(matriz)},
                "ids": {"ruta": ruta_ids.name, "sha256": axiom3.sha256_archivo(ruta_ids)}}
    x, orden = cargar_matriz(cabecera, {matriz.name: matriz, ruta_ids.name: ruta_ids}, ids)
    assert isinstance(x, np.memmap) and not x.flags.writeable and orden[-1] == "sintetico-39999"
    return filas


def contrato_f1():
    p = particiones_f1
    filas = []
    for parte in ("entrenamiento", "calibracion", "desarrollo"):
        subset = "train" if parte != "calibracion" else "validation"
        resumen = next(
            r for i in range(500) if (r := p.resumen(f"autor-sintetico-{i}"))
            and p.rol_de_cubeta(p.cubeta_de_resumen(r), subset) == parte
        )
        nombres = ("taza", "lata") if parte == "entrenamiento" else ("taza",)
        for clase in nombres:
            imagen = f"{len(filas):016x}"
            filas.append({
                "conjunto": "openimages-v7", "id": imagen + "#0", "imagen": imagen,
                "fuente": f"openimages-v7-{subset}", "particion": parte, "particiones_version": p.VERSION,
                "grupo": "autor:" + resumen, "cubeta": p.cubeta_de_resumen(resumen),
                "instancia_fisica": "oi:" + imagen, "clase": clase, "caja": [.1, .9, .2, .8],
                "sha256": p.resumen(f"recorte-sintetico-{imagen}"), "dhash": imagen,
                "licencia": "https://creativecommons.org/licenses/by/2.0/", "origen_etiqueta": "humana-xclick",
                "privacidad": {"apta": True, "metodo": "fixture", "solape_persona": 0, "interseccion_sensible": 0},
            })
    core = {k: v for k, v in filas[0].items() if k not in {"imagen", "cubeta"}}
    filas.append({**core, "id": "s1/o17/C_fixture.png", "conjunto": "core50", "fuente": "core50",
                  "licencia": "CC-BY-4.0", "sesion": 1, "objeto": 17, "grupo": "core50:o17",
                  "instancia_fisica": "core50:o17", "caja": [0, 1, 0, 1],
                  "sha256": p.resumen("core50-fixture"), "origen_etiqueta": "humana-core50"})
    comprobar_filas(filas)
    falla(lambda: comprobar_soporte(filas, 5))
    for i, cambios, error in (
        (0, {"particiones_version": "1.1"}, ValidationError),
        (0, {"fuente": "openimages-v7-validation"}, ValueError),
        (0, {"licencia": "CC-BY-4.0"}, ValueError),
        (0, {"grupo": filas[0]["imagen"]}, ValidationError),
        (0, {"instancia_fisica": filas[1]["instancia_fisica"]}, ValueError),
        (0, {"cubeta": filas[0]["cubeta"] + 1}, ValueError),
        (0, {"origen_etiqueta": "maestro"}, ValueError),
        (2, {"origen_etiqueta": "humana-activemil"}, ValueError),
        (2, {"clase": DESCONOCIDO}, ValueError),
        (2, {"privacidad": {**filas[2]["privacidad"], "interseccion_sensible": False}}, ValidationError),
        (3, {"id": filas[3]["imagen"] + "_00"}, ValueError),
        (3, {"sha256": filas[0]["sha256"]}, ValueError),
        (4, {"grupo": "core50:o18"}, ValueError),
        (4, {"sesion": 3, "id": "s3/o17/C_fixture.png"}, ValueError),
    ):
        mutadas = list(filas)
        mutadas[i] = {**mutadas[i], **cambios}
        falla(lambda: comprobar_filas(mutadas), error)
    with patch.object(p, "autores_s2", return_value={filas[0]["grupo"].split(":")[1]}):
        falla(lambda: comprobar_filas(filas))
    informe = {"ok": True, "errores": {}, "manifiesto_sha256": p.resumen("manifiesto de fixture"),
               "filas": 5, "por_rol": {"entrenamiento": 3, "calibracion": 1, "desarrollo": 1},
               "exclusiones": {"excluir": [], "n_manifiesto": 5, "sin_dhash": 0,
                               "coincidencias_por_capa": {"exacto": 0, "dhash": 0}}}
    comprobar_auditoria(informe, informe["manifiesto_sha256"], filas)
    falla(lambda: comprobar_auditoria(informe, "informe de otro paquete", filas))
    falla(lambda: comprobar_auditoria({**informe, "exclusiones": {}}, informe["manifiesto_sha256"], filas))


def recepcion(destino):
    ruta = "coordinacion/solicitudes/claude-fixture.json"
    esperado = {"objetivo": "F2-T1", "digests": {"entrega_sha256": "a" * 64}}
    local = destino / ruta
    escribir_json(local, esperado)
    integrado = local.read_bytes()
    with patch.object(paquetes, "RAIZ", destino), patch.object(
        paquetes.subprocess, "run", return_value=CompletedProcess([], 0, stdout=integrado)
    ):
        assert paquetes.recepcion_integrada(ruta, "F2-T1", esperado["digests"]) == esperado
        falla(lambda: paquetes.recepcion_integrada(ruta, "F1-E1-E5", esperado["digests"]), PermissionError)
        falla(lambda: paquetes.recepcion_integrada(ruta, "F2-T1", {"entrega_sha256": "b" * 64}), PermissionError)
        escribir_json(local, {**esperado, "local": True})
        falla(lambda: paquetes.recepcion_integrada(ruta, "F2-T1", esperado["digests"]), PermissionError)


def exactitud_optimizaciones():
    similitud = np.random.default_rng(42).integers(0, 5, size=(128, 27)).astype(np.float32)
    for k in (1, 5, 27):
        esperado = np.argsort(-similitud, axis=1, kind="stable")[:, :k]
        np.testing.assert_array_equal(vecinos_estables(similitud, k), esperado)
    grupos = np.repeat(np.arange(19).astype(str), 3)
    numerador = np.arange(len(grupos)) % 3 == 0
    denominador = np.arange(len(grupos)) % 5 != 0
    real = intervalo(numerador & denominador, denominador, grupos, 123)
    referencia = evaluador_t1.metricas(
        [{"clase": "taza" if e else None, "mejor": "taza", "puntuacion": .6, "confianza": .6}
         for e in denominador],
        ["taza" if x else "lata" for x in numerador], grupos.tolist(), ["taza", "lata"], remuestreos=123,
    )
    np.testing.assert_allclose(real, referencia["t1_precision_grupos"]["ic95"], rtol=0, atol=1e-12)


def metrica_integrador():
    clases = np.array(["lata", "taza"])
    etiquetas = np.array(["lata", "lata", "taza", "taza", DESCONOCIDO, DESCONOCIDO, "mando"])
    grupos = np.array(["a", "a", "b", "c", "d", "d", "e"])
    mejores = np.array(["lata", "taza", "taza", "taza", "lata", "taza", "lata"])
    puntos = np.array([.8, .2, .7, .5, .15, .12, .62])
    probabilidades = np.array([.8, .5, .72, .62, .2, .1, .6])
    vistas = puntos >= .5
    propia = medir(etiquetas, grupos, clases, (mejores, puntos, probabilidades, vistas), remuestreos=64)
    sugerencias = [
        {"clase": m if emite else None, "mejor": m, "puntuacion": p, "confianza": c}
        for m, p, c, emite in zip(mejores, puntos, probabilidades, vistas, strict=True)
    ]
    ref = evaluador_t1.metricas(sugerencias, etiquetas.tolist(), grupos.tolist(), clases.tolist(), remuestreos=64)
    np.testing.assert_allclose(propia["ic95_cobertura_correcta"], ref["t1_cobertura"]["ic95"])
    np.testing.assert_allclose(propia["ic95_precision_agrupada"], ref["t1_precision_grupos"]["ic95"])
    assert propia["n_emitidas_fuera_vocabulario"] == 1
    assert propia["grupos_desconocidos"] == 1
    assert propia["exactitud_equilibrada_top1_conocidas"] == .5
    assert propia["promedio_cobertura_rechazo"] == .875
    assert propia["cobertura_correcta"] == ref["t1_cobertura"]["valor"]
    assert propia["precision"] == ref["t1_precision"]["valor"]
    assert propia["auroc"] == ref["t1_auroc"]["valor"]
    assert propia["ece_top1"] == ref["t1_ece"]["valor"]


def panel(config, regla, criterios):
    rng = np.random.default_rng(29)
    x, y, g, i, s = [], [], [], [], []
    for c, clase in enumerate(CLASES):
        for instancia in range(1, 6):
            for sesion in (1, 8, 9):
                for _ in range(5):
                    vector = rng.normal(0, .035, 16)
                    vector[c] += 1
                    x.append(vector)
                    y.append(clase)
                    g.append(f"{clase}/{instancia}")
                    i.append(instancia)
                    s.append(sesion)
    x1 = np.asarray(x, dtype=np.float32)
    x16 = x1 + rng.normal(0, .002, x1.shape).astype(np.float32)
    return diagnosticos.ejecutar(x16, x1, np.array(y), np.array(g), np.array(i), np.array(s),
                                 config, regla, criterios, 17, remuestreos=64)


def t2_y_evolucion(destino):
    rng = np.random.default_rng(17)
    clases = np.repeat(np.arange(4), 4)
    x = rng.normal(0, .15, (len(clases), 8)).astype(np.float32)
    x[np.arange(len(x)), clases] += 1
    grupos = np.arange(len(x))
    instancias = np.arange(len(x)) // 2
    sesiones = np.tile([1, 2], len(x) // 2)
    pares, positivos = adaptacion.pares_por_instancia(clases, instancias, sesiones, 17)
    assert np.all(instancias[pares[positivos, 0]] == instancias[pares[positivos, 1]])
    assert np.all(sesiones[pares[positivos, 0]] != sesiones[pares[positivos, 1]])
    referencias = np.eye(4)[clases] * 5
    vocabulario = CLASES[:-1]
    maestros = adaptacion.alinear_logits(referencias[:, ::-1], vocabulario[::-1], vocabulario)
    np.testing.assert_array_equal(maestros, referencias)
    falla(lambda: adaptacion.alinear_logits(referencias, vocabulario, ["a", "b", "c", "d"]))
    objetivos = [
        ("metrica", pares, positivos, .2),
        ("contrastiva", clases, .2),
        ("destilacion", maestros, np.eye(8, 4, dtype=np.float32), 1.0),
    ]
    descartes = {}
    for objetivo in objetivos:
        a = adaptacion.inicializar(x.shape[1], 3, 17)
        perdidas = [adaptacion.paso(a, x, objetivo) for _ in range(24)]
        assert perdidas[-1] < perdidas[0]
        descartes[objetivo[0]] = {"inicial": perdidas[0], "final": perdidas[-1]}
    proyeccion = adaptacion.inicializar(8, 8, 17, proyeccion=True)
    adaptacion.paso(proyeccion, x, objetivos[0])
    np.testing.assert_array_equal(proyeccion.a, np.eye(8))
    np.testing.assert_array_equal(adaptacion.fusionar_lora(np.zeros((3, 4)), np.ones((2, 4)),
                                                        np.ones((3, 2)), 2), 2)
    qkv = np.arange(36, dtype=np.float32).reshape(9, 4)
    baja = (np.ones((2, 4), dtype=np.float32), np.ones((3, 2), dtype=np.float32))
    fusionado = adaptacion.fusionar_qv(qkv, baja, baja, 2)
    np.testing.assert_array_equal(fusionado[3:6], qkv[3:6])
    np.testing.assert_array_equal(fusionado[:3], qkv[:3] + 2)
    ruta = destino / "adaptador.onnx"
    ficha = adaptacion.exportar_adaptador(ruta, a, ESPACIO)
    sesion = sesion_cpu(ruta)
    salida = np.vstack([sesion.run(None, {"cls": fila[None]})[0] for fila in x])
    np.testing.assert_allclose(salida, a.aplicar(x), atol=1e-6)
    assert ficha["espacio"] != ESPACIO
    assert ficha["espacio"] != adaptacion.identificar(ESPACIO, ficha["sha256"], {"preprocesado": "otro"})
    ids = tuple(str(i) for i in grupos)
    pred_base = np.argmax(x[:, :4], axis=1)
    assert (pred_base == clases).all()
    memoria = {id_: {ESPACIO: tuple(v.tolist())} for id_, v in zip(ids, x, strict=True)}
    actualizada = evolucion.cache_por_espacio(memoria, ficha["espacio"], dict(zip(ids, salida, strict=True)), 8)
    assert all(ESPACIO in actualizada[i] and actualizada[i][ESPACIO] == memoria[i][ESPACIO] for i in ids)
    falla(lambda: evolucion.cache_por_espacio(actualizada, ficha["espacio"], dict(zip(ids, salida)), 8))
    falla(lambda: comparar(Serie(ids, x, ESPACIO, "CPU", 1), Serie(ids, salida, ficha["espacio"], "CPU", 1),
                           lambda z: np.argmax(z[:, :4], axis=1)))
    inicial = evolucion.Generacion("v1", None, ESPACIO)
    historial = evolucion.Historial(inicial)
    propuesta = evolucion.Generacion("v2", "v1", ficha["espacio"])
    assert not historial.promover(propuesta, evaluacion_independiente=True, limites_inferiores=[-.1], max_caida=.005)
    assert historial.promover(propuesta, evaluacion_independiente=True, limites_inferiores=[.02], max_caida=.005)
    assert historial.rollback() == inicial
    experiencias = [
        {"origen": "publico_autorizado", "consentimiento": True, "grupo": "g", "clase": "taza", "id": "p", "informacion": .5},
        {"origen": "privado", "consentimiento": True, "grupo": "g", "clase": "taza", "id": "x", "informacion": 1.0},
    ]
    assert evolucion.seleccionar_experiencias(experiencias, 1) == ["p"]
    assert evolucion.deriva([9, 1], [1, 9]) > evolucion.deriva([9, 1], [9, 1])
    return {"adaptador": ficha, "objetivos": descartes}


def exportaciones(destino, paquete, plan):
    x, y, grupo = ejecutar.separar(paquete, "entrenamiento")
    xc, _, _ = ejecutar.separar(paquete, "calibracion")
    metadatos = entorno(("numpy", "onnx", "onnxruntime"))
    res = {}
    for metodo in ("prototipos", "lineal", "logistica"):
        m = ajustar(metodo, x, y, grupo, 17, plan["ajuste"])
        politica = Politica("maximo", "sigmoide", {"a": -.5, "b": 2.0}, .3, None)
        carpeta = destino / metodo
        carpeta.mkdir()
        res[metodo] = exportar(carpeta, m, politica, xc[:16], metadatos)
        if metodo == "prototipos":
            filas, x_panel = [], []
            for sesion, instancia in ((8, 1), (9, 1), (9, 5)):
                for j, clase in enumerate(("taza", "pelota")):
                    filas.append({"id": f"{sesion}/{instancia}/{clase}", "grupo": f"{instancia}/{clase}",
                                  "sesion": sesion, "instancia": instancia, "clase": clase,
                                  "particion": "calibracion" if sesion == 8 else "desarrollo"})
                    x_panel.append(xc[j])
            panel = np.array(x_panel)
            diag = diagnosticos_f1.medir_panel(leer_json(carpeta / "cabeza.json"), filas, panel, panel,
                                              remuestreos=64, historicas={filas[-1]["id"]})
            assert diag["E1"]["grupos_emparejados_s8_s9"] == 2
            assert diag["E1"]["s9_instancia_5"]["n_desconocidas"] == 1
            assert diag["E1"]["s9_instancia_5"]["fotogramas_ya_usados_en_c3"] == 1
            assert diag["E1"]["delta_s9_menos_s8_cobertura_correcta_macro_grupo"]["valor"] == 0
            assert diag["E5"]["n_fotogramas_nuevos"] == 5
            assert diag["E5"]["n"] == 6 and diag["E5"]["cambios_decision"] == 0
    return res


def cuantizacion(destino, paquete):
    base = destino / "prototipos/cabeza.onnx"
    dinamica, estatica = destino / "dinamica.onnx", destino / "estatica.onnx"
    xc, _, _ = ejecutar.separar(paquete, "calibracion")
    xd, _, _ = ejecutar.separar(paquete, "desarrollo")
    cuantizar_fixture(base, dinamica, estatica, xc[:24])
    ids = tuple(str(i) for i in range(16))
    series = {}
    for nombre, fichero in (("fp32", base), ("dinamica", dinamica), ("estatica", estatica)):
        sess = sesion_cpu(fichero)
        vectores = np.vstack([sess.run(None, {"cls": v[None]})[0] for v in xd[:16]])
        series[nombre] = (Serie(ids, vectores, nombre, "ORT CPU", 1),
                          perfilar(lambda: sess.run(None, {"cls": xd[:1]})))
    return {nombre: {"paridad": comparar(series["fp32"][0], serie), "latencia": latencia,
                     "cambios_argmax_diagnosticos": int(np.count_nonzero(
                         series["fp32"][0].vectores.argmax(axis=1) != serie.vectores.argmax(axis=1)
                     ))}
            for nombre, (serie, latencia) in series.items()}


def principal():
    SALIDA.mkdir(parents=True, exist_ok=True)
    plan = leer_json(ejecutar.PLAN)
    criterios = leer_json(ejecutar.CRITERIOS)["T1"]
    presupuesto = leer_json(ejecutar.RAIZ / "coordinacion/presupuesto.json")
    if not presupuesto["fases"]["F2"]["autorizada"]:
        falla(lambda: exigir_fase("F2", "entrenamiento real en F0"), PermissionError)
    plan = {**plan, "remuestreos": 64, "ajuste": {**plan["ajuste"], "epocas": 5}}
    metrica_integrador()
    contrato_f1()
    exactitud_optimizaciones()
    datos = fixture()
    grupos = np.array([f["grupo"] for f in datos.filas])
    vistos = np.zeros(len(grupos), dtype=int)
    for ajuste, prueba in pliegues(grupos, 5, 17):
        assert not set(grupos[ajuste]) & set(grupos[prueba])
        vistos += prueba
    assert (vistos == 1).all()
    with tempfile.TemporaryDirectory(prefix="laboratorio-", dir=SALIDA) as temporal:
        destino = Path(temporal)
        transporte(destino, datos)
        recepcion(destino)
        humo_registro.comprobar(destino, falla)
        filas_escala = escala(destino)
        informe = ejecutar.ejecutar(datos, destino / "comparaciones", plan, fixture=True)
        assert informe["elegido"] is None
        por_clase = next(r for r in informe["experimentos"] if r["configuracion"]["id"] == "logistica-por-categoria")
        assert all(m["calibracion_cruzada"]["n_emitidas"] == 0 for m in por_clase["semillas"])
        e = panel(plan["ajuste"], {**plan["politica_base"], "minimo_aceptadas": 20}, criterios)
        t2 = t2_y_evolucion(destino)
        exportadas = exportaciones(destino, datos, plan)
        q = cuantizacion(destino, datos)
        regiones = propuestas(
            [[.1, .2, .4, .5], [.11, .2, .39, .5], [.6, .6, .8, .9]],
            [.9, .8, .9], ["taza", "taza", "arma"], vocabulario=FIJAS, umbral=.5,
        )
        assert len(regiones) == 1 and sugerir_regiones(regiones, lambda _: None, FIJAS)[0]["sugerencia"] is None
        metricas = {"experimentos": len(informe["experimentos"]), "semillas": len(plan["semillas"]),
                    "diagnosticos": len(e) - 1, "exportaciones": len(exportadas),
                    "objetivos_t2": len(t2["objetivos"]), "variantes_cuantizacion": len(q), "regiones": len(regiones),
                    "filas_fixture_escala": filas_escala}
        escribir_json(SALIDA / "laboratorio-auditoria.json", {
            "metricas": metricas, "fixture": True, "sellado": False,
            "diagnosticos": e, "adaptacion": t2, "exportaciones": exportadas, "cuantizacion": q,
        })
    print(metricas)


if __name__ == "__main__":
    principal()
