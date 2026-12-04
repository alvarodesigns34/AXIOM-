"""Segunda opinión no biométrica de privacidad con EfficientDet-Lite0 (public/models/detector.tflite).

Cumple estrictamente el protocolo D-V congelado por el integrador
(`coordinacion/solicitudes/claude-20261204-f1-decisiones-antigravity.md` §3):
- Artefacto local verificado por SHA-256 (`0720bf247bd76e6594ea28fa9c6f7c5242be774818997dbbeffc4da460c723bb`,
  Apache-2.0 en `coordinacion/registro/modelos/base-efficientdet-lite0.json`), cero descargas externas.
- Se ejecuta sobre la imagen original en memoria (nunca persiste originales en disco).
- Detecta exclusivamente la clase COCO 0 (`person`) con decodificación exacta de los 19 206 anchors de
  EfficientDet-Lite0 (`image_size=320`, `min_level=3..7`, `num_scales=3`, `aspect_ratios=[1.0, 2.0, 0.5]`,
  `anchor_scale=3.0`) y NMS voraz (IoU 0,50).
- Descarta el recorte si alguna detección `person` con puntuación >= 0,30 cubre >= 0,10 del área del recorte.
- Registra en cada fila `segunda_opinion = {modelo, sha256, umbral, detecciones_persona, descartada}`.
- Limitación explícita documentada (reducción de alcance D-V): EfficientDet-Lite0 no dispone de clases
  «human hand» ni «license plate»; para matrículas, caras y cabezas sigue activo el filtro primario A5.
"""
from __future__ import annotations

import math
import sys
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image

CARPETA = Path(__file__).resolve().parent
RAIZ = CARPETA.parents[1]
sys.path.insert(0, str(RAIZ / "fabrica" / "comun"))
sys.path.insert(0, str(CARPETA))
import axiom3  # noqa: E402
import privacidad  # noqa: E402

MODELO_ID = "efficientdet-lite0@1.0.0"
ARTEFACTO_DEFECTO = RAIZ / "public" / "models" / "detector.tflite"
SHA256_ESPERADO = "0720bf247bd76e6594ea28fa9c6f7c5242be774818997dbbeffc4da460c723bb"
UMBRAL_PERSONA_CONGELADO = 0.30
UMBRAL_SOLAPE_CONGELADO = 0.0  # Medida M2 (claude-20261204-k3-paquete-t1-36.md): solape > 0 descarta el recorte
TAM_ENTRADA = 320
INDICE_PERSONA_COCO = 0
IOU_NMS = 0.50


def _generar_anchors_efficientdet_lite0() -> np.ndarray:
    """Genera los 19 206 anchors exactos de EfficientDet-Lite0 (320x320, niveles P3..P7, anchor_scale=3.0)."""
    feat_sizes = [320]
    for _ in range(7):
        feat_sizes.append(math.ceil(feat_sizes[-1] / 2))

    boxes_all: list[np.ndarray] = []
    for level in range(3, 8):
        f_sz = feat_sizes[level]
        stride = 320.0 / float(f_sz)
        x = np.arange(stride / 2.0, 320.0, stride, dtype=np.float32)
        y = np.arange(stride / 2.0, 320.0, stride, dtype=np.float32)
        xv, yv = np.meshgrid(x, y)
        xv = xv.reshape(-1)
        yv = yv.reshape(-1)

        boxes_level: list[np.ndarray] = []
        for scale_oct in range(3):
            octave = scale_oct / 3.0
            base_sz = 3.0 * stride * (2.0**octave)
            for aspect in (1.0, 2.0, 0.5):
                ax = math.sqrt(aspect)
                ay = 1.0 / ax
                hx = (base_sz * ax) / 2.0
                hy = (base_sz * ay) / 2.0
                b = np.stack((yv - hy, xv - hx, yv + hy, xv + hx), axis=1)
                boxes_level.append(b[:, None, :])
        cat = np.concatenate(boxes_level, axis=1).reshape(-1, 4)
        boxes_all.append(cat)

    anchors = np.vstack(boxes_all).astype(np.float32)
    assert anchors.shape == (19206, 4), f"Forma inesperada de anchors: {anchors.shape}"
    return anchors


def _nms_voraz(cajas_yxyx: np.ndarray, scores: np.ndarray, umbral_iou: float = IOU_NMS) -> list[int]:
    if len(scores) == 0:
        return []
    orden = np.argsort(-scores)
    mantener: list[int] = []
    y0, x0, y1, x1 = cajas_yxyx[:, 0], cajas_yxyx[:, 1], cajas_yxyx[:, 2], cajas_yxyx[:, 3]
    areas = np.maximum(0.0, y1 - y0) * np.maximum(0.0, x1 - x0)
    while len(orden) > 0:
        i = int(orden[0])
        mantener.append(i)
        if len(orden) == 1:
            break
        resto = orden[1:]
        iy0 = np.maximum(y0[i], y0[resto])
        ix0 = np.maximum(x0[i], x0[resto])
        iy1 = np.minimum(y1[i], y1[resto])
        ix1 = np.minimum(x1[i], x1[resto])
        inter = np.maximum(0.0, iy1 - iy0) * np.maximum(0.0, ix1 - ix0)
        union = areas[i] + areas[resto] - inter
        iou_vals = np.where(union > 0.0, inter / union, 0.0)
        orden = resto[iou_vals <= umbral_iou]
    return mantener


