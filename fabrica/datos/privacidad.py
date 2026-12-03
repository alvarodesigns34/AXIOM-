"""Filtro de privacidad de la fábrica de datos de AXIOM 3.0 (carril antigravity, A5).

Descarta todo recorte que:
- pertenezca a una clase excluida o ajena a las clases activas de coordinacion/taxonomia/objetos.json;
- tenga geometría inválida (fuera de [0, 1] o área no positiva);
- solape >= 0,1 de su propia área con una caja sensible (persona, rostro, parte del cuerpo,
  matrícula, documento/tarjeta, arma o pantalla con texto personal legible).

Formato canónico de caja (contrato etiqueta.schema.json): [x, y, ancho, alto] normalizados en [0, 1].
"""
from __future__ import annotations

import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "fabrica" / "comun"))
import axiom3  # noqa: E402

UMBRAL_SOLAPE = 0.1
TIPOS_PERSONA = frozenset({"persona", "rostro", "cuerpo_humano"})
TIPOS_SENSIBLES = TIPOS_PERSONA | frozenset({"matricula", "documento", "tarjeta", "arma", "pantalla_texto"})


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
    """Comprueba que [x, y, ancho, alto] esté normalizada en [0, 1] con área positiva."""
    if len(caja) != 4:
        return False
    x, y, w, h = (float(v) for v in caja)
    return (
        0.0 <= x <= 1.0
        and 0.0 <= y <= 1.0
        and w > 0.0
        and h > 0.0
        and x + w <= 1.0 + 1e-9
        and y + h <= 1.0 + 1e-9
    )


def fraccion_cubierta(
    caja_objeto: tuple[float, float, float, float] | list[float],
    caja_sensible: tuple[float, float, float, float] | list[float],
) -> float:
    """Fracción del área de caja_objeto cubierta por caja_sensible (en [0, 1])."""
    ox, oy, ow, oh = (float(v) for v in caja_objeto)
    sx, sy, sw, sh = (float(v) for v in caja_sensible)
    area = ow * oh
    if area <= 0.0 or sw <= 0.0 or sh <= 0.0:
        return 0.0
    ix = max(0.0, min(ox + ow, sx + sw) - max(ox, sx))
    iy = max(0.0, min(oy + oh, sy + sh) - max(oy, sy))
    return min(1.0, (ix * iy) / area)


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

    Siempre incluye ``solape_persona`` (máximo solape con cajas de persona/rostro/cuerpo) y
    ``descartada`` (bool); añade ``motivo`` solo cuando ``descartada`` es True.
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
    max_otro_solape = 0.0
    tipo_otro: str | None = None
    tipo_persona_disparo: str | None = None

    for item in cajas_sensibles:
        if isinstance(item, CajaSensible):
            caja_s, tipo_s = item.caja, item.tipo
        else:
            caja_s, tipo_s = tuple(float(v) for v in item), "persona"
        s = fraccion_cubierta(caja_objeto, caja_s)
        if tipo_s in TIPOS_PERSONA:
            if s > max_solape_persona:
                max_solape_persona = s
                tipo_persona_disparo = tipo_s
        else:
            if s > max_otro_solape:
                max_otro_solape = s
                tipo_otro = tipo_s

    solape_redondeado = round(max_solape_persona, 6)
    if max_solape_persona >= umbral - 1e-12:
        motivo = f"solape_{tipo_persona_disparo or 'persona'}"
        resultado = {"solape_persona": solape_redondeado, "descartada": True, "motivo": motivo}
        if registro is not None:
            registro.registrar(False, motivo)
        return resultado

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
