"""Fixtures de F0: métodos, diagnósticos, exportación y garantías de datos."""
import hashlib
from pathlib import Path
import tempfile

import numpy as np

import adaptacion
from calibracion import Politica, pliegues
from deteccion import propuestas, sugerir_regiones
import diagnosticos
import ejecutar
import evolucion
from exportacion import exportar
from metodos import ajustar
from metricas import medir
from paquetes import DESCONOCIDO, ESPACIO, Paquete, cargar_matriz, comprobar_filas, exigir_fase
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
        "formato": "fixture", "version": "1.0.0", "espacio": ESPACIO,
        "semilla": 20261204, "vectores_sha256": hashlib.sha256(matriz.tobytes()).hexdigest(),
    })


def transporte(destino, paquete):
    ids = [f["id"] for f in paquete.filas]
    base = destino / "vectores"
    cabecera = axiom3.escribir_vectores(
        base, paquete.vectores, ids, espacio=ESPACIO, modelo="fixture@1.0.0", normalizada_l2=False,
    )
    rutas = {f"vectores.{ext}": base.with_suffix(f".{ext}") for ext in ("npy", "jsonl")}
    x, orden = cargar_matriz(cabecera, rutas, set(ids))
    assert orden == ids and isinstance(x, np.memmap) and not x.flags.writeable
    np.testing.assert_array_equal(x, paquete.vectores)
    falla(lambda: cargar_matriz({**cabecera, "dimension": 12}, rutas, set(ids)))
    falla(lambda: cargar_matriz(cabecera, rutas, set(ids[:-1])))
    rutas["vectores.jsonl"].write_text('{"id":"alterado"}\n', encoding="utf-8")
    falla(lambda: cargar_matriz(cabecera, rutas, set(ids)))


def escala(destino):
    carpeta = destino / "escala"
    carpeta.mkdir()
    matriz = carpeta / "vectores.npy"
    filas, dimension = 40_000, 384
    x = np.lib.format.open_memmap(matriz, mode="w+", dtype="<f4", shape=(filas, dimension))
    x[:, 0] = 1
    x.flush()
    del x
    ids = {f"sintetico-{i}" for i in range(filas)}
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
