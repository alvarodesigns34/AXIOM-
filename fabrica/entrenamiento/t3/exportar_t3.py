"""Exporta el extractor DINOv2-S ajustado en T3 a ONNX int8 (misma interfaz que dinov2s-q8.onnx) y su cabeza T1.

Comprueba:
1. Paridad ONNX fp32 y q8 (solo pesos int8 por canal, cálculo fp32) frente a PyTorch: coseno >= 0,99.
2. Vectorización exacta en lote 1 y un hilo (como la app y el evaluador) de calibración y búsqueda.
3. Calibración final de la cabeza en espacio del extractor ONNX int8 exportado y paridad Python / ONNX / TypeScript.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from io import BytesIO
from pathlib import Path

import numpy as np
import onnx
import onnxruntime as ort
import torch
from jsonschema import Draft202012Validator
from PIL import Image

from datos_t3 import (
    ENTRENAMIENTO,
    LOCAL,
    MEZCLA_T2X,
    OBJETIVO_T3,
    RAIZ,
    SALIDA_T3,
    cargar_lote_t2x,
    escribir_json,
    leer_json,
    metadatos_filas,
    preprocesar_imagen,
)
from modelo_t3 import reconstruir_backbone_ajustado

sys.path.insert(0, str(ENTRENAMIENTO / "plantilla"))
sys.path.insert(0, str(ENTRENAMIENTO / "paridad"))
sys.path.insert(0, str(ENTRENAMIENTO / "laboratorio"))
from calibracion import ajustar_politica  # noqa: E402
from ejecutar import pesos_presentes  # noqa: E402
from exportar import ENTRADA, FUENTE, SALIDA_ONNX, Exportable, cuantizar  # noqa: E402
from exportacion import grafo, normalizacion, predecir_json, tensor  # noqa: E402
from metodos import l2  # noqa: E402
from metricas import elegible, medir  # noqa: E402
from receta import OPSET, artefacto, axiom3, entorno, sesion_cpu  # noqa: E402
from regenerar import ruta_recorte  # noqa: E402
import cabeza  # noqa: E402

_SESION = None
_EXTRACCION = None


def _iniciar_worker(ruta_onnx: str, extraccion: str) -> None:
    global _SESION, _EXTRACCION
    opc = ort.SessionOptions()
    opc.intra_op_num_threads = 1
    opc.inter_op_num_threads = 1
    _SESION = ort.InferenceSession(ruta_onnx, opc, providers=["CPUExecutionProvider"])
    _EXTRACCION = extraccion


def _vectorizar_uno(tarea: tuple[str, str]) -> np.ndarray:
    ruta, sha = tarea
    datos = Path(ruta).read_bytes()
    if hashlib.sha256(datos).hexdigest() != sha:
        raise ValueError(f"SHA-256 distinto del registro: {ruta}")
    with Image.open(BytesIO(datos)) as im:
        x = preprocesar_imagen(im)[None]
    h = _SESION.run([SALIDA_ONNX], {ENTRADA: x})[0][0]
    if _EXTRACCION == "cls":
        return h[0].astype(np.float32)
    return h[1:].mean(axis=0).astype(np.float32)


def vectorizar_filas_onnx(
    ruta_onnx: Path,
    base_recortes: Path,
    filas: list[dict],
    extraccion: str,
    *,
    procesos: int = 2,
) -> np.ndarray:
    """Vectoriza recortes en lote 1 y un hilo por proceso con el ONNX exportado."""
    tareas = [(str(ruta_recorte(base_recortes, f)), f["sha256"]) for f in filas]
    if procesos <= 1:
        _iniciar_worker(str(ruta_onnx), extraccion)
        vecs = [_vectorizar_uno(t) for t in tareas]
    else:
        with ProcessPoolExecutor(
            max_workers=procesos, initializer=_iniciar_worker, initargs=(str(ruta_onnx), extraccion)
        ) as pool:
            vecs = list(pool.map(_vectorizar_uno, tareas, chunksize=16))
    return np.stack(vecs, axis=0).astype(np.float32)


def vectorizar_onnx_reanudable(
    ruta_onnx: Path,
    base_recortes: Path,
    filas: list[dict],
    extraccion: str,
    destino_npy: Path,
    *,
    sha256_onnx: str,
    procesos: int = 2,
    bloque: int = 128,
    max_segundos: int = 450,
    t_inicio: float | None = None,
) -> np.ndarray | None:
    """Vectoriza recortes en lote 1 / 1 hilo guardando progreso cada bloque; devuelve None si pausa por tiempo."""
    t_glob = time.monotonic() if t_inicio is None else t_inicio
    n = len(filas)
    meta_ruta = destino_npy.with_suffix(".meta.json")
    hechos = 0
    if destino_npy.is_file() and meta_ruta.is_file():
        meta = leer_json(meta_ruta)
        if meta.get("n") == n and meta.get("sha256_onnx") == sha256_onnx and meta.get("extraccion") == extraccion:
            hechos = int(meta.get("completados", 0))
            if hechos >= n:
                return np.load(destino_npy)

    destino_npy.parent.mkdir(parents=True, exist_ok=True)
    mm = np.lib.format.open_memmap(
        destino_npy, mode="w+" if hechos == 0 else "r+", dtype=np.float32, shape=(n, 384)
    )
    tareas = [(str(ruta_recorte(base_recortes, f)), f["sha256"]) for f in filas]
    t0 = time.monotonic()
    hechos_ini = hechos
    with ProcessPoolExecutor(
        max_workers=max(1, procesos), initializer=_iniciar_worker, initargs=(str(ruta_onnx), extraccion)
    ) as pool:
        for inicio in range(hechos, n, bloque):
            fin = min(n, inicio + bloque)
            vecs = list(pool.map(_vectorizar_uno, tareas[inicio:fin], chunksize=8))
            mm[inicio:fin] = np.stack(vecs, axis=0).astype(np.float32)
            mm.flush()
            hechos = fin
            dt = time.monotonic() - t0
            ms = dt / max(1, hechos - hechos_ini) * 1000.0
            escribir_json(
                meta_ruta,
                {"n": n, "completados": hechos, "sha256_onnx": sha256_onnx, "extraccion": extraccion, "ms_img": round(ms, 1)},
            )
            print(f"[onnx-vec] {destino_npy.name}: {hechos}/{n} ({100*hechos/n:.1f}%) · {ms:.1f} ms/img", flush=True)
            if max_segundos > 0 and (time.monotonic() - t_glob) >= max_segundos and hechos < n:
                del mm
                return None
    del mm
    return np.load(destino_npy)


def coseno(a: np.ndarray, b: np.ndarray) -> float:
    a64, b64 = a.astype(np.float64), b.astype(np.float64)
    return float(np.clip(np.dot(a64, b64) / (np.linalg.norm(a64) * np.linalg.norm(b64)), -1.0, 1.0))


def muestras_sinteticas() -> list[torch.Tensor]:
    eje = torch.linspace(0, 1, 224)
    y, x = torch.meshgrid(eje, eje, indexing="ij")
    cuadros = ((x * 8).floor() + (y * 8).floor()).remainder(2) * 0.6
    disco = (((x - 0.6) ** 2 + (y - 0.4) ** 2) < 0.08).float() * 0.6
    media = torch.tensor([0.485, 0.456, 0.406]).view(1, 3, 1, 1)
    desv = torch.tensor([0.229, 0.224, 0.225]).view(1, 3, 1, 1)
    torch.manual_seed(17)
    return [
        (pix - media) / desv
        for pix in (
            torch.rand(1, 3, 224, 224),
            torch.stack((x, y, (x + y) / 2))[None],
            torch.stack((cuadros + 0.2, disco + 0.1, x / 2 + 0.2))[None],
        )
    ]


def verificar_paridad_extractor(
    ruta_onnx: Path,
    entradas: list[torch.Tensor],
    referencias: list[np.ndarray],
) -> list[dict]:
    onnx.checker.check_model(str(ruta_onnx))
    sesion = sesion_cpu(ruta_onnx)
    filas = []
    for ent, ref in zip(entradas, referencias, strict=True):
        out = sesion.run([SALIDA_ONNX], {ENTRADA: ent.numpy()})[0]
        if out.shape != (1, 257, 384) or not np.isfinite(out).all():
            raise ValueError(f"{ruta_onnx.name}: salida incompatible con (1, 257, 384)")
        filas.append(
            {
                "error_absoluto_maximo": float(np.max(np.abs(out - ref))),
                "error_l2_relativo": float(np.linalg.norm(out - ref) / np.linalg.norm(ref)),
                "coseno_cls": coseno(out[0, 0], ref[0, 0]),
                "coseno_media": coseno(out[0, 1:].mean(0), ref[0, 1:].mean(0)),
            }
        )
    return filas


def exportar_cabeza_contrato(
    destino: Path,
    w_cd: np.ndarray,
    b_c: np.ndarray,
    clases: list[str],
    politica,
    muestras_vec: np.ndarray,
    *,
    id_cabeza: str,
    version_cabeza: str,
    espacio: str,
    extractor_clave: str,
    commit: str,
) -> dict:
    """Exporta cabeza.json (axiom3-cabeza-1), cabeza.onnx y politica.json y verifica paridad triple."""
    w_cd = np.ascontiguousarray(w_cd, dtype=np.float32)
    b_c = np.ascontiguousarray(b_c, dtype=np.float32)
    c, d = w_cd.shape
    documento = cabeza.construir(
        id=id_cabeza,
        version=version_cabeza,
        clases=clases,
        pesos=w_cd,
        sesgo=b_c,
        tipo="lineal",
        umbral=politica.global_,
        a=politica.parametros["a"],
        b=politica.parametros["b"],
        espacio=espacio,
        extractor=extractor_clave,
        taxonomia=axiom3.taxonomia()["version"],
        procedencia={
            "ficha": f"{id_cabeza}@{version_cabeza}",
            "commit": commit,
            "receta": "fabrica/entrenamiento/t3/receta.json",
        },
    )
    Draft202012Validator(leer_json(RAIZ / "coordinacion/contratos/cabeza.schema.json")).validate(documento)
    json_ruta = destino / "cabeza.json"
    onnx_ruta = destino / "cabeza.onnx"
    pol_ruta = destino / "politica.json"
    escribir_json(json_ruta, documento)
    grafo(
        onnx_ruta,
        "cabeza_t3",
        d,
        c,
        normalizacion("cls", "x", "entrada")
        + [
            onnx.helper.make_node("MatMul", ["x", "w"], ["productos"]),
            onnx.helper.make_node("Add", ["productos", "b"], ["similitudes"]),
        ],
        [tensor("w", w_cd.T), tensor("b", b_c), tensor("epsilon", np.array([1e-8], dtype=np.float32))],
        salida="similitudes",
    )
    escribir_json(
        pol_ruta,
        {
            "clases": clases,
            "espacio": espacio,
            "umbral_coseno": politica.global_,
            "confianza_top1_sigmoide": [politica.parametros["a"], politica.parametros["b"]],
            "artefacto_onnx_sha256": axiom3.sha256_archivo(onnx_ruta),
        },
    )

    # Paridad Python vs ONNX vs TypeScript (src/perception/prior.ts)
    sesion = sesion_cpu(onnx_ruta)
    calculadas = np.vstack([sesion.run(None, {"cls": fila[None, :].astype(np.float32)})[0] for fila in muestras_vec])
    referencia = cabeza.cargar(documento)
    py_res = [cabeza.aplicar(referencia, fila) for fila in muestras_vec]
    esperadas = np.array([f["puntuaciones"] for f in py_res])
    np.testing.assert_allclose(calculadas, esperadas, rtol=0, atol=1e-5)

    ts = subprocess.run(
        [
            "node",
            "--no-warnings",
            "--experimental-strip-types",
            str(ENTRENAMIENTO / "laboratorio" / "paridad.mjs"),
            str(json_ruta),
        ],
        input=json.dumps(muestras_vec.tolist()),
        text=True,
        capture_output=True,
        check=True,
    )
    js_res = json.loads(ts.stdout)
    for a_py, b_js in zip(py_res, js_res, strict=True):
        if (a_py["clase"], a_py["mejor"]) != (b_js["classId"], b_js["best"]):
            raise ValueError("Discrepancia de abstención o clase entre Python y TypeScript")
        np.testing.assert_allclose(
            [a_py["puntuacion"], a_py["confianza"]],
            [b_js["score"], b_js["confidence"]],
            rtol=0,
            atol=1e-6,
        )
    return {
        "artefactos": [
            artefacto(json_ruta, "json"),
            artefacto(onnx_ruta, "onnx", "fp32"),
            artefacto(pol_ruta, "json"),
        ],
        "paridad_filas": len(js_res),
        "diferencia_max_onnx": float(np.max(np.abs(calculadas - esperadas))),
    }


def principal():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--ckpt", required=True, help="Checkpoint local .pt generado por entrenar.py")
    p.add_argument("--destino", default=str(SALIDA_T3 / "candidato"))
    p.add_argument("--recortes", default=str(LOCAL / "recortes-t2x"))
    p.add_argument("--modo-q8", default="solo-pesos", choices=["solo-pesos", "completa", "simetrica", "ultimos-8"])
    p.add_argument("--modo-sesgos", default="auto", choices=["auto", "directo", "oof"])
    p.add_argument("--umbral-wilson", type=float, default=None, help="Umbral Wilson en calibración (por defecto el mejor del ckpt)")
    p.add_argument("--umbral-fijo", type=float, default=None, help="Opcional: fija explícitamente el umbral de puntuación (mantiene sigmoide calibrado en calibracion)")
    p.add_argument("--id-extractor", default="t3-dinov2s-q8")
    p.add_argument("--version-extractor", default="1.0.0")
    p.add_argument("--id-cabeza", default="t3-cabeza-t1")
    p.add_argument("--version-cabeza", default="1.0.0")
    p.add_argument("--espacio", default="t3-dinov2s-q8-media-v1")
    p.add_argument("--procesos", type=int, default=2)
    p.add_argument("--max-segundos", type=int, default=450, help="Pausa limpia si la vectorización ONNX excede N segundos (0 = sin límite)")
    p.add_argument("--reutilizar-vectores", action="store_true", help="Reutiliza cal.npy/busq.npy si ya existen del mismo ONNX")
    p.add_argument("--solo-exportar-onnx", action="store_true", help="Exporta y verifica paridad sin vectorizar cal/busq")
    a = p.parse_args()

    t0 = time.monotonic()
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    torch.manual_seed(17)

    destino = Path(a.destino)
    destino.mkdir(parents=True, exist_ok=True)

    backbone, ckpt = reconstruir_backbone_ajustado(Path(a.ckpt), usar_sdpa=False)
    extraccion = ckpt["extraccion"]
    vocabulario_lista = ckpt["vocabulario"]
    vocabulario = np.array(vocabulario_lista)
    w_cd = ckpt["cabeza_w"].numpy().astype(np.float32)
    b_guardado = ckpt["cabeza_b"].numpy().astype(np.float32)
    b_cruda = ckpt["cabeza_b_cruda"].numpy().astype(np.float32) if "cabeza_b_cruda" in ckpt else b_guardado
    usa_oof_ckpt = bool(ckpt.get("cabeza_usa_sesgos_oof", "sesgos_oof" in str(ckpt["mejor_busqueda"].get("cabeza", ""))))
    if a.modo_sesgos == "directo":
        usar_oof = False
    elif a.modo_sesgos == "oof":
        usar_oof = True
    else:
        usar_oof = usa_oof_ckpt
    umbral_wilson = a.umbral_wilson if a.umbral_wilson is not None else float(ckpt["mejor_busqueda"]["umbral_wilson_cal"])

    modelo_exp = Exportable(backbone).eval()
    entradas = muestras_sinteticas()

    # Añadir 3 muestras reales de calibración (si están disponibles) para paridad realista.
    filas, _, excluir = cargar_lote_t2x(permitir_desarrollo_final=False)
    filas_cal = [f for f in filas if f["particion"] == "calibracion"]
    filas_busq = [f for f in filas if f["particion"] == "piloto_maestros"]
    base_recortes = Path(a.recortes)
    if base_recortes.is_dir() and len(filas_cal) >= 3:
        for f in (filas_cal[0], filas_cal[len(filas_cal) // 2], filas_cal[-1]):
            ruta = ruta_recorte(base_recortes, f)
            if ruta.is_file():
                with Image.open(ruta) as im:
                    entradas.append(torch.from_numpy(preprocesar_imagen(im)[None]))

    referencias = []
    with torch.no_grad():
        for ent in entradas:
            orig = backbone.forward_features(ent)
            esp = torch.cat((orig["x_norm_clstoken"][:, None], orig["x_norm_patchtokens"]), dim=1)
            torch.testing.assert_close(modelo_exp(ent), esp, atol=1e-5, rtol=1e-5)
            referencias.append(esp.numpy())

        fp32 = destino / "dinov2s-t3-fp32.onnx"
        q8 = destino / "dinov2s-t3-q8.onnx"
        torch.onnx.export(
            modelo_exp,
            (entradas[0],),
            str(fp32),
            input_names=[ENTRADA],
            output_names=[SALIDA_ONNX],
            opset_version=OPSET,
            dynamo=False,
        )
        parametros = sum(p.numel() for p in backbone.parameters())

    capas_q8 = cuantizar(fp32, q8, a.modo_q8)
    par_fp32 = verificar_paridad_extractor(fp32, entradas, referencias)
    par_q8 = verificar_paridad_extractor(q8, entradas, referencias)
    cos_cls_min = min(r["coseno_cls"] for r in par_q8)
    cos_med_min = min(r["coseno_media"] for r in par_q8)
    sha_q8 = axiom3.sha256_archivo(q8)
    print(
        f"[exportar_t3] ONNX exportado: q8={q8.stat().st_size:,} B · sha={sha_q8[:12]} · "
        f"cos_cls_min={cos_cls_min:.6f} · cos_media_min={cos_med_min:.6f}",
        flush=True,
    )
    if min(cos_cls_min, cos_med_min) < 0.99:
        raise ValueError(f"Paridad ONNX int8 por debajo de 0,99: cls={cos_cls_min:.6f}, media={cos_med_min:.6f}")

    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=RAIZ, text=True).strip()
    resumen_exp = {
        "sellado": False,
        "ckpt_origen": str(Path(a.ckpt)),
        "id_experimento": ckpt["id"],
        "extraccion": extraccion,
        "espacio": a.espacio,
        "codigo_meta_commit": FUENTE,
        "commit_git": commit,
        "parametros_pytorch": parametros,
        "opset": OPSET,
        "modo_q8": a.modo_q8,
        "proyecciones_q8": capas_q8,
        "metricas_paridad": {
            "coseno_cls_q8_minimo": cos_cls_min,
            "coseno_media_q8_minimo": cos_med_min,
            "error_l2_relativo_fp32_max": max(r["error_l2_relativo"] for r in par_fp32),
        },
        "paridad": {"fp32": par_fp32, "q8": par_q8},
        "artefactos_extractor": [artefacto(fp32, "onnx", "fp32"), artefacto(q8, "onnx", "q8")],
        "entorno": entorno(("torch", "numpy", "onnx", "onnxruntime"), (17,)),
    }

    if a.solo_exportar_onnx:
        escribir_json(destino / "exportacion.json", resumen_exp)
        print(json.dumps(resumen_exp["metricas_paridad"], indent=2), flush=True)
        return

    # Vectorizar calibracion y busqueda EXACTAMENTE con el ONNX int8 exportado (lote 1, un hilo), reanudable.
    vec_dir = LOCAL / "t3-vec" / ckpt["id"]
    vec_dir.mkdir(parents=True, exist_ok=True)
    cal_ruta = vec_dir / "cal.npy"
    busq_ruta = vec_dir / "busq.npy"
    x_cal = vectorizar_onnx_reanudable(
        q8, base_recortes, filas_cal, extraccion, cal_ruta,
        sha256_onnx=sha_q8, procesos=a.procesos, max_segundos=a.max_segundos, t_inicio=t0,
    )
    if x_cal is None:
        print(json.dumps({"completo": False, "fase": "calibracion"}), flush=True)
        return
    x_busq = vectorizar_onnx_reanudable(
        q8, base_recortes, filas_busq, extraccion, busq_ruta,
        sha256_onnx=sha_q8, procesos=a.procesos, max_segundos=a.max_segundos, t_inicio=t0,
    )
    if x_busq is None:
        print(json.dumps({"completo": False, "fase": "busqueda"}), flush=True)
        return

    meta_cal = metadatos_filas(filas_cal, vocabulario_lista)
    meta_busq = metadatos_filas(filas_busq, vocabulario_lista)
    criterios_t1 = leer_json(RAIZ / "fabrica/evaluacion/criterios.json")["T1"]

    x_cal_l2 = l2(x_cal)
    w_norm = l2(w_cd)
    dc = (x_cal_l2 @ w_norm.T).max(axis=1)
    peso_cal = pesos_presentes(
        np.isin(meta_cal["clase"], vocabulario),
        meta_cal["estrato"] == 2,
        MEZCLA_T2X,
    )
    if usar_oof:
        from entrenar import ajustar_sesgos_calibracion_oof

        lc_cruda = x_cal_l2 @ w_cd.T + b_cruda
        delta_b, lc_para_politica = ajustar_sesgos_calibracion_oof(
            lc_cruda, meta_cal, vocabulario, peso_cal, semilla=int(ckpt.get("args", {}).get("semilla", 17))
        )
        b_c = (b_cruda + delta_b).astype(np.float32)
        modo_sesgos_usado = "oof"
    else:
        b_c = b_cruda.astype(np.float32)
        lc_para_politica = x_cal_l2 @ w_cd.T + b_c
        modo_sesgos_usado = "directo"

    regla = {"puntuacion": "maximo", "calibrador": "sigmoide", "abstencion": "global", "minimo_aceptadas": 10}
    crit = dict(criterios_t1, min_wilson_precision=umbral_wilson)
    politica = ajustar_politica(
        lc_para_politica, dc, meta_cal["clase"], meta_cal["grupo"], vocabulario, regla, crit, peso_cal
    )
    if a.umbral_fijo is not None:
        import dataclasses

        politica = dataclasses.replace(politica, global_=float(a.umbral_fijo))

    info_cabeza = exportar_cabeza_contrato(
        destino,
        w_cd,
        b_c,
        vocabulario_lista,
        politica,
        x_cal[:64],
        id_cabeza=a.id_cabeza,
        version_cabeza=a.version_cabeza,
        espacio=a.espacio,
        extractor_clave=f"{a.id_extractor}@{a.version_extractor}",
        commit=commit,
    )

    # Medir búsqueda usando EXACTAMENTE el JSON exportado (`predecir_json`) sobre vectores ONNX int8!
    doc_cabeza = leer_json(destino / "cabeza.json")
    pred_busq = predecir_json(doc_cabeza, x_busq)
    m_busq = medir(
        meta_busq["clase"],
        meta_busq["grupo"],
        vocabulario,
        pred_busq,
        remuestreos=2000,
        mezcla=MEZCLA_T2X,
    )

    resumen_exp.update(
        {
            "modo_sesgos": modo_sesgos_usado,
            "umbral_wilson_cal": umbral_wilson,
            "umbral_puntuacion": politica.global_,
            "parametros_calibrador": politica.parametros,
            "artefactos_cabeza": info_cabeza["artefactos"],
            "paridad_cabeza": {
                "paridad_filas": info_cabeza["paridad_filas"],
                "diferencia_max_onnx": info_cabeza["diferencia_max_onnx"],
            },
            "busqueda_onnx_int8": {
                "pasa_objetivo": bool(elegible(m_busq, OBJETIVO_T3)),
                "pasa_criterios_t1": bool(elegible(m_busq, criterios_t1)),
                "precision": m_busq["precision"],
                "precision_li_conservador": m_busq["precision_li_conservador"],
                "cobertura_correcta": m_busq["cobertura_correcta"],
                "ic95_cobertura_correcta": m_busq["ic95_cobertura_correcta"],
                "auroc": m_busq["auroc"],
                "ece_top1": m_busq["ece_top1"],
                "rechazo_desconocidos": m_busq["rechazo_desconocidos"],
                "rechazo_fuera_vocabulario": m_busq["rechazo_fuera_vocabulario"],
                "n_emitidas": m_busq["n_emitidas"],
            },
            "duracion_min": round((time.monotonic() - t0) / 60.0, 2),
        }
    )
    escribir_json(destino / "exportacion.json", resumen_exp)
    print(
        f"[exportar_t3] Búsqueda con ONNX int8 + cabeza.json ({modo_sesgos_usado}, u={umbral_wilson}): "
        f"obj={resumen_exp['busqueda_onnx_int8']['pasa_objetivo']} "
        f"prec={m_busq['precision']:.4f} (LI={m_busq['precision_li_conservador']:.4f}) "
        f"cob={m_busq['cobertura_correcta']:.4f} (LI={m_busq['ic95_cobertura_correcta'][0]:.4f}) "
        f"auroc={m_busq['auroc']:.4f} ece={m_busq['ece_top1']:.4f}",
        flush=True,
    )


if __name__ == "__main__":
    principal()
