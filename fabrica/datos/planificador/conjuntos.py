"""Gestión avanzada de conjuntos, manifiestos disjuntos e informes de auditoría (carril antigravity, B4).

Genera de forma automática y atómica:
- Manifiestos separados por partición: entrenamiento, calibracion, desarrollo y piloto_maestros.
- Inventario completo de licencias y atribución (autores, URLs de origen).
- Informe de cobertura, diversidad y procedencia por categoría.
- Estadísticas de descartes.
- Certificado verificable de ausencia de solapes (por ImageID, por instancia física/objeto,
  por SHA-256, ausencia estricta de contaminación entre piloto_maestros y calibracion/desarrollo,
  y cero fugas hacia conjuntos sellados).
"""
from __future__ import annotations

import json
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path

CARPETA = Path(__file__).resolve().parent
RAIZ = CARPETA.parents[2]
sys.path.insert(0, str(RAIZ / "fabrica" / "comun"))
sys.path.insert(0, str(RAIZ / "fabrica" / "evaluacion"))
import axiom3  # noqa: E402
import sellado  # noqa: E402

PARTICIONES_VALIDAS = ("entrenamiento", "calibracion", "desarrollo", "piloto_maestros")
LICENCIAS_PERMITIDAS = frozenset({"CC-BY-2.0", "CC-BY-4.0", "CC0-1.0"})


def _escribir_atomico(ruta: Path, texto: str) -> str:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_suffix(ruta.suffix + ".part")
    tmp.write_text(texto, encoding="utf-8")
    os.replace(tmp, ruta)
    return axiom3.sha256_archivo(ruta)


def verificar_ausencia_solapes(filas: list[dict]) -> dict:
    """Comprueba estrictamente que no existan fugas ni solapes entre particiones o sellados.

    Garantías comprobadas:
    1. Partición válida en (entrenamiento, calibracion, desarrollo, piloto_maestros).
    2. Cero solapes de (conjunto, id) entre particiones distintas.
    3. Cero solapes de SHA-256 original entre particiones distintas.
    4. Cero solapes de instancia física (conjunto, objeto) entre particiones distintas.
    5. Cero contaminación de piloto_maestros en calibracion o desarrollo.
    6. Cero fugas frente a conjuntos sellados (sellado.fugas).
    """
    por_particion_ids: dict[str, set[tuple[str, str]]] = defaultdict(set)
    por_particion_shas: dict[str, set[str]] = defaultdict(set)
    por_particion_instancias: dict[str, set[tuple[str, str]]] = defaultdict(set)

    for fila in filas:
        part = fila.get("particion")
        if part not in PARTICIONES_VALIDAS:
            raise ValueError(f"Partición no válida en fila {fila.get('id')!r}: {part!r}")
        conj = fila.get("conjunto", "")
        ident = fila.get("id", "")
        if not conj or not ident:
            raise ValueError(f"Fila sin conjunto o id: {fila}")
        por_particion_ids[part].add((conj, ident))

        sha = fila.get("sha256_original") or fila.get("sha256")
        if sha:
            por_particion_shas[part].add(sha)

        inst = fila.get("objeto") or fila.get("instancia_fisica")
        if inst is not None and str(inst).strip():
            por_particion_instancias[part].add((conj, str(inst).strip()))

    solapes_id = []
    solapes_sha = []
    solapes_inst = []
    partes = sorted(por_particion_ids)
    for i in range(len(partes)):
        for j in range(i + 1, len(partes)):
            p1, p2 = partes[i], partes[j]
            c_id = sorted(por_particion_ids[p1] & por_particion_ids[p2])
            if c_id:
                solapes_id.append({"par": [p1, p2], "total": len(c_id), "muestra": c_id[:5]})
            c_sha = sorted(por_particion_shas[p1] & por_particion_shas[p2])
            if c_sha:
                solapes_sha.append({"par": [p1, p2], "total": len(c_sha), "muestra": c_sha[:5]})
            c_inst = sorted(por_particion_instancias[p1] & por_particion_instancias[p2])
            if c_inst:
                solapes_inst.append({"par": [p1, p2], "total": len(c_inst), "muestra": c_inst[:5]})

    piloto_ids = por_particion_ids.get("piloto_maestros", set())
    cal_dev_ids = por_particion_ids.get("calibracion", set()) | por_particion_ids.get("desarrollo", set())
    contam_piloto = sorted(piloto_ids & cal_dev_ids)

    fugas = sellado.fugas(filas)

    ok = (
        not solapes_id
        and not solapes_sha
        and not solapes_inst
        and not contam_piloto
        and not fugas
    )
    return {
        "ok": ok,
        "solapes_image_id": solapes_id,
        "solapes_sha256": solapes_sha,
        "solapes_instancia_fisica": solapes_inst,
        "contaminacion_piloto_en_cal_o_dev": len(contam_piloto),
        "fugas_sellados": len(fugas),
        "muestra_fugas_sellados": fugas[:5],
        "conteo_ids_por_particion": {p: len(por_particion_ids[p]) for p in partes},
    }


