"""Opción C de F1-P1 (docs/axiom3/plan-f1-f2.md §6.5): descarga verificada, inferencia y Paso 0'' (coste).

Implementa estrictamente los requisitos previos (Paso 0'') de §6.5:
1. Verifica las 3 fichas primarias de modelo registradas en `coordinacion/registro/modelos/` con licencia
   Apache-2.0 y uso comercial permitido (ninguna excluida):
   - F: MediaPipe `blaze_face_short_range.tflite` (128×128, float16, solo cajas/confianza, no biométrico)
   - P: MediaPipe `efficientdet_lite2.tflite` (448×448, int8, clase COCO 0 = `person`)
   - M: MediaPipe `selfie_multiclass_256x256.tflite` (256×256, float32, fracción de píxeles en {hair, body-skin,
     face-skin, clothes})
2. Descarga en un solo salto (`red_segura.Cliente`, 0 redirecciones) exclusivamente desde
   `storage.googleapis.com` (ya autorizado en `coordinacion/presupuesto.json`), verificando bytes y SHA-256
   exactos y la integridad de los metadatos embebidos (`labels.txt`).
3. Mide el coste de CPU y reloj sobre 50 recortes de la población de 11 525 filas (§6.3, 29 clases +
   `desconocido`) elegidos con `random.Random(20261209)` sobre los ids ordenados, verificando cada PNG por
   SHA-256 contra el manifiesto, y proyecta el coste total para 11 525 recortes frente al tope de 4,0 h CPU.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
import os
import platform
import random
import resource
import sys
import time
import zipfile
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image

CARPETA = Path(__file__).resolve().parent
RAIZ = CARPETA.parents[2]
sys.path.insert(0, str(RAIZ / "fabrica" / "comun"))
sys.path.insert(0, str(RAIZ / "fabrica" / "evaluacion"))
import axiom3  # noqa: E402
import red_segura  # noqa: E402

SEMILLA = 20261209
DIR_MODELOS_DEFECTO = RAIZ / "fabrica" / "datos" / "local" / "opcion-c-mediapipe"
DIR_RECORTES_LOCAL = RAIZ / "fabrica" / "datos" / "local" / "openimages-v2-recortes"
RUTA_MANIFIESTO = RAIZ / "fabrica" / "datos" / "openimages-v7" / "manifiesto-t1-36clases.jsonl"
RUTA_LOCKFILE = RAIZ / "fabrica" / "datos" / "maestros" / "requirements-owlv2.lock"
RUTA_SALIDA_PASO0 = CARPETA / "opcion-c-paso0.json"

DETECTORES_OPCION_C = {
    "F": {
        "nombre": "MediaPipe BlazeFace Short-Range",
        "modelo_registro": "mediapipe-blazeface-short-range@1.0.0",
        "ficha_registro": "coordinacion/registro/modelos/antigravity-mediapipe-blazeface-short-range-1.0.0.json",
        "archivo": "blaze_face_short_range.tflite",
        "url": "https://storage.googleapis.com/mediapipe-models/face_detector/blaze_face_short_range/float16/1/blaze_face_short_range.tflite",
        "bytes": 229746,
        "sha256": "b4578f35940bf5a1a655214a1cce5cab13eba73c1297cd78e1a04c2380b0152f",
        "licencia": "Apache-2.0",
        "ficha_primaria_url": "https://storage.googleapis.com/mediapipe-assets/MediaPipe%20BlazeFace%20Model%20Card%20(Short%20Range).pdf",
        "ficha_primaria_texto_licencia": "LICENSED UNDER Apache License, Version 2.0 (pág. 1); «Any form of surveillance or identity recognition is explicitly out of scope and not enabled by this technology» (pág. 2).",
        "uso_comercial": True,
        "entrada": "128x128 RGB float32 normalizado (x - 127.5) / 127.5 según TFLITE_METADATA embebida",
        "puntuacion": "máximo sobre los 896 anchors de sigmoid(clip(classificators, -100, 100))",
    },
    "P": {
        "nombre": "MediaPipe EfficientDet-Lite2 INT8",
        "modelo_registro": "mediapipe-efficientdet-lite2@1.0.0",
        "ficha_registro": "coordinacion/registro/modelos/antigravity-mediapipe-efficientdet-lite2-1.0.0.json",
        "archivo": "efficientdet_lite2.tflite",
        "url": "https://storage.googleapis.com/mediapipe-models/object_detector/efficientdet_lite2/int8/1/efficientdet_lite2.tflite",
        "bytes": 7515971,
        "sha256": "b3f50554cb0ea559e90328845f7d9ba4d13c8bff372914d24e06bc8bb72fa896",
        "licencia": "Apache-2.0",
        "ficha_primaria_url": "https://huggingface.co/litert-community/MediaPipe-ObjectDetector-EfficientDet-Lite2/raw/main/README.md",
        "ficha_primaria_texto_licencia": "license: apache-2.0 — «Distributed under Apache License, Version 2.0 alongside the MediaPipe release artifacts».",
        "uso_comercial": True,
        "entrada": "448x448 RGB uint8 (cuantización embebida scale=0.0078125, zero_point=127)",
        "puntuacion": "máximo sobre las 37 629 detecciones de la clase COCO 0 («person»)",
    },
    "M": {
        "nombre": "MediaPipe Selfie Multiclass 256x256",
        "modelo_registro": "mediapipe-selfie-multiclass-256@1.0.0",
        "ficha_registro": "coordinacion/registro/modelos/antigravity-mediapipe-selfie-multiclass-256-1.0.0.json",
        "archivo": "selfie_multiclass_256x256.tflite",
        "url": "https://storage.googleapis.com/mediapipe-models/image_segmenter/selfie_multiclass_256x256/float32/1/selfie_multiclass_256x256.tflite",
        "bytes": 16371837,
        "sha256": "c6748b1253a99067ef71f7e26ca71096cd449baefa8f101900ea23016507e0e0",
        "licencia": "Apache-2.0",
        "ficha_primaria_url": "https://storage.googleapis.com/mediapipe-assets/Model%20Card%20Multiclass%20Segmentation.pdf",
        "ficha_primaria_texto_licencia": "LICENSED UNDER Apache License, Version 2.0 (pág. 1); «Any form of surveillance or identity recognition is explicitly out of scope and not enabled by this technology» (pág. 2).",
        "uso_comercial": True,
        "entrada": "256x256 RGB float32 normalizado (x - 127.5) / 127.5 según TFLITE_METADATA embebida",
        "puntuacion": "fracción de píxeles 256×256 con argmax en {1: hair, 2: body-skin, 3: face-skin, 4: clothes}",
    },
}

CLASES_MULTICLASS_ESPERADAS = ["background", "hair", "body-skin", "face-skin", "clothes", "others"]


def verificar_fichas_y_licencias() -> dict[str, dict]:
    """Comprueba que las 3 fichas primarias existan en coordinacion/registro/modelos y permitan uso comercial."""
    resumen: dict[str, dict] = {}
    for clave, esp in DETECTORES_OPCION_C.items():
        ruta_ficha = RAIZ / esp["ficha_registro"]
        if not ruta_ficha.is_file():
            raise FileNotFoundError(f"Falta la ficha registrada de {clave}: {ruta_ficha}")
        ficha = json.loads(ruta_ficha.read_text(encoding="utf-8"))
        lic = ficha["licencias"]["pesos"]
        if not lic.get("verificada") or not lic.get("uso_comercial"):
            raise RuntimeError(f"Licencia no verificada o no comercial para {clave}: {lic}")
        art = ficha["artefactos"][0]
        if art["sha256"] != esp["sha256"] or art["bytes"] != esp["bytes"]:
            raise RuntimeError(f"Discordancia de artefacto en ficha {clave}")
        resumen[clave] = {
            "nombre": esp["nombre"],
            "ficha_registro": esp["ficha_registro"],
            "url_descarga": esp["url"],
            "bytes": esp["bytes"],
            "sha256": esp["sha256"],
            "licencia": lic["nombre"],
            "ficha_primaria_url": lic["url"],
            "uso_comercial": bool(lic["uso_comercial"]),
            "texto_licencia_citado": esp["ficha_primaria_texto_licencia"],
            "habilitado": True,
        }
    return resumen


def asegurar_artefactos(dir_modelos: Path = DIR_MODELOS_DEFECTO) -> dict[str, Path]:
    """Descarga en un solo salto por storage.googleapis.com (si faltan) y verifica SHA-256 exacto."""
    verificar_fichas_y_licencias()
    dir_modelos.mkdir(parents=True, exist_ok=True)
    hosts, tope = red_segura.limites_fase("F1", carril="antigravity")
    if "storage.googleapis.com" not in hosts:
        raise RuntimeError("storage.googleapis.com no figura en hosts_d2.antigravity de presupuesto.json")
    cli = red_segura.Cliente({"storage.googleapis.com"}, max_total=50 * 1024 * 1024, max_respuesta=20 * 1024 * 1024, tope_fase=tope)

    rutas: dict[str, Path] = {}
    for clave, esp in DETECTORES_OPCION_C.items():
        ruta = dir_modelos / esp["archivo"]
        if ruta.is_file():
            sha = axiom3.sha256_archivo(ruta)
            if sha != esp["sha256"] or ruta.stat().st_size != esp["bytes"]:
                raise ValueError(f"SHA-256 o tamaño inesperado en {ruta}: {sha} ({ruta.stat().st_size} B)")
        else:
            datos = cli.obtener(esp["url"])
            sha = hashlib.sha256(datos).hexdigest()
            if sha != esp["sha256"] or len(datos) != esp["bytes"]:
                raise ValueError(f"SHA-256 o tamaño descargado inesperado para {clave}: {sha} ({len(datos)} B)")
            tmp = ruta.with_suffix(".tflite.part")
            tmp.write_bytes(datos)
            os.replace(tmp, ruta)
        rutas[clave] = ruta
    return rutas


def _leer_labels_embebidas(ruta_tflite: Path) -> list[str]:
    with zipfile.ZipFile(io.BytesIO(ruta_tflite.read_bytes())) as zf:
        if "labels.txt" not in zf.namelist():
            return []
        return [ln.strip() for ln in zf.read("labels.txt").decode("utf-8").splitlines() if ln.strip()]


class DetectorOpcionC:
    """Ejecuta F (BlazeFace), P (EfficientDet-Lite2) y M (Selfie Multiclass 256) sobre recortes RGB en CPU."""

    def __init__(self, dir_modelos: Path = DIR_MODELOS_DEFECTO, *, hilos: int = 1) -> None:
        from ai_edge_litert.interpreter import Interpreter

        rutas = asegurar_artefactos(dir_modelos)
        self.rutas = rutas

        # Verificar etiquetas embebidas de P y M
        et_p = _leer_labels_embebidas(rutas["P"])
        if not et_p or et_p[0] != "person":
            raise ValueError(f"labels.txt inesperado en EfficientDet-Lite2: {et_p[:5]}")
        et_m = _leer_labels_embebidas(rutas["M"])
        if et_m != CLASES_MULTICLASS_ESPERADAS:
            raise ValueError(f"labels.txt inesperado en Selfie Multiclass: {et_m}")

        self._f = Interpreter(model_path=str(rutas["F"]), num_threads=hilos)
        self._f.allocate_tensors()
        self._f_in = self._f.get_input_details()[0]["index"]
        f_outs = {d["name"]: d["index"] for d in self._f.get_output_details()}
        self._f_out_cls = f_outs["classificators"]

        self._p = Interpreter(model_path=str(rutas["P"]), num_threads=hilos)
        self._p.allocate_tensors()
        self._p_in = self._p.get_input_details()[0]["index"]
        p_outs = {tuple(d["shape"].tolist()): d["index"] for d in self._p.get_output_details()}
        self._p_out_scores = p_outs[(1, 37629, 90)]

        self._m = Interpreter(model_path=str(rutas["M"]), num_threads=hilos)
        self._m.allocate_tensors()
        self._m_in = self._m.get_input_details()[0]["index"]
        self._m_out = self._m.get_output_details()[0]["index"]

    def puntuar_f(self, img_rgb: Image.Image) -> float:
        im = img_rgb.resize((128, 128), Image.BILINEAR)
        arr = ((np.asarray(im, dtype=np.float32) - 127.5) / 127.5)[None, ...]
        self._f.set_tensor(self._f_in, arr)
        self._f.invoke()
        cls = self._f.get_tensor(self._f_out_cls)
        logit_max = float(np.clip(cls.max(), -100.0, 100.0))
        return round(1.0 / (1.0 + math.exp(-logit_max)), 6)

    def puntuar_p(self, img_rgb: Image.Image) -> float:
        im = img_rgb.resize((448, 448), Image.BILINEAR)
        arr = np.asarray(im, dtype=np.uint8)[None, ...]
        self._p.set_tensor(self._p_in, arr)
        self._p.invoke()
        scores = self._p.get_tensor(self._p_out_scores)
        return round(float(scores[0, :, 0].max()), 6)

    def puntuar_m(self, img_rgb: Image.Image) -> float:
        im = img_rgb.resize((256, 256), Image.BILINEAR)
        arr = ((np.asarray(im, dtype=np.float32) - 127.5) / 127.5)[None, ...]
        self._m.set_tensor(self._m_in, arr)
        self._m.invoke()
        logits = self._m.get_tensor(self._m_out)[0]  # [256, 256, 6]
        cat = np.argmax(logits, axis=-1)
        # Clases 1=hair, 2=body-skin, 3=face-skin, 4=clothes (excluye 0=background y 5=others)
        frac = float(np.mean((cat >= 1) & (cat <= 4)))
        return round(frac, 6)

    def puntuar_recorte(self, img_rgb: Image.Image) -> tuple[float, float, float]:
        return self.puntuar_f(img_rgb), self.puntuar_p(img_rgb), self.puntuar_m(img_rgb)


def poblacion_objetivo_6_3() -> list[dict]:
    """Devuelve las 11 525 filas exactas de §6.3 (29 clases + desconocido, sin zapato ni guitarra)."""
    filas = [json.loads(ln) for ln in RUTA_MANIFIESTO.read_text(encoding="utf-8").splitlines() if ln.strip()]
    cpr = Counter((f["particion"], f["clase"]) for f in filas)
    clases_29 = sorted(
        c
        for c in {f["clase"] for f in filas if f["clase"] != "desconocido"}
        if c not in ("zapato", "guitarra") and cpr[("entrenamiento", c)] >= 200 and cpr[("desarrollo", c)] >= 30
    )
    assert len(clases_29) == 29
    pob = [f for f in filas if f["clase"] in clases_29 or f["clase"] == "desconocido"]
    assert len(pob) == 11525, f"Población esperada 11525, obtenida {len(pob)}"
    return sorted(pob, key=lambda f: f["id"])


def ejecutar_paso0(*, n_muestra: int = 50, hilos: int = 1, salida: Path = RUTA_SALIDA_PASO0) -> dict:
    """Ejecuta el Paso 0'' completo (§6.5): licencias, SHA-256 y coste sobre 50 recortes locales."""
    licencias = verificar_fichas_y_licencias()
    det = DetectorOpcionC(hilos=hilos)
    pob = poblacion_objetivo_6_3()

    rng = random.Random(SEMILLA)
    muestra = rng.sample(pob, n_muestra)

    imgs: list[tuple[str, Image.Image]] = []
    for f in muestra:
        ruta_png = DIR_RECORTES_LOCAL / f["particion"] / "recortes" / (f["id"].replace("#", "_") + ".png")
        if not ruta_png.is_file():
            raise FileNotFoundError(f"Falta recorte local verificado: {ruta_png}")
        if axiom3.sha256_archivo(ruta_png) != f["sha256"]:
            raise ValueError(f"SHA-256 distinto para {ruta_png}")
        with Image.open(ruta_png) as im:
            imgs.append((f["id"], im.convert("RGB")))

    # Calentamiento de 1 imagen para inicializar buffers XNNPACK
    _ = det.puntuar_recorte(imgs[0][1])

    t_cpu = {"F": 0.0, "P": 0.0, "M": 0.0}
    t_rel = {"F": 0.0, "P": 0.0, "M": 0.0}
    ejemplos: list[dict] = []

    tc_ini = time.process_time()
    tw_ini = time.monotonic()
    for rid, im in imgs:
        c0, w0 = time.process_time(), time.monotonic()
        sf = det.puntuar_f(im)
        c1, w1 = time.process_time(), time.monotonic()
        sp = det.puntuar_p(im)
        c2, w2 = time.process_time(), time.monotonic()
        sm = det.puntuar_m(im)
        c3, w3 = time.process_time(), time.monotonic()

        t_cpu["F"] += c1 - c0
        t_cpu["P"] += c2 - c1
        t_cpu["M"] += c3 - c2
        t_rel["F"] += w1 - w0
        t_rel["P"] += w2 - w1
        t_rel["M"] += w3 - w2
        ejemplos.append({"id": rid, "s_F": sf, "s_P": sp, "s_M": sm})

    cpu_tot = time.process_time() - tc_ini
    rel_tot = time.monotonic() - tw_ini
    rss_mb = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2)

    n_pob = len(pob)
    cpu_por_rec = cpu_tot / n_muestra
    rel_por_rec = rel_tot / n_muestra
    proy_cpu_h = (cpu_por_rec * n_pob) / 3600.0
    proy_cpu_margen_25_h = proy_cpu_h * 1.25
    proy_rel_h = (rel_por_rec * n_pob) / 3600.0
    cabe_4h = proy_cpu_h <= 4.0
    cabe_con_margen = proy_cpu_margen_25_h <= 4.0

    informe = {
        "hito": "F1-P1",
        "paso": "paso_0_doble_prima_opcion_c",
        "protocolo": "docs/axiom3/plan-f1-f2.md §6.5",
        "licencias_y_artefactos": licencias,
        "descarga_un_solo_salto": {
            "host_unico": "storage.googleapis.com",
            "redirecciones_permitidas": 0,
            "verificado_sha256": True,
            "bytes_totales_artefactos": sum(v["bytes"] for v in DETECTORES_OPCION_C.values()),
        },
        "lockfile_dependencias": str(RUTA_LOCKFILE.relative_to(RAIZ)),
        "lockfile_sha256": axiom3.sha256_archivo(RUTA_LOCKFILE),
        "entorno": {
            "python": platform.python_version(),
            "maquina": platform.machine(),
            "hilos_litert": hilos,
            "cpu_count": os.cpu_count(),
            "gpu": False,
        },
        "muestra_coste": {
            "semilla": SEMILLA,
            "poblacion_objetivo_filas": n_pob,
            "n_muestra": n_muestra,
            "recortes_verificados_sha256": n_muestra,
            "originales_en_disco": 0,
        },
        "coste_medido": {
            "cpu_total_s": round(cpu_tot, 4),
            "reloj_total_s": round(rel_tot, 4),
            "cpu_por_recorte_ms": round(cpu_por_rec * 1000.0, 2),
            "reloj_por_recorte_ms": round(rel_por_rec * 1000.0, 2),
            "por_detector_cpu_ms": {k: round((v / n_muestra) * 1000.0, 2) for k, v in t_cpu.items()},
            "por_detector_reloj_ms": {k: round((v / n_muestra) * 1000.0, 2) for k, v in t_rel.items()},
            "proyeccion_11525_cpu_h": round(proy_cpu_h, 4),
            "proyeccion_11525_cpu_con_25pct_margen_h": round(proy_cpu_margen_25_h, 4),
            "proyeccion_11525_reloj_h": round(proy_rel_h, 4),
            "memoria_rss_max_mb": rss_mb,
            "tope_cpu_h": 4.0,
            "cabe_en_un_trabajo_4h": cabe_4h,
            "cabe_con_25pct_margen": cabe_con_margen,
        },
        "decision_paso_0_doble_prima": "pasa_a_paso_1_doble_prima" if cabe_con_margen else "parada_por_coste",
        "resumen_muestra_50": {
            "s_F_max": round(max(e["s_F"] for e in ejemplos), 4),
            "s_P_max": round(max(e["s_P"] for e in ejemplos), 4),
            "s_M_max": round(max(e["s_M"] for e in ejemplos), 4),
        },
    }
    salida.write_text(json.dumps(informe, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return informe


def main() -> int:
    ap = argparse.ArgumentParser(description="Opción C F1-P1 (§6.5): descarga verificada y Paso 0'' de coste.")
    ap.add_argument("--paso0", action="store_true", help="Ejecuta el Paso 0'' (licencias, SHA-256 y coste en 50 recortes).")
    ap.add_argument("--hilos", type=int, default=1)
    ap.add_argument("--n-muestra", type=int, default=50)
    args = ap.parse_args()
    if args.paso0:
        inf = ejecutar_paso0(n_muestra=args.n_muestra, hilos=args.hilos)
        print(json.dumps(inf["coste_medido"], ensure_ascii=False, indent=2))
        print("Decisión Paso 0'':", inf["decision_paso_0_doble_prima"])
    else:
        rutas = asegurar_artefactos()
        print("Artefactos verificados:", {k: str(v) for k, v in rutas.items()})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
