"""Ensayo CPU autocontenido del escalón residual T2. Genera todos los vectores."""
import resource
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter, process_time

import numpy as np
import onnxruntime as ort

from adaptacion import exportar_adaptador, inicializar, pares_por_instancia, paso
from ejecutar import presupuesto_cpu
from evolucion import Generacion, Historial, cache_por_espacio
from metodos import l2
from receta import SALIDA, entorno, escribir_json

DIMENSION = 384
SEMILLAS = (17, 29, 43, 61, 89)
CONFIG = {"epocas": 24, "tasa": .1, "margen": .2, "anclaje": .01}
PADRE = "fixture-cls-384-v1"


def fixture():
    rng = np.random.default_rng(20261205)
    clases, instancias, vistas = 8, 24, 3
    centros = l2(rng.normal(size=(clases, DIMENSION)))
    ejes_sesion = l2(rng.normal(size=(vistas, DIMENSION)))
    etiquetas = np.repeat(np.arange(clases), instancias)
    rasgos = centros[etiquetas] + .55 * l2(rng.normal(size=(len(etiquetas), DIMENSION)))
    x = rasgos[:, None, :] + .65 * ejes_sesion
    x += rng.normal(0, .018, x.shape)
    # Las ocho instancias retenidas por categoría nunca entran en la pérdida.
    ajuste = np.arange(len(etiquetas)) % instancias < 16
    return x.astype(np.float32), etiquetas, ajuste


def comprobar_migracion(modelo, ficha, memoria, consulta, etiquetas):
    ids = {str(i): {PADRE: tuple(v.tolist())} for i, v in enumerate(l2(memoria))}
    salida = modelo.aplicar(memoria)
    proyectados = {str(i): v for i, v in enumerate(salida)}
    espacio = ficha["espacio"]
    nueva = cache_por_espacio(ids, espacio, proyectados, DIMENSION)
    assert all(nueva[i][PADRE] == ids[i][PADRE] and espacio not in ids[i] for i in ids)
    incompleta = {i: v for i, v in proyectados.items() if i != "0"}
    for anterior, propuesta in ((ids, incompleta), (nueva, proyectados)):
        try:
            cache_por_espacio(anterior, espacio, propuesta, DIMENSION)
        except ValueError:
            pass
        else:
            raise AssertionError("La caché aceptó una migración incompleta o duplicada")

    vieja = np.argmax(l2(consulta) @ l2(memoria).T, axis=1)
    adaptada = np.array([nueva[str(i)][espacio] for i in range(len(nueva))], dtype=np.float32)
    nueva_vecina = np.argmax(modelo.aplicar(consulta) @ adaptada.T, axis=1)
    retencion = etiquetas[nueva_vecina] == etiquetas
    previa = etiquetas[vieja] == etiquetas
    historial = Historial(Generacion("identidad", None, PADRE))
    # Control del mecanismo: simula el dictamen con las tasas observadas en memoria artificial.
    diferencias = [float(retencion[etiquetas == c].mean() - previa[etiquetas == c].mean())
                   for c in np.unique(etiquetas)]
    promovido = historial.promover(Generacion(ficha["sha256"], "identidad", espacio),
                                   evaluacion_independiente=True,
                                   limites_inferiores=diferencias,
                                   max_caida=0)
    if promovido:
        assert historial.rollback().espacio == PADRE
    assert historial.activas[-1].espacio == PADRE
    return {"consultas": len(consulta), "exactitud_categoria_base": float(previa.mean()),
            "exactitud_categoria_residual": float(retencion.mean()),
            "recuperacion_instancia_base": float(np.mean(vieja == np.arange(len(vieja)))),
            "recuperacion_instancia_residual": float(np.mean(nueva_vecina == np.arange(len(vieja)))),
            "degradadas_categoria": int((previa & ~retencion).sum()),
            "recuperadas_categoria": int((retencion & ~previa).sum()),
            "diferencias_categoria": diferencias, "promocion_exclusivamente_simulada": promovido,
            "espacio_activo_final": historial.activas[-1].espacio}


