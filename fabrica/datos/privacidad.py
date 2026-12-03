"""Filtro de privacidad endurecido de la fábrica de datos de AXIOM 3.0 (carril antigravity, A5).

Reglas deterministas:
- Descarta todo recorte de clase excluida o ajena a las clases activas de coordinacion/taxonomia/objetos.json.
- Descarta toda caja con geometría inválida (fuera de [0, 1] o área no positiva).
- **Intersección cero (> 0,0):** cualquier intersección positiva con cajas de ``rostro``, ``cabeza`` o
  ``matricula`` descarta el recorte inmediatamente, sin importar lo pequeña que sea.
- **Umbral de solape (>= 0,1):** para ``persona`` y ``cuerpo_humano`` (y demás categorías sensibles como
  documento, tarjeta, arma o pantalla con texto personal).

Preparación para F1 (segunda opinión local con OWLv2, SIN descargar ni ejecutar modelos en F0):
- Interfaz determinista ``evaluar_segunda_opinion`` sobre detecciones ``person``, ``human hand`` y
  ``license plate`` (detección pura; prohibido reconocimiento facial, biometría o vectores de cara).
- Cálculo de recuperación frente a cajas humanas de validación y límite superior de Wilson (plan §2.3).

Formato canónico de caja (contrato etiqueta.schema.json): [x, y, ancho, alto] normalizados en [0, 1].
"""
from __future__ import annotations

import math
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "fabrica" / "comun"))
import axiom3  # noqa: E402

UMBRAL_SOLAPE = 0.1
TIPOS_INTERSECCION_CERO = frozenset({"rostro", "cabeza", "matricula"})
TIPOS_PERSONA = frozenset({"persona", "rostro", "cabeza", "cuerpo_humano"})
TIPOS_SENSIBLES = TIPOS_PERSONA | frozenset({"matricula", "documento", "tarjeta", "arma", "pantalla_texto"})

# Segunda opinión F1 con OWLv2 (detección de objetos sensibles; nunca reconocimiento facial ni biometría).
MODELO_SEGUNDA_OPINION_F1 = "owlv2-base-patch16-ensemble@1.0.0"
PROMPTS_SEGUNDA_OPINION_F1 = ("person", "human hand", "license plate")
MAPA_ETIQUETA_SEGUNDA_OPINION = {
    "person": "persona",
    "human hand": "cuerpo_humano",
    "license plate": "matricula",
}
TERMINOS_BIOMETRIA_PROHIBIDOS = frozenset(
    {"identity", "face recognition", "biometric", "face embedding", "identify person", "facial id"}
)


@dataclass(frozen=True)
class CajaSensible:
    """Caja sensible normalizada [x, y, ancho, alto] con su categoría y origen."""

    caja: tuple[float, float, float, float]
    tipo: str = "persona"
    origen: str = "humana_conjunto"

    def __post_init__(self) -> None:
        if self.tipo not in TIPOS_SENSIBLES:
            raise ValueError(f"Tipo sensible desconocido: {self.tipo}")
        if not caja_valida(self.caja):
            raise ValueError(f"Caja sensible inválida: {self.caja}")


@dataclass(frozen=True)
class DeteccionMaestro:
    """Detección producida por el filtro de segunda opinión (OWLv2 en F1)."""

    caja: tuple[float, float, float, float]
    etiqueta: str
    puntuacion: float
    modelo: str = MODELO_SEGUNDA_OPINION_F1

    def __post_init__(self) -> None:
        if not caja_valida(self.caja):
            raise ValueError(f"Caja de detección inválida: {self.caja}")
        if not (0.0 <= float(self.puntuacion) <= 1.0):
            raise ValueError(f"Puntuación fuera de [0, 1]: {self.puntuacion}")


@dataclass
class RegistroDescartes:
    """Contabilidad acumulativa de recortes evaluados y descartados por motivo."""

    evaluados: int = 0
    aceptados: int = 0
    descartados_por_motivo: Counter = field(default_factory=Counter)

    def registrar(self, aceptada: bool, motivo: str | None = None) -> None:
        self.evaluados += 1
        if aceptada:
            self.aceptados += 1
        else:
            self.descartados_por_motivo[motivo or "desconocido"] += 1

    @property
    def total_descartados(self) -> int:
        return self.evaluados - self.aceptados

    def resumen(self) -> dict:
        return {
            "evaluados": self.evaluados,
            "aceptados": self.aceptados,
            "descartados": self.total_descartados,
            "por_motivo": dict(sorted(self.descartados_por_motivo.items())),
        }


