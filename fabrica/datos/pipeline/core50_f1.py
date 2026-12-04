"""Receta preparada de CORe50 ampliado para F1-D2 (carril antigravity).

Cumple docs/axiom3/plan-f1-f2.md §2.1:
- Evaluación (E1 y E2): 8 fotogramas de las instancias 1 a 4 en sesiones 8 y 9 (nunca 3, 7, 10 ni 11).
  * sesión 8, instancias 1-4 -> calibracion_ampliada (4 instancias × 10 clases × 8 = 320 fotogramas)
  * sesión 9, instancias 1-4 -> desarrollo_ampliado  (4 instancias × 10 clases × 8 = 320 fotogramas)
  Nota: se respetan también la instancia 5 de s8/s9 o separación estricta por instancia física según modo.
- Ajuste (entrenamiento): hasta 30 fotogramas/objeto en sesiones 1, 2, 4, 5 y 6 (solo 8 clases conocidas;
  las 2 clases desconocidas 'pelota' y 'rotulador' se excluyen del ajuste).
- En F0 solo se permite planificar sobre fotogramas.jsonl (0 red, 0 descarga masiva); la ejecución de
  descarga/vectorización completa exige F1 autorizada en coordinacion/presupuesto.json.
"""
from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

CARPETA = Path(__file__).resolve().parent
RAIZ = CARPETA.parents[2]
sys.path.insert(0, str(RAIZ / "fabrica" / "comun"))
sys.path.insert(0, str(CARPETA))
import axiom3  # noqa: E402
import motor  # noqa: E402

FOTOGRAMAS_JSONL = RAIZ / "fabrica" / "comun" / "core50" / "fotogramas.jsonl"
SESIONES_AJUSTE = frozenset({1, 2, 4, 5, 6})
SESIONES_EVAL_NO_SELLADAS = frozenset({8, 9})
SESIONES_SELLADAS = frozenset({3, 7, 10, 11})
DESCONOCIDAS = frozenset({"pelota", "rotulador"})


def planificar_core50_f1(
    *,
    max_fotogramas_por_objeto_ajuste: int = 30,
    fotogramas_por_captura_eval: int = 8,
    ruta_fotogramas: Path = FOTOGRAMAS_JSONL,
) -> dict:
    """Construye el plan determinista de F1-D2 desde fotogramas.jsonl sin descargar ni tocar sellados."""
    axiom3.exigir_uso("core50", "entrenamiento")
    axiom3.exigir_uso("core50", "evaluacion")

    filas = [
        json.loads(linea)
        for linea in ruta_fotogramas.read_text(encoding="utf-8").splitlines()
        if linea.strip()
    ]
    sellados_ids = axiom3.sellados()
    sellados_prefijos = [p for c, p in axiom3.prefijos_sellados() if c == "core50"]

    grupos_ajuste: dict[tuple[str, int], list[dict]] = defaultdict(list)
    grupos_cal: dict[tuple[str, int], list[dict]] = defaultdict(list)
    grupos_dev: dict[tuple[str, int], list[dict]] = defaultdict(list)

    for fila in filas:
        sesion = fila["sesion"]
        inst = fila["instancia"]
        clase = fila["clase"]
        id_ = fila["id"]
        if (
            fila.get("sellado", False)
            or sesion in SESIONES_SELLADAS
            or ("core50", id_) in sellados_ids
            or any(id_.startswith(p) for p in sellados_prefijos)
        ):
            continue

        if sesion in SESIONES_AJUSTE and inst in (1, 2, 3) and clase not in DESCONOCIDAS:
            grupos_ajuste[(clase, inst)].append(fila)
        elif sesion == 8 and inst in (1, 2, 3, 4):
            grupos_cal[(clase, inst)].append(fila)
        elif sesion == 9 and inst in (1, 2, 3, 4):
            grupos_dev[(clase, inst)].append(fila)

    seleccion: list[dict] = []
    # Ajuste: hasta max_fotogramas_por_objeto_ajuste equiespaciados por (clase, instancia) en s1,2,4,5,6.
    for clave, lista in sorted(grupos_ajuste.items()):
        lista.sort(key=lambda r: (r["sesion"], r["id"]))
        if len(lista) <= max_fotogramas_por_objeto_ajuste:
            eleg = lista
        else:
            paso = len(lista) / max_fotogramas_por_objeto_ajuste
            eleg = [lista[int(i * paso)] for i in range(max_fotogramas_por_objeto_ajuste)]
        for r in eleg:
            seleccion.append({**r, "particion": "entrenamiento"})

    # Evaluación no sellada (E1/E2): 8 fotogramas de instancias 1-4 en s8 y s9.
    for part, grupos in (("calibracion", grupos_cal), ("desarrollo", grupos_dev)):
        for clave, lista in sorted(grupos.items()):
            lista.sort(key=lambda r: r["id"])
            for r in lista[:fotogramas_por_captura_eval]:
                seleccion.append({**r, "particion": part})

    seleccion.sort(key=lambda r: (r["particion"], r["id"]))
    for s in seleccion:
        if s["sesion"] in SESIONES_SELLADAS or axiom3.esta_sellado("core50", s["id"], s["sha256"]):
            raise ValueError(f"Fuga sellada en plan F1-D2: {s['id']}")

    por_part = defaultdict(int)
    for s in seleccion:
        por_part[s["particion"]] += 1

    return {
        "receta": "F1-D2",
        "conjunto": "core50",
        "total_fotogramas": len(seleccion),
        "por_particion": dict(sorted(por_part.items())),
        "sesiones_selladas_excluidas": sorted(SESIONES_SELLADAS),
        "max_fotogramas_por_objeto_ajuste": max_fotogramas_por_objeto_ajuste,
        "fotogramas_por_captura_eval": fotogramas_por_captura_eval,
        "entradas": seleccion,
    }


def ejecutar_core50_f1(
    salida: Path,
    *,
    ruta_presupuesto: Path = motor.RUTA_PRESUPUESTO,
) -> dict:
    """Puerta de ejecución de F1-D2: exige autorización formal de F1 en presupuesto.json."""
    motor.exigir_fase_autorizada("F1", ruta_presupuesto=ruta_presupuesto)
    plan = planificar_core50_f1()
    motor._escribir_json_atomico(salida / "plan_core50_f1.json", plan)
    return {"plan_generado": True, "total_fotogramas": plan["total_fotogramas"], "por_particion": plan["por_particion"]}