def generar_conjuntos_y_informes(
    filas: list[dict],
    salida_dir: Path,
    *,
    descartes: dict | None = None,
    privacidad_resumen: dict | None = None,
    umbrales_minimos: dict[str, int] | None = None,
) -> dict:
    """Valida separación estricta y escribe manifiestos por partición + inventarios e informes B4."""
    evidencia_solapes = verificar_ausencia_solapes(filas)
    if not evidencia_solapes["ok"]:
        raise ValueError(f"Violación de aislamiento/no-solape al construir conjuntos: {evidencia_solapes}")

    umbrales = umbrales_minimos or {
        "entrenamiento": 200,
        "calibracion": 50,
        "desarrollo": 30,
        "piloto_maestros": 100,
    }

    por_particion: dict[str, list[dict]] = {p: [] for p in PARTICIONES_VALIDAS}
    conteo_licencias: Counter = Counter()
    licencias_no_permitidas: Counter = Counter()
    autores_por_conjunto: dict[str, set[str]] = defaultdict(set)
    cobertura_por_part_clase: dict[str, Counter] = defaultdict(Counter)
    recortes_por_part_clase: dict[str, Counter] = defaultdict(Counter)
    procedencia_conjuntos: Counter = Counter()

    for fila in sorted(filas, key=lambda r: (r["particion"], r["conjunto"], r["id"])):
        part = fila["particion"]
        lic = (fila.get("licencia") or "").strip()
        if lic not in LICENCIAS_PERMITIDAS:
            licencias_no_permitidas[lic or "<vacia>"] += 1
        conteo_licencias[lic or "<vacia>"] += 1
        if fila.get("autor"):
            autores_por_conjunto[fila["conjunto"]].add(str(fila["autor"]))
        procedencia_conjuntos[fila["conjunto"]] += 1

        por_particion[part].append(fila)
        clases_en_fila = set()
        if "recortes" in fila and isinstance(fila["recortes"], list):
            for rec in fila["recortes"]:
                cl = rec.get("clase")
                if cl:
                    clases_en_fila.add(cl)
                    recortes_por_part_clase[part][cl] += 1
        elif fila.get("clase"):
            clases_en_fila.add(fila["clase"])
            recortes_por_part_clase[part][fila["clase"]] += 1
        for cl in clases_en_fila:
            cobertura_por_part_clase[part][cl] += 1

    if licencias_no_permitidas:
        raise PermissionError(
            f"Licencias no permitidas detectadas al construir conjuntos: {dict(licencias_no_permitidas)}"
        )

    manifiestos_info: dict[str, dict] = {}
    for part in PARTICIONES_VALIDAS:
        nombre = f"manifiesto-{part.replace('_', '-')}.jsonl"
        texto = "".join(json.dumps(f, ensure_ascii=False) + "\n" for f in por_particion[part])
        sha = _escribir_atomico(salida_dir / nombre, texto)
        manifiestos_info[part] = {
            "archivo": nombre,
            "filas": len(por_particion[part]),
            "sha256": sha,
        }

    inventario_licencias = {
        "licencias_permitidas": sorted(LICENCIAS_PERMITIDAS),
        "conteo_por_licencia": dict(sorted(conteo_licencias.items())),
        "procedencia_por_conjunto": dict(sorted(procedencia_conjuntos.items())),
        "autores_unicos_por_conjunto": {k: len(v) for k, v in sorted(autores_por_conjunto.items())},
        "todas_permitidas": True,
    }

    cobertura_resumen = {}
    for part in PARTICIONES_VALIDAS:
        min_req = umbrales.get(part, 1)
        clases_part = dict(sorted(cobertura_por_part_clase[part].items()))
        bajo_umbral = sorted(cl for cl, n in clases_part.items() if n < min_req)
        cobertura_resumen[part] = {
            "umbral_minimo_por_clase": min_req,
            "clases_totales": len(clases_part),
            "clases_sobre_umbral": sum(1 for n in clases_part.values() if n >= min_req),
            "clases_bajo_umbral": bajo_umbral,
            "imagenes_por_clase": clases_part,
            "recortes_por_clase": dict(sorted(recortes_por_part_clase[part].items())),
        }

    informe_descartes = {
        "descartes": descartes or {},
        "privacidad": privacidad_resumen or {},
    }

    sha_lic = _escribir_atomico(
        salida_dir / "inventario-licencias.json",
        json.dumps(inventario_licencias, ensure_ascii=False, indent=2) + "\n",
    )
    sha_cob = _escribir_atomico(
        salida_dir / "informe-cobertura-diversidad.json",
        json.dumps(cobertura_resumen, ensure_ascii=False, indent=2) + "\n",
    )
    sha_desc = _escribir_atomico(
        salida_dir / "estadisticas-descartes.json",
        json.dumps(informe_descartes, ensure_ascii=False, indent=2) + "\n",
    )
    sha_sol = _escribir_atomico(
        salida_dir / "evidencia-no-solapes.json",
        json.dumps(evidencia_solapes, ensure_ascii=False, indent=2) + "\n",
    )

    resumen = {
        "total_filas": len(filas),
        "manifiestos": manifiestos_info,
        "artefactos": {
            "inventario_licencias": {"archivo": "inventario-licencias.json", "sha256": sha_lic},
            "informe_cobertura_diversidad": {"archivo": "informe-cobertura-diversidad.json", "sha256": sha_cob},
            "estadisticas_descartes": {"archivo": "estadisticas-descartes.json", "sha256": sha_desc},
            "evidencia_no_solapes": {"archivo": "evidencia-no-solapes.json", "sha256": sha_sol},
        },
        "no_solapes_verificado": evidencia_solapes["ok"],
    }
    _escribir_atomico(
        salida_dir / "resumen-conjuntos.json",
        json.dumps(resumen, ensure_ascii=False, indent=2) + "\n",
    )
    return resumen