def desde_xyxy(xmin: float, ymin: float, xmax: float, ymax: float) -> tuple[float, float, float, float]:
    """Convierte [xmin, ymin, xmax, ymax] normalizados al formato canónico [x, y, ancho, alto]."""
    return (float(xmin), float(ymin), float(xmax - xmin), float(ymax - ymin))


def desde_openimages(xmin: float, xmax: float, ymin: float, ymax: float) -> tuple[float, float, float, float]:
    """Convierte columnas (XMin, XMax, YMin, YMax) de Open Images al formato canónico [x, y, ancho, alto]."""
    return desde_xyxy(xmin, ymin, xmax, ymax)


def caja_valida(caja: tuple[float, float, float, float] | list[float]) -> bool:
    """Comprueba que [x, y, ancho, alto] esté normalizada en [0, 1] con área positiva y valores finitos."""
    if len(caja) != 4:
        return False
    vals = [float(v) for v in caja]
    if not all(math.isfinite(v) for v in vals):
        return False
    x, y, w, h = vals
    return (
        0.0 <= x <= 1.0
        and 0.0 <= y <= 1.0
        and w > 0.0
        and h > 0.0
        and x + w <= 1.0 + 1e-9
        and y + h <= 1.0 + 1e-9
    )


def area_interseccion(
    a: tuple[float, float, float, float] | list[float],
    b: tuple[float, float, float, float] | list[float],
) -> float:
    """Área de intersección entre dos cajas [x, y, ancho, alto]."""
    ax, ay, aw, ah = (float(v) for v in a)
    bx, by, bw, bh = (float(v) for v in b)
    if aw <= 0.0 or ah <= 0.0 or bw <= 0.0 or bh <= 0.0:
        return 0.0
    ix = max(0.0, min(ax + aw, bx + bw) - max(ax, bx))
    iy = max(0.0, min(ay + ah, by + bh) - max(ay, by))
    return ix * iy


def hay_interseccion(
    a: tuple[float, float, float, float] | list[float],
    b: tuple[float, float, float, float] | list[float],
) -> bool:
    """True si el área de intersección entre a y b es estrictamente positiva (> 0)."""
    return area_interseccion(a, b) > 0.0


def iou(
    a: tuple[float, float, float, float] | list[float],
    b: tuple[float, float, float, float] | list[float],
) -> float:
    """Intersección sobre unión (IoU) entre dos cajas [x, y, ancho, alto]."""
    inter = area_interseccion(a, b)
    if inter <= 0.0:
        return 0.0
    area_a = float(a[2]) * float(a[3])
    area_b = float(b[2]) * float(b[3])
    union = area_a + area_b - inter
    return inter / union if union > 0.0 else 0.0


def fraccion_cubierta(
    caja_objeto: tuple[float, float, float, float] | list[float],
    caja_sensible: tuple[float, float, float, float] | list[float],
) -> float:
    """Fracción del área de caja_objeto cubierta por caja_sensible (en [0, 1])."""
    ow, oh = float(caja_objeto[2]), float(caja_objeto[3])
    area = ow * oh
    if area <= 0.0:
        return 0.0
    return min(1.0, area_interseccion(caja_objeto, caja_sensible) / area)


def _clases_activas_ids() -> set[str]:
    return {c["id"] for c in axiom3.clases_activas()}


def _clases_excluidas_ids() -> set[str]:
    return {x["id"] for x in axiom3.taxonomia()["excluidas"]}