class DetectorPersonasEfficientDet:
    """Detector local no biométrico de personas sobre EfficientDet-Lite0 INT8 (ai_edge_litert)."""

    def __init__(
        self,
        ruta_modelo: Path = ARTEFACTO_DEFECTO,
        *,
        umbral_persona: float = UMBRAL_PERSONA_CONGELADO,
        umbral_solape: float = UMBRAL_SOLAPE_CONGELADO,
        hilos: int = 1,
    ) -> None:
        ruta_modelo = ruta_modelo.resolve()
        if not ruta_modelo.is_file():
            raise FileNotFoundError(f"No existe el artefacto del detector: {ruta_modelo}")
        sha_actual = axiom3.sha256_archivo(ruta_modelo)
        if sha_actual != SHA256_ESPERADO:
            raise ValueError(f"SHA-256 inesperado para {ruta_modelo}: {sha_actual} != {SHA256_ESPERADO}")

        # Verificar etiqueta 0 == 'person' en los metadatos embebidos del modelo
        with zipfile.ZipFile(ruta_modelo) as zf:
            etiquetas = zf.read("labels.txt").decode("utf-8").splitlines()
            if not etiquetas or etiquetas[INDICE_PERSONA_COCO].strip().lower() != "person":
                raise ValueError(f"Índice 0 del detector no es 'person': {etiquetas[:3]}")

        from ai_edge_litert.interpreter import Interpreter

        self.modelo = MODELO_ID
        self.sha256 = sha_actual
        self.umbral_persona = float(umbral_persona)
        self.umbral_solape = float(umbral_solape)
        self._interp = Interpreter(model_path=str(ruta_modelo), num_threads=int(hilos))
        self._interp.allocate_tensors()
        self._inp = self._interp.get_input_details()[0]
        outs = self._interp.get_output_details()
        # Identificar por forma: (1, 19206, 90) scores y (1, 19206, 4) boxes
        self._idx_scores = next(d["index"] for d in outs if tuple(d["shape"]) == (1, 19206, 90))
        self._idx_boxes = next(d["index"] for d in outs if tuple(d["shape"]) == (1, 19206, 4))

        anchors = _generar_anchors_efficientdet_lite0()
        self._ya = (anchors[:, 0] + anchors[:, 2]) / 2.0
        self._xa = (anchors[:, 1] + anchors[:, 3]) / 2.0
        self._ha = anchors[:, 2] - anchors[:, 0]
        self._wa = anchors[:, 3] - anchors[:, 1]

    def detectar_personas(self, imagen: Image.Image) -> list[dict]:
        """Devuelve detecciones de `person` (puntuación >= umbral_persona) como cajas normalizadas [x, y, w, h]."""
        rgb = imagen.convert("RGB").resize((TAM_ENTRADA, TAM_ENTRADA), Image.Resampling.BILINEAR)
        entrada = np.asarray(rgb, dtype=np.uint8)[None, ...]
        self._interp.set_tensor(self._inp["index"], entrada)
        self._interp.invoke()

        scores_p = self._interp.get_tensor(self._idx_scores)[0, :, INDICE_PERSONA_COCO]
        mascara = scores_p >= self.umbral_persona
        if not np.any(mascara):
            return []

        idxs = np.nonzero(mascara)[0]
        sc = scores_p[idxs].astype(np.float32)
        raw = self._interp.get_tensor(self._idx_boxes)[0, idxs, :].astype(np.float32)

        ty, tx, th, tw = raw[:, 0], raw[:, 1], raw[:, 2], raw[:, 3]
        h = np.exp(np.clip(th, -10.0, 10.0)) * self._ha[idxs]
        w = np.exp(np.clip(tw, -10.0, 10.0)) * self._wa[idxs]
        yc = ty * self._ha[idxs] + self._ya[idxs]
        xc = tx * self._wa[idxs] + self._xa[idxs]

        y0 = np.clip((yc - h / 2.0) / TAM_ENTRADA, 0.0, 1.0)
        x0 = np.clip((xc - w / 2.0) / TAM_ENTRADA, 0.0, 1.0)
        y1 = np.clip((yc + h / 2.0) / TAM_ENTRADA, 0.0, 1.0)
        x1 = np.clip((xc + w / 2.0) / TAM_ENTRADA, 0.0, 1.0)

        valid = (x1 > x0) & (y1 > y0)
        if not np.any(valid):
            return []
        y0, x0, y1, x1, sc = y0[valid], x0[valid], y1[valid], x1[valid], sc[valid]
        cajas_yxyx = np.stack((y0, x0, y1, x1), axis=1)
        keep = _nms_voraz(cajas_yxyx, sc, IOU_NMS)

        return [
            {
                "caja_xywh": (float(x0[k]), float(y0[k]), float(x1[k] - x0[k]), float(y1[k] - y0[k])),
                "puntuacion": round(float(sc[k]), 4),
            }
            for k in keep
        ]

    def evaluar_recorte(
        self,
        caja_recorte_xywh: tuple[float, float, float, float] | list[float],
        detecciones_persona: list[dict],
    ) -> tuple[dict, float]:
        """Evalúa si alguna detección `person` solapa >= umbral_solape con el recorte.

        Devuelve (diccionario `segunda_opinion` conforme a `fila-f1.schema.json`, solape_max).
        """
        max_solape = 0.0
        for det in detecciones_persona:
            s = privacidad.fraccion_cubierta(caja_recorte_xywh, det["caja_xywh"])
            if s > max_solape:
                max_solape = s
        if self.umbral_solape <= 0.0:
            descartada = max_solape > 0.0
        else:
            descartada = max_solape >= self.umbral_solape - 1e-12
        registro = {
            "modelo": self.modelo,
            "sha256": self.sha256,
            "umbral": self.umbral_persona,
            "detecciones_persona": len(detecciones_persona),
            "descartada": bool(descartada),
        }
        return registro, round(float(max_solape), 6)
