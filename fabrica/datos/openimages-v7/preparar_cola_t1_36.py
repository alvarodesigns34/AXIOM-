"""Prepara la cola determinista v2.0 para el paquete T1 de 36 clases + desconocidos (calibracion y desarrollo).

Usa exactamente:
- `fabrica/comun/particiones_f1.py` (reglas v2.0, `autores_s2.json`).
- Las 36 clases aprobadas por el propietario en `claude-20261204-decisiones-propietario-f1-antigravity.md`.
- La misma regla de clases desconocidas hoja que `fabrica/evaluacion/s2_openimages.py` (hojas de la jerarquía
  fuera de las 97 clases mapeadas y fuera de los subárboles vetados de `s2/openimages-taxonomia.json`),
  con tope <= 8 por `clase_origen` y rol y <= 1 por autor y rol (con reserva para descartes de EfficientDet-Lite0).
- Incluye `OriginalTitle` para cumplir D-2 (`fabrica/comun/fila_f1.atribucion`).
"""
from __future__ import annotations

import csv
import json
import math
import os
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

CARPETA = Path(__file__).resolve().parent
RAIZ = CARPETA.parents[2]
sys.path.insert(0, str(CARPETA))
sys.path.insert(0, str(RAIZ / "fabrica" / "comun"))
sys.path.insert(0, str(RAIZ / "fabrica" / "datos"))
sys.path.insert(0, str(RAIZ / "fabrica" / "evaluacion"))
import descargar as oi  # noqa: E402
import particiones_f1 as part  # noqa: E402
import privacidad  # noqa: E402
import sellado  # noqa: E402

CLASES_36 = frozenset({
    "banco", "boligrafo", "botella", "caja", "cama", "cojin", "copa", "cuenco", "estanteria",
    "fregadero", "gafas", "guitarra", "jarron", "lampara", "lata", "libro", "mesa", "monitor",
    "movil", "pan", "paraguas", "pastel", "pelota", "peluche", "planta", "plato", "portatil",
    "reloj", "silla", "sofa", "taza", "teclado", "televisor", "vela", "ventilador", "zapato",
})
ROLES_T1 = ("entrenamiento", "calibracion", "desarrollo")
FACTOR_RESERVA_CONOCIDAS = 2.80
MAX_POR_DESCONOCIDA = 8


def _hojas_jerarquia(jerarquia: dict) -> set[str]:
    out: set[str] = set()
    def visitar(nodo: dict) -> None:
        hijos = nodo.get("Subcategory") or []
        if not hijos:
            mid = nodo.get("LabelName")
            if mid:
                out.add(mid)
        for h in hijos:
            visitar(h)
    visitar(jerarquia)
    return out