def evaluar_recorte(
    caja_objeto: tuple[float, float, float, float] | list[float],
    cajas_sensibles: list[CajaSensible | tuple[float, float, float, float] | list[float]],
    *,
    clase: str | None = None,
    umbral: float = UMBRAL_SOLAPE,
    registro: RegistroDescartes | None = None,
    clases_activas: set[str] | None = None,
    clases_excluidas: set[str] | None = None,
) -> dict:
    """Evalúa un recorte y devuelve un diccionario compatible con etiqueta.schema.json#/properties/privacidad.

    Reglas:
    - ``rostro``, ``cabeza`` y ``matricula``: descarta ante **cualquier intersección** (> 0).
    - ``persona``, ``cuerpo_humano`` y demás sensibles: descarta si solape >= ``umbral`` (0,1 por defecto).
    """
    if not caja_valida(caja_objeto):
        resultado = {"solape_persona": 0.0, "descartada": True, "motivo": "caja_invalida"}
        if registro is not None:
            registro.registrar(False, resultado["motivo"])
        return resultado

    if clase is not None:
        excluidas = _clases_excluidas_ids() if clases_excluidas is None else clases_excluidas
        activas = _clases_activas_ids() if clases_activas is None else clases_activas
        if clase in excluidas:
            resultado = {"solape_persona": 0.0, "descartada": True, "motivo": f"clase_excluida:{clase}"}
            if registro is not None:
                registro.registrar(False, "clase_excluida")
            return resultado
        if clase not in activas:
            resultado = {"solape_persona": 0.0, "descartada": True, "motivo": f"clase_no_activa:{clase}"}
            if registro is not None:
                registro.registrar(False, "clase_no_activa")
            return resultado

    max_solape_persona = 0.0
    max_solape_cuerpo = 0.0
    tipo_cuerpo_disparo: str | None = None
    max_otro_solape = 0.0
    tipo_otro: str | None = None
    tipo_cero_disparo: str | None = None
    max_solape_cero = 0.0

    for item in cajas_sensibles:
        if isinstance(item, CajaSensible):
            caja_s, tipo_s = item.caja, item.tipo
        else:
            caja_s, tipo_s = tuple(float(v) for v in item), "persona"
        s = fraccion_cubierta(caja_objeto, caja_s)
        if tipo_s in TIPOS_PERSONA and s > max_solape_persona:
            max_solape_persona = s

        if tipo_s in TIPOS_INTERSECCION_CERO:
            if hay_interseccion(caja_objeto, caja_s) and s >= max_solape_cero:
                max_solape_cero = s
                tipo_cero_disparo = tipo_s
        elif tipo_s in TIPOS_PERSONA:
            if s > max_solape_cuerpo:
                max_solape_cuerpo = s
                tipo_cuerpo_disparo = tipo_s
        else:
            if s > max_otro_solape:
                max_otro_solape = s
                tipo_otro = tipo_s

    solape_redondeado = round(max_solape_persona, 6)

    # Prioridad 1: intersección cero para cara, cabeza y matrícula.
    if tipo_cero_disparo is not None:
        motivo = f"interseccion_{tipo_cero_disparo}"
        resultado = {"solape_persona": solape_redondeado, "descartada": True, "motivo": motivo}
        if registro is not None:
            registro.registrar(False, motivo)
        return resultado

    # Prioridad 2: umbral 0,1 para cuerpo humano y personas.
    if max_solape_cuerpo >= umbral - 1e-12:
        motivo = f"solape_{tipo_cuerpo_disparo or 'persona'}"
        resultado = {"solape_persona": solape_redondeado, "descartada": True, "motivo": motivo}
        if registro is not None:
            registro.registrar(False, motivo)
        return resultado

    # Prioridad 3: resto de categorías sensibles (documento, tarjeta, arma, pantalla_texto).
    if max_otro_solape >= umbral - 1e-12:
        motivo = f"solape_{tipo_otro}"
        resultado = {"solape_persona": solape_redondeado, "descartada": True, "motivo": motivo}
        if registro is not None:
            registro.registrar(False, motivo)
        return resultado

    resultado = {"solape_persona": solape_redondeado, "descartada": False}
    if registro is not None:
        registro.registrar(True)
    return resultado


def filtrar_recortes(
    recortes: list[dict],
    cajas_sensibles: list[CajaSensible | tuple[float, float, float, float] | list[float]],
    *,
    umbral: float = UMBRAL_SOLAPE,
) -> tuple[list[dict], RegistroDescartes]:
    """Filtra una lista de recortes ({caja, clase?, ...}) y devuelve (aceptados, registro)."""
    activas = _clases_activas_ids()
    excluidas = _clases_excluidas_ids()
    registro = RegistroDescartes()
    aceptados: list[dict] = []
    for rec in recortes:
        priv = evaluar_recorte(
            rec["caja"],
            cajas_sensibles,
            clase=rec.get("clase"),
            umbral=umbral,
            registro=registro,
            clases_activas=activas,
            clases_excluidas=excluidas,
        )
        if not priv["descartada"]:
            copia = dict(rec)
            copia["privacidad"] = priv
            aceptados.append(copia)
    return aceptados, registro