def medir_onnx(ruta, modelo, muestras):
    opciones = ort.SessionOptions()
    opciones.intra_op_num_threads = opciones.inter_op_num_threads = 1
    inicio = perf_counter()
    sesion = ort.InferenceSession(str(ruta), opciones, providers=["CPUExecutionProvider"])
    init = 1000 * (perf_counter() - inicio)
    def calcular(x):
        return sesion.run(["vector"], {"cls": x[None, :]})[0][0]

    onnx = np.stack([calcular(x) for x in muestras])
    diferencia = float(np.max(np.abs(onnx - modelo.aplicar(muestras))))
    assert diferencia < 1e-6
    tiempos = []
    for i in range(256):
        inicio = perf_counter()
        calcular(muestras[i % len(muestras)])
        tiempos.append(1000 * (perf_counter() - inicio))
    p50, p90, p95 = np.percentile(tiempos, [50, 90, 95]).tolist()
    return {"init_ms": init, "p50_ms": p50, "p90_ms": p90, "p95_ms": p95,
            "max_abs_python_onnx": diferencia, "n_tiempos": len(tiempos), "hilos_ort": 1}


def entrenar(semilla, x, etiquetas, grupos, sesiones):
    reloj = process_time()
    modelo = inicializar(DIMENSION, DIMENSION, semilla, proyeccion=True)
    semillas_epoca = np.random.default_rng(semilla).integers(0, 2**32, CONFIG["epocas"])
    perdidas = []
    for semilla_epoca in semillas_epoca:
        pares, positivos = pares_por_instancia(etiquetas, grupos, sesiones, int(semilla_epoca))
        perdidas.append(paso(modelo, x, ("metrica", pares, positivos, CONFIG["margen"]),
                             tasa=CONFIG["tasa"], anclaje=CONFIG["anclaje"]))
    assert np.isfinite(modelo.b).all() and np.linalg.norm(modelo.b) > 0
    return modelo, perdidas, process_time() - reloj


def principal():
    presupuesto_cpu(.25)
    inicio = process_time()
    x, y, ajuste = fixture()
    vistas = x.shape[1]
    entrenamiento = x[ajuste].reshape(-1, DIMENSION)
    grupos = np.repeat(np.flatnonzero(ajuste), vistas)
    clases = np.repeat(y[ajuste], vistas)
    sesiones = np.tile(np.arange(vistas), ajuste.sum())
    memoria, consulta = x[~ajuste, 0], x[~ajuste, 1]
    SALIDA.mkdir(exist_ok=True)
    resultados = []
    with TemporaryDirectory(prefix="t2-fixture-", dir=SALIDA) as temporal:
        for semilla in SEMILLAS:
            modelo, perdidas, cpu = entrenar(semilla, entrenamiento, clases, grupos, sesiones)
            ruta = Path(temporal) / f"residual-{semilla}.onnx"
            ficha = exportar_adaptador(ruta, modelo, PADRE)
            resultados.append({"semilla": semilla, "ajuste_cpu_s": cpu, "perdida_por_epoca": perdidas,
                               "onnx_bytes": ruta.stat().st_size, "ficha": ficha,
                               "medicion": medir_onnx(ruta, modelo, consulta),
                               "memoria_fixture": comprobar_migracion(modelo, ficha, memoria, consulta, y[~ajuste])})
        assert len({r["ficha"]["espacio"] for r in resultados}) == len(SEMILLAS)
        # Control adverso: colapsar toda la geometría salvo una coordenada, sin crear vectores nulos.
        adverso = inicializar(DIMENSION, DIMENSION, 17, proyeccion=True)
        adverso.b[:] = -np.eye(DIMENSION, dtype=np.float32)
        adverso.b[0, 0] = 0.0
        ruta_control = Path(temporal) / "control-adverso.onnx"
        ficha_adversa = exportar_adaptador(ruta_control, adverso, PADRE)
        regresion = comprobar_migracion(adverso, ficha_adversa, memoria, consulta, y[~ajuste])
        assert regresion["degradadas_categoria"] > 0 and not regresion["promocion_exclusivamente_simulada"]
        pico_disco = sum(r["onnx_bytes"] for r in resultados) + ruta_control.stat().st_size
    informe = {"fixture": True, "autorizacion_real": False,
               "entorno": entorno(("numpy", "onnx", "onnxruntime"), SEMILLAS),
               "configuracion": CONFIG, "instancias_ajuste": int(ajuste.sum()),
               "vistas_ajuste": len(entrenamiento), "instancias_retenidas": len(memoria),
               "cpu_s": process_time() - inicio, "rss_max_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
               "pico_bytes_artefactos_temporales": pico_disco, "control_adverso": regresion,
               "red_datos_bytes": 0, "resultados": resultados}
    escribir_json(SALIDA / "ensayo-t2-escalon1.json", informe)
    print(f"T2 escalón 1: {len(resultados)} semillas sintéticas, CPU {informe['cpu_s']:.3f} s")


if __name__ == "__main__":
    principal()
