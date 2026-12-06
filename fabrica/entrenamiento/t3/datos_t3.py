"""Carga del lote T2-X certificado, exclusiones K3 y preprocesado exacto para T3."""
from __future__ import annotations

import gzip
import hashlib
import json
import random
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageEnhance

RAIZ = Path(__file__).resolve().parents[3]
FABRICA = RAIZ / "fabrica"
ENTRENAMIENTO = FABRICA / "entrenamiento"
LOCAL = ENTRENAMIENTO / "local"
SALIDA_T3 = ENTRENAMIENTO / "salida" / "t3"
REGISTRO_T2X = FABRICA / "evaluacion" / "registro-t2x"

sys.path.insert(0, str(ENTRENAMIENTO / "laboratorio"))
import paquetes  # noqa: E402,F401
from regenerar import ruta_recorte  # noqa: E402

DESCONOCIDO = "desconocido"
MEZCLA_T2X = {"vocabulario": 0.4476, "fuera_vocabulario": 0.3914, "desconocido": 0.161}
OBJETIVO_T3 = {
    "min_precision": 0.975,
    "min_wilson_precision": 0.95,
    "min_li_cobertura": 0.40,
    "min_auroc": 0.90,
    "max_ece": 0.03,
}

MEDIA_IMAGENET = np.array([0.485, 0.456, 0.406], dtype=np.float32)
DESV_IMAGENET = np.array([0.229, 0.224, 0.225], dtype=np.float32)
TAMANO_ENTRADA = 224


def leer_json(ruta: Path) -> dict:
    return json.loads(Path(ruta).read_text(encoding="utf-8"))


def escribir_json(ruta: Path, datos: dict) -> None:
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_suffix(ruta.suffix + ".tmp")
    tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(ruta)


def cargar_lote_t2x(
    lote: Path | None = None,
    *,
    permitir_desarrollo_final: bool = False,
) -> tuple[list[dict], list[str], set[str]]:
    """Carga filas válidas del lote T2-X certificado excluyendo los 127 ids de K3.

    Por seguridad, la partición `desarrollo` (desarrollo final) se filtra por defecto
    para garantizar que nunca se acceda a ella durante la búsqueda libre.
    """
    base_lote = Path(lote) if lote is not None else (LOCAL / "t2x" / "lote")
    if not (base_lote / "entrega.json").is_file():
        base_lote = REGISTRO_T2X
    entrega = leer_json(base_lote / "entrega.json")
    vocabulario = list(entrega["vocabulario"])
    excluir = set(leer_json(REGISTRO_T2X / "exclusiones-k3.json")["ids"])
    filas = []
    for ruta in sorted(base_lote.glob("manifiesto-*.jsonl.gz")):
        with gzip.open(ruta, "rt", encoding="utf-8") as f:
            for linea in f:
                if not linea.strip():
                    continue
                fila = json.loads(linea)
                if fila["id"] in excluir:
                    continue
                if fila["particion"] == "desarrollo" and not permitir_desarrollo_final:
                    continue
                filas.append(fila)
    return filas, vocabulario, excluir


def metadatos_filas(filas: list[dict], vocabulario: list[str]) -> dict[str, np.ndarray]:
    """Construye vectores de rol, clase, origen, grupo y estrato compatibles con metricas.medir."""
    voc = np.array(vocabulario)
    voc_map = {c: i for i, c in enumerate(vocabulario)}
    rol = np.array([f["particion"] for f in filas])
    clase = np.array([f["clase"] for f in filas])
    y_voc = np.array([voc_map.get(f["clase"], -1) for f in filas], dtype=np.int64)
    # Estrato: 0 = vocabulario, 1 = fuera_vocabulario, 2 = desconocido
    estrato = np.array(
        [0 if f["clase"] in voc_map else (2 if f["clase"] == DESCONOCIDO else 1) for f in filas],
        dtype=np.int64,
    )
    origen = np.array(
        [
            f"{DESCONOCIDO}:{f.get('clase_origen', '')}" if f["clase"] == DESCONOCIDO else f["clase"]
            for f in filas
        ]
    )
    grupo = np.array(
        [
            f'{f["conjunto"]}/{f.get("instancia_fisica", f["grupo"]) if f["particion"] == "entrenamiento" else f["grupo"]}'
            for f in filas
        ]
    )
    return {
        "rol": rol,
        "clase": clase,
        "y_voc": y_voc,
        "estrato": estrato,
        "origen": origen,
        "grupo": grupo,
        "vocabulario": voc,
    }


def preprocesar_imagen(im: Image.Image) -> np.ndarray:
    """Preprocesado exacto del evaluador (bicúbica 224x224, RGB, 1/255, ImageNet)."""
    im = im.convert("RGB").resize((TAMANO_ENTRADA, TAMANO_ENTRADA), Image.Resampling.BICUBIC)
    a = np.asarray(im, dtype=np.float32) * (1.0 / 255.0)
    return ((a - MEDIA_IMAGENET) / DESV_IMAGENET).transpose(2, 0, 1).astype(np.float32, copy=False)


def aplicar_aumento(im: Image.Image, modo: str, rng: random.Random) -> Image.Image:
    """Aumentos controlados de imagen: espejo horizontal, recorte leve y color."""
    im = im.convert("RGB")
    if modo == "original":
        return im
    if modo == "espejo":
        return im.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    if modo in {"aumento1", "aumento2"}:
        if rng.random() < 0.5:
            im = im.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        w, h = im.size
        # Recorte aleatorio conservando el objeto principal (72%-100% del área).
        escala = rng.uniform(0.75, 0.98)
        aspecto = rng.uniform(0.88, 1.14)
        nw = max(8, min(w, int(round(w * (escala * aspecto) ** 0.5))))
        nh = max(8, min(h, int(round(h * (escala / aspecto) ** 0.5))))
        x0 = rng.randint(0, max(0, w - nw))
        y0 = rng.randint(0, max(0, h - nh))
        im = im.crop((x0, y0, x0 + nw, y0 + nh))
        # Color suave (brillo, contraste y saturación) para robustez de iluminación.
        im = ImageEnhance.Brightness(im).enhance(rng.uniform(0.82, 1.18))
        im = ImageEnhance.Contrast(im).enhance(rng.uniform(0.82, 1.18))
        im = ImageEnhance.Color(im).enhance(rng.uniform(0.80, 1.22))
        return im
    raise ValueError(f"Modo de aumento desconocido: {modo}")


def cargar_tensor_recorte(
    base_recortes: Path,
    fila: dict,
    *,
    modo: str = "original",
    verificar_sha: bool = True,
    semilla_aumento: int = 17,
) -> np.ndarray:
    """Carga un recorte certificado, verifica su SHA-256 opcionalmente y devuelve [3,224,224] fp32."""
    ruta = ruta_recorte(base_recortes, fila)
    datos = ruta.read_bytes()
    if verificar_sha and hashlib.sha256(datos).hexdigest() != fila["sha256"]:
        raise ValueError(f"SHA-256 distinto del registro para {fila['id']}")
    from io import BytesIO

    with Image.open(BytesIO(datos)) as im:
        if modo != "original":
            h = int(hashlib.sha256(f"{semilla_aumento}:{modo}:{fila['id']}".encode()).hexdigest()[:16], 16)
            im = aplicar_aumento(im, modo, random.Random(h))
        return preprocesar_imagen(im)