def validar_prompts_segunda_opinion(prompts: tuple[str, ...] | list[str]) -> tuple[str, ...]:
    """Verifica que los prompts de segunda opinión se limiten a detección no biométrica permitida."""
    limpios = tuple(p.strip().lower() for p in prompts)
    if not limpios:
        raise ValueError("La lista de prompts de segunda opinión no puede estar vacía")
    for p in limpios:
        if any(prohibido in p for prohibido in TERMINOS_BIOMETRIA_PROHIBIDOS):
            raise PermissionError(f"Prompt biométrico/identificación prohibido en AXIOM 3.0: {p!r}")
        if p not in MAPA_ETIQUETA_SEGUNDA_OPINION:
            raise ValueError(
                f"Prompt fuera del conjunto autorizado para segunda opinión ({PROMPTS_SEGUNDA_OPINION_F1}): {p!r}"
            )
    return limpios


def evaluar_segunda_opinion(
    caja_objeto: tuple[float, float, float, float] | list[float],
    detecciones: list[DeteccionMaestro],
    *,
    umbral_puntuacion: float = 0.15,
    umbral_solape: float = UMBRAL_SOLAPE,
    registro: RegistroDescartes | None = None,
) -> dict:
    """Aplica el segundo filtro local (OWLv2 en F1) sobre detecciones ya calculadas o simuladas.

    No ejecuta ni descarga ningún modelo; valida las etiquetas permitidas (person, human hand,
    license plate), convierte las detecciones >= umbral_puntuacion a CajaSensible y aplica las
    mismas reglas deterministas (intersección cero para matrícula, >= 0,1 para persona/mano).
    """
    cajas_sensibles: list[CajaSensible] = []
    for det in detecciones:
        etiqueta = det.etiqueta.strip().lower()
        validar_prompts_segunda_opinion((etiqueta,))
        if det.puntuacion < umbral_puntuacion:
            continue
        cajas_sensibles.append(
            CajaSensible(det.caja, tipo=MAPA_ETIQUETA_SEGUNDA_OPINION[etiqueta], origen=f"maestro:{det.modelo}")
        )
    res = evaluar_recorte(caja_objeto, cajas_sensibles, umbral=umbral_solape)
    if res["descartada"]:
        motivo = f"segunda_opinion_{res['motivo']}"
        res = {**res, "motivo": motivo}
        if registro is not None:
            registro.registrar(False, motivo)
    elif registro is not None:
        registro.registrar(True)
    return res


def medir_recuperacion_personas(
    detecciones_por_imagen: dict[str, list[DeteccionMaestro]],
    gt_personas_por_imagen: dict[str, list[tuple[float, float, float, float]]],
    *,
    umbral_puntuacion: float = 0.15,
    iou_min: float = 0.5,
) -> dict:
    """Mide la recuperación (recall) del filtro de segunda opinión frente a cajas humanas de persona."""
    total_gt = 0
    recuperadas = 0
    for img_id, gts in sorted(gt_personas_por_imagen.items()):
        preds = [
            d.caja
            for d in detecciones_por_imagen.get(img_id, [])
            if d.puntuacion >= umbral_puntuacion and d.etiqueta.strip().lower() in ("person", "human hand")
        ]
        for gt in gts:
            total_gt += 1
            if any(iou(gt, p) >= iou_min for p in preds):
                recuperadas += 1
    recall = (recuperadas / total_gt) if total_gt > 0 else None
    return {
        "cajas_persona_gt": total_gt,
        "recuperadas": recuperadas,
        "recuperacion": round(recall, 6) if recall is not None else None,
        "iou_min": iou_min,
        "umbral_puntuacion": umbral_puntuacion,
    }


def limite_superior_wilson(hallazgos: int, n: int, z: float = 1.959963984540054) -> float:
    """Límite superior del intervalo de confianza de Wilson para la tasa residual de privacidad (plan §2.3)."""
    if n <= 0 or hallazgos < 0 or hallazgos > n:
        raise ValueError(f"Parámetros inválidos para Wilson: hallazgos={hallazgos}, n={n}")
    p = hallazgos / n
    z2 = z * z
    denom = 1.0 + z2 / n
    centro = p + z2 / (2.0 * n)
    margen = z * math.sqrt((p * (1.0 - p) + z2 / (4.0 * n)) / n)
    return (centro + margen) / denom