def preparar_cola_t1(dir_meta: Path, salida_cola: Path) -> dict:
    t0 = time.monotonic()
    mapeo = json.loads((CARPETA / "taxonomia.json").read_text(encoding="utf-8"))
    mapeo_s2 = json.loads((RAIZ / "fabrica" / "evaluacion" / "s2" / "openimages-taxonomia.json").read_text(encoding="utf-8"))
    jerarquia = json.loads((dir_meta / "bbox_labels_600_hierarchy.json").read_text(encoding="utf-8"))

    # Mapeo MID -> clase (todas las 97 mapeadas para excluirlas de desconocidos)
    mid_a_clase_todas: dict[str, str] = {}
    for clase_tax, lista in mapeo["clases_detalle"].items():
        for elem in lista:
            mid_a_clase_todas[elem["mid"]] = clase_tax

    nombre_a_mid: dict[str, str] = {}
    mid_a_nombre: dict[str, str] = {}
    with (dir_meta / "oidv7-class-descriptions-boxable.csv").open("r", encoding="utf-8", newline="") as f:
        for row in csv.reader(f):
            if len(row) >= 2:
                mid_a_nombre[row[0].strip()] = row[1].strip()
                nombre_a_mid[row[1].strip()] = row[0].strip()

    mids_sens_map = mapeo["sensibles"]["mids"]
    mids_sensibles = oi.expandir_subarbol(jerarquia, set(mids_sens_map.values()))
    mids_rostro = oi.expandir_subarbol(jerarquia, {mids_sens_map["Human face"]})
    mids_cabeza = oi.expandir_subarbol(jerarquia, {mids_sens_map["Human head"]})
    mids_matricula = oi.expandir_subarbol(jerarquia, {mids_sens_map["Vehicle registration plate"]})

    # Regla exacta de desconocidas hoja de s2_openimages.py
    raices_vetadas = {nombre_a_mid[n] for n in mapeo_s2["fuera_de_desconocidos"]["subarboles"] if n in nombre_a_mid}
    raices_sens_s2 = {nombre_a_mid[n] for n in mapeo_s2["sensibles"]["subarboles"] if n in nombre_a_mid}
    vetadas_desc = oi.expandir_subarbol(jerarquia, raices_vetadas | raices_sens_s2) | mids_sensibles
    mids_hojas_desc = (_hojas_jerarquia(jerarquia) & set(mid_a_nombre)) - set(mid_a_clase_todas) - vetadas_desc

    excl_s2 = part.autores_s2()
    ids_sel = {e["id"] for e in sellado.entradas() if e.get("conjunto") == oi.CONJUNTO and "id" in e}

    # Cargar metadatos de imágenes de train y validation con OriginalTitle
    validas: dict[str, tuple] = {}
    for subset, csv_p in (
        ("validation", dir_meta / "validation-images-with-rotation.csv"),
        ("train", dir_meta / "train-images-with-rotation.csv"),
    ):
        with csv_p.open("r", encoding="utf-8", newline="") as f:
            r = csv.reader(f)
            cab = next(r)
            idx = {k: i for i, k in enumerate(cab)}
            i_id, i_ap, i_aut, i_lic, i_rot = idx["ImageID"], idx["AuthorProfileURL"], idx["Author"], idx["License"], idx["Rotation"]
            i_md5, i_sz, i_url, i_land, i_tit = idx["OriginalMD5"], idx["OriginalSize"], idx["OriginalURL"], idx["OriginalLandingURL"], idx["Title"]
            for row in r:
                img_id = row[i_id].strip()
                if not img_id or img_id in ids_sel:
                    continue
                if row[i_lic].strip() != oi.LICENCIA_CC_BY_2 or not row[i_aut].strip():
                    continue
                rot_raw = row[i_rot].strip()
                if rot_raw not in ("0", "0.0"):
                    try:
                        if rot_raw == "" or float(rot_raw) != 0.0:
                            continue
                    except ValueError:
                        continue
                ap = row[i_ap].strip()
                clave = part.clave_autor(img_id, ap)
                rol_img = part.rol(clave, subset, excluidos=excl_s2)
                if rol_img not in ROLES_T1:
                    continue
                res_a = part.resumen(clave)
                sz_raw = row[i_sz].strip()
                validas[img_id] = (
                    subset, rol_img, clave, res_a, part.cubeta_de_resumen(res_a),
                    row[i_aut].strip(), ap, row[i_md5].strip(),
                    int(sz_raw) if sz_raw.isdigit() else None,
                    row[i_url].strip(), row[i_land].strip(), row[i_tit].strip(),
                )

    c_act = privacidad._clases_activas_ids()
    c_exc = privacidad._clases_excluidas_ids()
    mids_interes = set(mid_a_clase_todas) | mids_sensibles | mids_hojas_desc

    cand_conocidas: dict[tuple[str, str], list[dict]] = defaultdict(list)
    cand_desconocidas: dict[str, list[dict]] = defaultdict(list)

    for csv_p in (dir_meta / "validation-annotations-bbox.csv", dir_meta / "oidv6-train-annotations-bbox.csv"):
        img_act = None
        cajas_36: list[tuple] = []
        tiene_otra_conocida = False
        cajas_desc: list[tuple] = []
        cajas_sens: list[privacidad.CajaSensible] = []
        sens_bad = False

        def cerrar(iid: str) -> None:
            if (not cajas_36 and not cajas_desc) or sens_bad:
                return
            meta = validas[iid]
            subset, rol_img, clave, res_a, cub = meta[0], meta[1], meta[2], meta[3], meta[4]

            mejor_por_c: dict[str, tuple[float, dict]] = {}
            for cl, mid, src, xywh, xyxy in cajas_36:
                ev = privacidad.evaluar_recorte(xywh, cajas_sens, clase=cl, clases_activas=c_act, clases_excluidas=c_exc)
                if ev["descartada"]:
                    continue
                area = xywh[2] * xywh[3]
                prev = mejor_por_c.get(cl)
                if prev is None or area > prev[0]:
                    mejor_por_c[cl] = (
                        area,
                        {
                            "imagen": iid, "clave_autor": clave, "resumen_autor": res_a,
                            "clase": cl, "clase_origen": mid, "origen_etiqueta": f"humana-{src}",
                            "caja": [round(v, 6) for v in xyxy], "caja_xywh": [round(v, 6) for v in xywh],
                            "solape_persona": float(ev["solape_persona"]),
                            "caja_id": f"{-area:012.6f}:{mid}:{xyxy[0]:.4f}:{xyxy[2]:.4f}",
                        },
                    )
            for cl, (_, c_obj) in mejor_por_c.items():
                cand_conocidas[(rol_img, cl)].append(c_obj)

            # Desconocido solo en calibracion y desarrollo, si la imagen no tiene ninguna clase conocida de las 97
            if not cajas_36 and not tiene_otra_conocida and rol_img in ("calibracion", "desarrollo") and cajas_desc:
                mejor_d = None
                for mid, src, xywh, xyxy in cajas_desc:
                    ev = privacidad.evaluar_recorte(xywh, cajas_sens, clase=None)
                    if ev["descartada"]:
                        continue
                    area = xywh[2] * xywh[3]
                    if mejor_d is None or area > mejor_d[0]:
                        mejor_d = (
                            area,
                            {
                                "imagen": iid, "clave_autor": clave, "resumen_autor": res_a,
                                "clase": "desconocido", "clase_origen": mid, "origen_etiqueta": f"humana-{src}",
                                "caja": [round(v, 6) for v in xyxy], "caja_xywh": [round(v, 6) for v in xywh],
                                "solape_persona": float(ev["solape_persona"]),
                                "caja_id": f"{-area:012.6f}:{mid}:{xyxy[0]:.4f}:{xyxy[2]:.4f}",
                            },
                        )
                if mejor_d is not None:
                    cand_desconocidas[rol_img].append(mejor_d[1])

        with csv_p.open("r", encoding="utf-8", newline="") as f:
            r = csv.reader(f)
            cab = next(r)
            idx = {k: i for i, k in enumerate(cab)}
            i_id, i_src, i_lbl, i_conf = idx["ImageID"], idx["Source"], idx["LabelName"], idx["Confidence"]
            i_x0, i_x1, i_y0, i_y1 = idx["XMin"], idx["XMax"], idx["YMin"], idx["YMax"]
            i_grp, i_dep = idx["IsGroupOf"], idx["IsDepiction"]

            for row in r:
                mid = row[i_lbl]
                if mid not in mids_interes:
                    continue
                iid = row[i_id]
                meta = validas.get(iid)
                if meta is None:
                    continue
                if iid != img_act:
                    if img_act is not None:
                        cerrar(img_act)
                    img_act = iid
                    cajas_36 = []
                    tiene_otra_conocida = False
                    cajas_desc = []
                    cajas_sens = []
                    sens_bad = False

                if mid in mids_sensibles:
                    try:
                        x0, x1, y0, y1 = float(row[i_x0]), float(row[i_x1]), float(row[i_y0]), float(row[i_y1])
                        if not (0.0 <= x0 < x1 <= 1.0 and 0.0 <= y0 < y1 <= 1.0):
                            raise ValueError
                        t = "matricula" if mid in mids_matricula else "rostro" if mid in mids_rostro else "cabeza" if mid in mids_cabeza else "persona"
                        cajas_sens.append(privacidad.CajaSensible((x0, y0, x1 - x0, y1 - y0), tipo=t))
                    except ValueError:
                        sens_bad = True
                    continue

                if mid in mid_a_clase_todas and mid_a_clase_todas[mid] not in CLASES_36:
                    tiene_otra_conocida = True
                    continue

                rol_img = meta[1]
                src = row[i_src]
                if row[i_conf] != "1" or row[i_grp] != "0" or row[i_dep] != "0":
                    continue
                if rol_img in part.ROLES_EVALUACION and src != "xclick":
                    continue
                if rol_img == "entrenamiento" and src not in ("xclick", "activemil"):
                    continue
                try:
                    x0, x1, y0, y1 = float(row[i_x0]), float(row[i_x1]), float(row[i_y0]), float(row[i_y1])
                    if not (0.0 <= x0 < x1 <= 1.0 and 0.0 <= y0 < y1 <= 1.0):
                        continue
                    w, h = x1 - x0, y1 - y0
                except ValueError:
                    continue
                if min(w, h) < oi.LADO_MIN or (w * h) < oi.AREA_MIN:
                    continue
                if mid in mid_a_clase_todas:
                    cajas_36.append((mid_a_clase_todas[mid], mid, src, (x0, y0, w, h), [x0, x1, y0, y1]))
                elif mid in mids_hojas_desc and rol_img in ("calibracion", "desarrollo"):
                    cajas_desc.append((mid, src, (x0, y0, w, h), [x0, x1, y0, y1]))
            if img_act is not None:
                cerrar(img_act)

    # Construir cola determinista con reserva (conocidas 36 clases + desconocidos cal/dev)
    cola_por_img: dict[str, dict] = {}
    resumen_sel = Counter()

    def _agregar(iid: str, rec: dict, primaria: bool, pos: int) -> None:
        meta = validas[iid]
        reg = cola_por_img.get(iid)
        if reg is None:
            reg = {
                "imagen": iid, "subset": meta[0], "fuente": f"openimages-v7-{meta[0]}",
                "particion": meta[1], "grupo": f"autor:{meta[3]}", "cubeta": meta[4],
                "instancia_fisica": f"oi:{iid.lower()}",
                "autor": meta[5], "autor_url": meta[6], "original_md5": meta[7],
                "original_size": meta[8], "original_url": meta[9], "landing_url": meta[10],
                "titulo": meta[11], "orden_v2": part.orden(iid), "recortes": [],
            }
            cola_por_img[iid] = reg
        reg["recortes"].append({
            "clase": rec["clase"], "clase_origen": rec["clase_origen"],
            "origen_etiqueta": rec["origen_etiqueta"], "caja": rec["caja"],
            "caja_xywh": rec["caja_xywh"], "solape_persona": rec["solape_persona"],
            "en_seleccion_primaria": primaria, "posicion_clase_rol": pos,
        })

    for cl in sorted(CLASES_36):
        for rol_ in ROLES_T1:
            lim = part.LIMITES[rol_]
            tope_buf = int(math.ceil(lim["por_clase"] * FACTOR_RESERVA_CONOCIDAS))
            cands = cand_conocidas.get((rol_, cl), [])
            por_aut: Counter[str] = Counter()
            vistas: set[str] = set()
            n_sel = 0
            for c in sorted(cands, key=lambda x: (part.orden(x["imagen"]), x["caja_id"])):
                if n_sel >= tope_buf:
                    break
                if c["imagen"] in vistas or por_aut[c["clave_autor"]] >= lim["por_autor_y_clase"]:
                    continue
                vistas.add(c["imagen"])
                por_aut[c["clave_autor"]] += 1
                _agregar(c["imagen"], c, n_sel < lim["por_clase"], n_sel)
                if n_sel < lim["por_clase"]:
                    resumen_sel[f"{rol_}_conocidas"] += 1
                n_sel += 1

    # Desconocidos en calibracion (tope 150, <=8 por clase_origen, <=1 por autor) y desarrollo (tope 60)
    for rol_ in ("calibracion", "desarrollo"):
        lim = part.LIMITES[rol_]
        tope_buf = int(math.ceil(lim["por_clase"] * 1.5))
        cands = cand_desconocidas.get(rol_, [])
        por_aut: Counter[str] = Counter()
        por_orig: Counter[str] = Counter()
        vistas: set[str] = set()
        n_sel = 0
        for c in sorted(cands, key=lambda x: (part.orden(x["imagen"]), x["caja_id"])):
            if n_sel >= tope_buf:
                break
            if c["imagen"] in vistas or por_aut[c["clave_autor"]] >= 1:
                continue
            # Permitir hasta MAX_POR_DESCONOCIDA + 3 en reserva por clase_origen (el ensamblador final impone <= 8 exacto!)
            if por_orig[c["clase_origen"]] >= MAX_POR_DESCONOCIDA + 3:
                continue
            vistas.add(c["imagen"])
            por_aut[c["clave_autor"]] += 1
            por_orig[c["clase_origen"]] += 1
            _agregar(c["imagen"], c, n_sel < lim["por_clase"], n_sel)
            if n_sel < lim["por_clase"]:
                resumen_sel[f"{rol_}_desconocidos"] += 1
            n_sel += 1

    prio = {"desarrollo": 0, "calibracion": 1, "entrenamiento": 2}
    ordenadas = sorted(
        cola_por_img.values(),
        key=lambda x: (0 if any(r["en_seleccion_primaria"] for r in x["recortes"]) else 1, prio[x["particion"]], x["orden_v2"]),
    )
    salida_cola.parent.mkdir(parents=True, exist_ok=True)
    tmp = salida_cola.with_suffix(".jsonl.part")
    with tmp.open("w", encoding="utf-8") as f:
        for it in ordenadas:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")
    os.replace(tmp, salida_cola)

    return {
        "segundos_reloj": round(time.monotonic() - t0, 2),
        "clases_t1": len(CLASES_36),
        "recortes_primarios_objetivo": dict(sorted(resumen_sel.items())),
        "imagenes_totales_con_reserva": len(ordenadas),
        "imagenes_primarias": sum(1 for x in ordenadas if any(r["en_seleccion_primaria"] for r in x["recortes"])),
    }


if __name__ == "__main__":
    res = preparar_cola_t1(
        RAIZ / "fabrica" / "datos" / "local" / "openimages-v7" / "meta",
        RAIZ / "fabrica" / "datos" / "local" / "openimages-v7" / "meta" / "seleccion-t1-36clases-v2.jsonl",
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
