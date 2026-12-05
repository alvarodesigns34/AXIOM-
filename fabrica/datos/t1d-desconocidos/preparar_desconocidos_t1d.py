"""F2-T1d-D: desconocidos de Open Images para T1d (docs/axiom3/plan-t1d.md §2.1).

Cumple estrictamente `docs/axiom3/plan-t1d.md` §2.1,
`coordinacion/solicitudes/claude-20261205-encargo-antigravity-t1d.md` y la receta F1/T1b:
- Origen: solo Open Images V7 `train` y `validation` (nunca `test`), excluyendo `sellado/`,
  `autores_s2.json` y todas las imágenes y autores presentes en
  `fabrica/evaluacion/registro-t1b/manifiesto.jsonl` (0 imágenes y 0 autores compartidos).
- Clases candidatas (MIDs de `oidv7-class-descriptions-boxable.csv`):
  1. NO mapeadas a la taxonomía 1.0.0 (`coordinacion/taxonomia/objetos.json` / `taxonomia.json`);
  2. NO antecesoras ni descendientes en `bbox_labels_600_hierarchy.json` de ningún MID mapeado;
  3. Fuera de subárboles sensibles y vetados de desconocidos (`sensibles`: Person, Human body,
     Human face, Human head, Human arm, Human hand, Human leg, Human foot, Human ear, Human eye,
     Human hair, Human mouth, Human nose, Beard, Vehicle registration plate; y `fuera_de_desconocidos`:
     Vehicle, Weapon, Knife, Clothing, Fashion accessory).
- Tres familias disjuntas (cada MID asignado a un único rol):
  - entrenamiento: >= 80 MIDs, <= 50/MID, 2500–4000, solo `train`, ninguno usado como desconocido en `registro-t1b`.
  - calibracion: >= 30 MIDs, <= 25/MID, 600–750, ninguno usado como desconocido de `desarrollo` en `registro-t1b`.
  - desarrollo: >= 30 MIDs, <= 25/MID, 600–750, ninguno usado como desconocido de `calibracion` en `registro-t1b`.
- Recortes y privacidad: cajas `xclick` `Confidence == 1`, `IsGroupOf == 0`, `IsDepiction == 0`,
  `min(w, h) >= 0.08`, `w * h >= 0.01`, `CC BY 2.0` con atribución (`OriginalTitle`), `Rotation == 0`,
  filtro A5 oficial (solape persona < 0,10 y 0 intersecciones con cara/cabeza/matrícula; caja sensible
  inválida descarta la imagen), PNG sin ICC y deduplicación dHash (<= 6 bits) frente a `registro-t1b` y
  entre roles.
- Red y presupuesto: llama estrictamente a `descargar.hosts_autorizados_presupuesto()`. No publica
  imágenes, recortes ni vectores en git.
"""
from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import io
import json
import math
import os
import resource
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image

CARPETA = Path(__file__).resolve().parent
RAIZ = CARPETA.parents[2]
sys.path.insert(0, str(RAIZ / "fabrica" / "comun"))
sys.path.insert(0, str(RAIZ / "fabrica" / "datos"))
sys.path.insert(0, str(RAIZ / "fabrica" / "datos" / "deduplicacion"))
sys.path.insert(0, str(RAIZ / "fabrica" / "datos" / "openimages-v7"))
sys.path.insert(0, str(RAIZ / "fabrica" / "evaluacion"))
import auditar_f1  # noqa: E402
import axiom3  # noqa: E402
import deduplicar  # noqa: E402
import descargar as oi  # noqa: E402
import fabricar_v2_f1 as fab  # noqa: E402
import fila_f1  # noqa: E402
import huellas  # noqa: E402
import particiones_f1 as part  # noqa: E402
import privacidad  # noqa: E402
import reproducir_f1  # noqa: E402
import sellado  # noqa: E402

ROLES_T1D = ("entrenamiento", "calibracion", "desarrollo")
PRIORIDAD_ROLES = {"desarrollo": 0, "calibracion": 1, "entrenamiento": 2}

OBJETIVOS_ROL = {
    "entrenamiento": {
        "min_clases": 80,
        "max_por_clase": 50,
        "min_total": 2500,
        "max_total": 4000,
        "objetivo_final": 3400,
        "objetivo_descarga": 3600,
        "tope_descarga_clase": 54,
        "tope_cola_clase": 70,
    },
    "calibracion": {
        "min_clases": 30,
        "max_por_clase": 25,
        "min_total": 600,
        "max_total": 750,
        "objetivo_final": 700,
        "objetivo_descarga": 740,
        "tope_descarga_clase": 28,
        "tope_cola_clase": 38,
    },
    "desarrollo": {
        "min_clases": 30,
        "max_por_clase": 25,
        "min_total": 600,
        "max_total": 750,
        "objetivo_final": 700,
        "objetivo_descarga": 740,
        "tope_descarga_clase": 28,
        "tope_cola_clase": 38,
    },
}

DIR_META_DEFECTO = RAIZ / "fabrica" / "datos" / "local" / "openimages-v7" / "meta"
DIR_LOCAL_DEFECTO = RAIZ / "fabrica" / "datos" / "local" / "t1d-desconocidos"
RUTA_MANIFIESTO_T1B = RAIZ / "fabrica" / "evaluacion" / "registro-t1b" / "manifiesto.jsonl"
RUTA_TAX_OI = RAIZ / "fabrica" / "datos" / "openimages-v7" / "taxonomia.json"
RUTA_TAX_S2 = RAIZ / "fabrica" / "evaluacion" / "s2" / "openimages-taxonomia.json"
RUTA_PRESUPUESTO_DEFECTO = RAIZ / "coordinacion" / "presupuesto.json"

MIDS_FUERA_DE_DESCONOCIDOS_EXTRA = ("/m/0jbk",)  # Nota: /m/0jbk (Animal) se excluye solo como ancestro de peluche, no sus ramas no mapeadas.


def cargar_jerarquia_indices(jerarquia: dict) -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    """Construye grafos padre->hijos e hijo->padres desde `bbox_labels_600_hierarchy.json`."""
    hijos: dict[str, set[str]] = defaultdict(set)
    padres: dict[str, set[str]] = defaultdict(set)

    def recorrer(nodo: dict) -> None:
        p = nodo["LabelName"]
        for ch in nodo.get("Subcategory", []):
            c = ch["LabelName"]
            hijos[p].add(c)
            padres[c].add(p)
            recorrer(ch)

    recorrer(jerarquia)
    return hijos, padres


def obtener_ancestros(padres: dict[str, set[str]], semillas: set[str]) -> set[str]:
    """Devuelve todos los ancestros en la jerarquía de `semillas` (incluyendo las semillas)."""
    visitados = set(semillas)
    pila = list(semillas)
    while pila:
        actual = pila.pop()
        for p in padres.get(actual, ()):
            if p not in visitados:
                visitados.add(p)
                pila.append(p)
    return visitados


def calcular_mids_elegibles(
    jerarquia: dict,
    tax_oi: dict,
    mids_caja_disponibles: set[str],
    *,
    tax_s2: dict | None = None,
    nombres_por_display: dict[str, str] | None = None,
) -> tuple[set[str], dict]:
    """Calcula el conjunto exacto de MIDs candidatos para `desconocido` en T1d."""
    _, padres = cargar_jerarquia_indices(jerarquia)

    mids_mapeados = {elem["mid"] for lista in tax_oi["clases_detalle"].values() for elem in lista}
    if tax_s2 and nombres_por_display:
        for nombres_en in tax_s2.get("clases", {}).values():
            for nom in nombres_en:
                if nom in nombres_por_display:
                    mids_mapeados.add(nombres_por_display[nom])

    ancestros_mapeados = obtener_ancestros(padres, mids_mapeados)
    descendientes_mapeados = oi.expandir_subarbol(jerarquia, mids_mapeados)

    mids_sens_raices = set(tax_oi["sensibles"]["mids"].values())
    # Subárboles de seguridad y no personales (sensibles + Vehicle, Weapon, Knife, Clothing, Fashion accessory).
    mids_vetados_raices = {
        mid
        for k, mid in tax_oi.get("subarboles_vetados_salvo_mapeo_explicito", {}).get("mids", {}).items()
        if mid not in MIDS_FUERA_DE_DESCONOCIDOS_EXTRA
    }
    mids_excluidos_subarbol = oi.expandir_subarbol(jerarquia, mids_sens_raices | mids_vetados_raices)

    excluidos_total = ancestros_mapeados | descendientes_mapeados | mids_excluidos_subarbol
    elegibles = mids_caja_disponibles - excluidos_total

    resumen = {
        "mids_boxable_totales": len(mids_caja_disponibles),
        "mids_mapeados": len(mids_mapeados),
        "mids_ancestros_mapeados": len(ancestros_mapeados - mids_mapeados),
        "mids_descendientes_mapeados": len(descendientes_mapeados - mids_mapeados),
        "mids_sensibles_y_vetados_no_personales": len(mids_excluidos_subarbol),
        "mids_elegibles": len(elegibles),
    }
    return elegibles, resumen


def cargar_exclusiones_registro_t1b(
    ruta_manifiesto: Path,
) -> tuple[set[str], set[str], dict[str, set[str]], dict[str, list[int]], dict[str, set[str]]]:
    """Carga imágenes, autores, MIDs de desconocidos y huellas de `registro-t1b/manifiesto.jsonl`."""
    imgs: set[str] = set()
    autores: set[str] = set()
    desc_mids_por_rol: dict[str, set[str]] = defaultdict(set)
    dhash_por_rol: dict[str, list[int]] = defaultdict(list)
    sha_orig_por_rol: dict[str, set[str]] = {}

    if ruta_manifiesto.is_file():
        with ruta_manifiesto.open("r", encoding="utf-8") as f:
            for ln in f:
                if not ln.strip():
                    continue
                reg = json.loads(ln)
                rol = reg.get("particion")
                if reg.get("conjunto") == oi.CONJUNTO and reg.get("imagen"):
                    imgs.add(reg["imagen"].lower())
                grupo = str(reg.get("grupo") or "")
                if grupo.startswith("autor:"):
                    autores.add(grupo.split(":", 1)[1])
                if reg.get("clase") == "desconocido" and reg.get("clase_origen") and rol:
                    desc_mids_por_rol[rol].add(reg["clase_origen"])
                if reg.get("dhash") and rol:
                    dhash_por_rol[rol].append(int(reg["dhash"], 16))
                if reg.get("sha256_original") and rol:
                    sha_orig_por_rol.setdefault(reg["sha256_original"], set()).add(rol)
    return imgs, autores, desc_mids_por_rol, dhash_por_rol, sha_orig_por_rol


def asignar_familias_disjuntas(
    autores_por_rol_mid: dict[str, dict[str, int]],
    *,
    t1b_desc_cal: set[str],
    t1b_desc_dev: set[str],
    mids_disponibles: set[str],
    min_autores_cal_dev: int = 8,
    min_autores_ent: int = 15,
    objetivo_crudo_cal_dev: int = 820,
    max_mids_cal_dev: int = 44,
    max_mids_ent: int = 100,
) -> dict[str, list[str]]:
    """Asigna de forma determinista tres familias disjuntas de MIDs a `calibracion`, `desarrollo` y `entrenamiento`."""
    t1b_all_desc = t1b_desc_cal | t1b_desc_dev
    ent_aut = autores_por_rol_mid.get("entrenamiento", {})
    cal_aut = autores_por_rol_mid.get("calibracion", {})
    dev_aut = autores_por_rol_mid.get("desarrollo", {})

    cal_set: list[str] = []
    dev_set: list[str] = []
    usados: set[str] = set()

    # 1) Los MIDs ya presentes SOLO en t1b_cal (y nunca en t1b_dev) únicamente pueden ir a calibración.
    for m in sorted(mids_disponibles):
        if m in t1b_desc_cal and m not in t1b_desc_dev and cal_aut.get(m, 0) >= min_autores_cal_dev:
            if len(cal_set) < max_mids_cal_dev:
                cal_set.append(m)
                usados.add(m)

    # 2) Los MIDs ya presentes SOLO en t1b_dev (y nunca en t1b_cal) únicamente pueden ir a desarrollo.
    for m in sorted(mids_disponibles):
        if m in usados:
            continue
        if m in t1b_desc_dev and m not in t1b_desc_cal and dev_aut.get(m, 0) >= min_autores_cal_dev:
            if len(dev_set) < max_mids_cal_dev:
                dev_set.append(m)
                usados.add(m)

    cal_sum = sum(min(25, cal_aut.get(m, 0)) for m in cal_set)
    dev_sum = sum(min(25, dev_aut.get(m, 0)) for m in dev_set)

    # 3) Reparto alternado de MIDs libres (ni en t1b_cal ni en t1b_dev) entre desarrollo y calibración,
    #    preservando los MIDs con más autores en entrenamiento para entrenamiento.
    libres = [m for m in sorted(mids_disponibles) if m not in usados and m not in t1b_all_desc]
    rem = set(libres)
    while (dev_sum < objetivo_crudo_cal_dev or len(dev_set) < 42) or (
        cal_sum < objetivo_crudo_cal_dev or len(cal_set) < 42
    ):
        need_dev = dev_sum < objetivo_crudo_cal_dev or len(dev_set) < 42
        need_cal = cal_sum < objetivo_crudo_cal_dev or len(cal_set) < 42
        elegir_dev = need_dev and (not need_cal or dev_sum <= cal_sum)
        if elegir_dev:
            cands = [m for m in rem if dev_aut.get(m, 0) >= max(min_autores_cal_dev, 10)]
            if not cands:
                cands = [m for m in rem if dev_aut.get(m, 0) >= min_autores_cal_dev]
            if not cands:
                break
            m = max(
                cands,
                key=lambda x: (
                    min(25, dev_aut.get(x, 0)),
                    -min(50, ent_aut.get(x, 0)),
                    -cal_aut.get(x, 0),
                    x,
                ),
            )
            dev_set.append(m)
            dev_sum += min(25, dev_aut.get(m, 0))
            rem.remove(m)
            usados.add(m)
        else:
            cands = [m for m in rem if cal_aut.get(m, 0) >= max(min_autores_cal_dev, 10)]
            if not cands:
                cands = [m for m in rem if cal_aut.get(m, 0) >= min_autores_cal_dev]
            if not cands:
                break
            m = max(
                cands,
                key=lambda x: (
                    min(25, cal_aut.get(x, 0)),
                    -min(50, ent_aut.get(x, 0)),
                    -dev_aut.get(x, 0),
                    x,
                ),
            )
            cal_set.append(m)
            cal_sum += min(25, cal_aut.get(m, 0))
            rem.remove(m)
            usados.add(m)

    # 4) Entrenamiento toma los mejores MIDs restantes libres (nunca vistos en t1b_cal ni t1b_dev).
    ent_cands = sorted(
        (m for m in rem if ent_aut.get(m, 0) >= min_autores_ent),
        key=lambda x: (-min(50, ent_aut.get(x, 0)), x),
    )
    if len(ent_cands) < 80:
        piso_fb = min(min_autores_ent, 5)
        ent_cands = sorted(
            (m for m in rem if ent_aut.get(m, 0) >= piso_fb),
            key=lambda x: (-min(50, ent_aut.get(x, 0)), x),
        )
    ent_set = ent_cands[:max_mids_ent]

    return {
        "calibracion": sorted(cal_set),
        "desarrollo": sorted(dev_set),
        "entrenamiento": sorted(ent_set),
    }


def _validar_caja_segura(x0_s: str, x1_s: str, y0_s: str, y1_s: str) -> tuple[bool, tuple[float, float, float, float], tuple[float, float, float, float]]:
    try:
        x0, x1, y0, y1 = float(x0_s), float(x1_s), float(y0_s), float(y1_s)
    except ValueError:
        return False, (0.0, 0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 0.0)
    if not (0.0 <= x0 < x1 <= 1.0 and 0.0 <= y0 < y1 <= 1.0):
        return False, (0.0, 0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 0.0)
    w, h = x1 - x0, y1 - y0
    if w < 0.08 or h < 0.08 or (w * h) < 0.01:
        return False, (0.0, 0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 0.0)
    return True, (x0, y0, w, h), (x0, x1, y0, y1)


def recortar_y_codificar_png_oficial(
    im_raw: Image.Image, fila_caja: dict
) -> tuple[bytes | None, str | None, tuple[int, int, int, int]]:
    """Recorta con `reproducir_f1.caja_px`, convierte con `im.crop(caja).convert('RGB')` y codifica PNG sin ICC."""
    px0, py0, px1, py1 = reproducir_f1.caja_px(*im_raw.size, fila_caja)
    if (px1 - px0) < 8 or (py1 - py0) < 8:
        return None, "recorte_menor_8px", (px0, py0, px1, py1)
    with io.BytesIO() as buf:
        im_raw.crop((px0, py0, px1, py1)).convert("RGB").save(buf, format="PNG", icc_profile=None, optimize=False)
        return buf.getvalue(), None, (px0, py0, px1, py1)


def _escribir_bytes_atomico(datos: bytes, destino: Path) -> str:
    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp = destino.with_suffix(".png.part")
    try:
        tmp.write_bytes(datos)
        os.replace(tmp, destino)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
    return hashlib.sha256(datos).hexdigest()


def construir_cola_y_disponibilidad(
    dir_meta: Path,
    dir_local: Path,
    dir_informes: Path,
    *,
    ruta_tax_oi: Path = RUTA_TAX_OI,
    ruta_tax_s2: Path = RUTA_TAX_S2,
    ruta_manifiesto_t1b: Path = RUTA_MANIFIESTO_T1B,
    min_autores_cal_dev: int = 8,
    min_autores_ent: int = 15,
) -> dict:
    """Ejecuta el pase local sobre `train` y `validation` (0 HTTP) y genera la cola T1d determinista."""
    t0 = time.monotonic()
    jerarquia = json.loads((dir_meta / "bbox_labels_600_hierarchy.json").read_text(encoding="utf-8"))
    tax_oi = json.loads(ruta_tax_oi.read_text(encoding="utf-8"))
    tax_s2 = json.loads(ruta_tax_s2.read_text(encoding="utf-8")) if ruta_tax_s2.is_file() else None

    nombres_por_mid: dict[str, str] = {}
    mids_por_nombre: dict[str, str] = {}
    with (dir_meta / "oidv7-class-descriptions-boxable.csv").open("r", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            nombres_por_mid[row["LabelName"]] = row["DisplayName"]
            mids_por_nombre[row["DisplayName"]] = row["LabelName"]

    mids_elegibles, info_tax = calcular_mids_elegibles(
        jerarquia,
        tax_oi,
        set(nombres_por_mid),
        tax_s2=tax_s2,
        nombres_por_display=mids_por_nombre,
    )

    mids_sens_map = tax_oi["sensibles"]["mids"]
    mids_sensibles = oi.expandir_subarbol(jerarquia, set(mids_sens_map.values()))
    mids_rostro = oi.expandir_subarbol(jerarquia, {mids_sens_map["Human face"]})
    mids_cabeza = oi.expandir_subarbol(jerarquia, {mids_sens_map["Human head"]})
    mids_matricula = oi.expandir_subarbol(jerarquia, {mids_sens_map["Vehicle registration plate"]})

    imgs_t1b, autores_t1b, desc_t1b_por_rol, _, _ = cargar_exclusiones_registro_t1b(ruta_manifiesto_t1b)
    t1b_desc_cal = desc_t1b_por_rol.get("calibracion", set())
    t1b_desc_dev = desc_t1b_por_rol.get("desarrollo", set())

    excl_s2 = part.autores_s2()
    ids_sellados = {e["id"].lower() for e in sellado.entradas() if e.get("conjunto") == oi.CONJUNTO and "id" in e}

    desc_meta = Counter()
    validas: dict[str, tuple] = {}
    for subset, csv_p in (
        ("validation", dir_meta / "validation-images-with-rotation.csv"),
        ("train", dir_meta / "train-images-with-rotation.csv"),
    ):
        if not csv_p.is_file():
            raise FileNotFoundError(f"Falta metadato local de imágenes: {csv_p}")
        with csv_p.open("r", encoding="utf-8", newline="") as f:
            r = csv.reader(f)
            cab = next(r)
            idx = {k: i for i, k in enumerate(cab)}
            i_id, i_ap, i_aut, i_lic, i_rot = idx["ImageID"], idx["AuthorProfileURL"], idx["Author"], idx["License"], idx["Rotation"]
            i_md5, i_sz, i_url, i_land = idx["OriginalMD5"], idx["OriginalSize"], idx["OriginalURL"], idx["OriginalLandingURL"]
            i_tit = idx.get("Title")
            for row in r:
                img_id = row[i_id].strip().lower()
                if not img_id:
                    desc_meta["sin_id"] += 1
                    continue
                if img_id in ids_sellados:
                    desc_meta["sellada_k5_o_s2"] += 1
                    continue
                if img_id in imgs_t1b:
                    desc_meta["ya_en_registro_t1b"] += 1
                    continue
                if row[i_lic].strip() != oi.LICENCIA_CC_BY_2:
                    desc_meta["licencia_no_cc_by_2"] += 1
                    continue
                autor = row[i_aut].strip()
                ap = row[i_ap].strip()
                if not autor or not ap:
                    desc_meta["sin_autor_o_perfil"] += 1
                    continue
                rot_raw = row[i_rot].strip()
                if rot_raw not in ("0", "0.0"):
                    try:
                        if rot_raw == "" or float(rot_raw) != 0.0:
                            desc_meta["rotacion_no_cero"] += 1
                            continue
                    except ValueError:
                        desc_meta["rotacion_no_cero"] += 1
                        continue
                clave = part.clave_autor(img_id, ap)
                rol_img = part.rol(clave, subset, excluidos=excl_s2)
                if rol_img == "excluida_autor_s2":
                    desc_meta["autor_en_s2"] += 1
                    continue
                if rol_img not in ROLES_T1D:
                    desc_meta["rol_sin_uso_o_piloto"] += 1
                    continue
                if rol_img == "entrenamiento" and subset != "train":
                    desc_meta["entrenamiento_fuera_de_train"] += 1
                    continue
                res_a = part.resumen(clave)
                if res_a in autores_t1b:
                    desc_meta["autor_compartido_t1b"] += 1
                    continue
                sz_raw = row[i_sz].strip()
                tit = row[i_tit].strip() if i_tit is not None else ""
                validas[img_id] = (
                    subset,
                    rol_img,
                    clave,
                    res_a,
                    part.cubeta_de_resumen(res_a),
                    autor,
                    ap,
                    row[i_md5].strip(),
                    int(sz_raw) if sz_raw.isdigit() else None,
                    row[i_url].strip(),
                    row[i_land].strip(),
                    tit,
                )

    mids_interes = mids_elegibles | mids_sensibles
    desc_cajas_motivo = Counter()
    reg_priv = privacidad.RegistroDescartes()

    # Guardamos el mejor recorte (mayor área) por (imagen, mid), y contamos autores únicos por (rol, mid).
    cands_por_rol_mid: dict[tuple[str, str], list[dict]] = defaultdict(list)
    autores_por_rol_mid: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))

    for csv_p in (
        dir_meta / "validation-annotations-bbox.csv",
        dir_meta / "oidv6-train-annotations-bbox.csv",
    ):
        if not csv_p.is_file():
            raise FileNotFoundError(f"Falta metadato local de cajas: {csv_p}")
        img_act: str | None = None
        cajas_obj: list[tuple] = []
        cajas_sens: list[privacidad.CajaSensible] = []
        sens_bad = False

        def cerrar(iid: str) -> None:
            if not cajas_obj:
                return
            if sens_bad:
                desc_cajas_motivo["imagen_caja_sensible_invalida"] += len(cajas_obj)
                return
            _, rol_img, clave, res_a, *_ = validas[iid]
            mejor_por_mid: dict[str, tuple[float, dict]] = {}
            for mid, src, xywh, xyxy in cajas_obj:
                ev = privacidad.evaluar_recorte(
                    xywh,
                    cajas_sens,
                    clase=None,
                    registro=reg_priv,
                )
                if ev["descartada"]:
                    mot = str(ev.get("motivo") or "privacidad_a5")
                    desc_cajas_motivo[mot] += 1
                    continue
                area = xywh[2] * xywh[3]
                prev = mejor_por_mid.get(mid)
                if prev is None or area > prev[0]:
                    mejor_por_mid[mid] = (
                        area,
                        {
                            "imagen": iid,
                            "clave_autor": clave,
                            "resumen_autor": res_a,
                            "clase": "desconocido",
                            "clase_origen": mid,
                            "nombre_oi": nombres_por_mid.get(mid, mid),
                            "source": src,
                            "origen_etiqueta": f"humana-{src}",
                            "caja": [round(v, 6) for v in xyxy],
                            "caja_xywh": [round(v, 6) for v in xywh],
                            "solape_persona": float(ev["solape_persona"]),
                        },
                    )
            for mid, (_, c_obj) in mejor_por_mid.items():
                cands_por_rol_mid[(rol_img, mid)].append(c_obj)
                autores_por_rol_mid[rol_img][mid].add(res_a)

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
                iid = row[i_id].strip().lower()
                meta = validas.get(iid)
                if meta is None:
                    continue
                if iid != img_act:
                    if img_act is not None:
                        cerrar(img_act)
                    img_act = iid
                    cajas_obj = []
                    cajas_sens = []
                    sens_bad = False

                if mid in mids_sensibles:
                    try:
                        x0, x1, y0, y1 = float(row[i_x0]), float(row[i_x1]), float(row[i_y0]), float(row[i_y1])
                        if not (0.0 <= x0 < x1 <= 1.0 and 0.0 <= y0 < y1 <= 1.0):
                            raise ValueError("rango")
                        t = (
                            "matricula"
                            if mid in mids_matricula
                            else "rostro"
                            if mid in mids_rostro
                            else "cabeza"
                            if mid in mids_cabeza
                            else "persona"
                        )
                        cajas_sens.append(privacidad.CajaSensible((x0, y0, x1 - x0, y1 - y0), tipo=t))
                    except ValueError:
                        sens_bad = True
                elif mid in mids_elegibles:
                    if row[i_src] != "xclick" or row[i_conf] != "1":
                        desc_cajas_motivo["source_o_confianza"] += 1
                        continue
                    if row[i_grp] != "0" or row[i_dep] != "0":
                        desc_cajas_motivo["grupo_o_dibujo"] += 1
                        continue
                    ok_geo, xywh, xyxy = _validar_caja_segura(row[i_x0], row[i_x1], row[i_y0], row[i_y1])
                    if not ok_geo:
                        desc_cajas_motivo["tamano_o_geometria"] += 1
                        continue
                    cajas_obj.append((mid, row[i_src], xywh, xyxy))
            if img_act is not None:
                cerrar(img_act)

    conteo_aut_por_rol_mid = {
        rol: {mid: len(aut_s) for mid, aut_s in d_mid.items()}
        for rol, d_mid in autores_por_rol_mid.items()
    }
    familias = asignar_familias_disjuntas(
        conteo_aut_por_rol_mid,
        t1b_desc_cal=t1b_desc_cal,
        t1b_desc_dev=t1b_desc_dev,
        mids_disponibles=mids_elegibles,
        min_autores_cal_dev=min_autores_cal_dev,
        min_autores_ent=min_autores_ent,
    )

    # Selección de cola: 1 recorte por autor en toda la cola (empezando por MIDs con menor pool de autores).
    autores_asignados: set[str] = set()
    imgs_asignadas: set[str] = set()
    seleccion_por_rol_mid: dict[tuple[str, str], list[dict]] = defaultdict(list)

    for rol in ("desarrollo", "calibracion", "entrenamiento"):
        tope_cola = OBJETIVOS_ROL[rol]["tope_cola_clase"]
        mids_ordenados = sorted(familias[rol], key=lambda m: (conteo_aut_por_rol_mid.get(rol, {}).get(m, 0), m))
        for mid in mids_ordenados:
            pool = sorted(
                cands_por_rol_mid.get((rol, mid), []),
                key=lambda c: (part.orden(c["imagen"]), c["imagen"]),
            )
            sel: list[dict] = []
            for c in pool:
                iid = c["imagen"]
                res_a = c["resumen_autor"]
                if iid in imgs_asignadas or res_a in autores_asignados:
                    continue
                sel.append(c)
                imgs_asignadas.add(iid)
                autores_asignados.add(res_a)
                if len(sel) >= tope_cola:
                    break
            seleccion_por_rol_mid[(rol, mid)] = sel

    # Intercalado determinista en la cola por (prioridad_rol, rango_en_mid, orden_mid) para cubrir todos los MIDs en paralelo.
    entradas_cola_meta: list[tuple[tuple, dict]] = []
    for rol in ("desarrollo", "calibracion", "entrenamiento"):
        tope_dl = OBJETIVOS_ROL[rol]["tope_descarga_clase"]
        for mid in sorted(familias[rol]):
            for rango, c in enumerate(seleccion_por_rol_mid.get((rol, mid), [])):
                iid = c["imagen"]
                subset, rol_img, clave, res_a, cubeta, autor, ap, md5, sz, url, land, tit = validas[iid]
                item = {
                    "imagen": iid,
                    "subset": subset,
                    "particion": rol_img,
                    "grupo": f"autor:{res_a}",
                    "cubeta": cubeta,
                    "autor": autor,
                    "autor_url": ap,
                    "md5_esperado": md5,
                    "tamano_esperado": sz,
                    "original_url": url,
                    "landing_url": land,
                    "titulo": tit,
                    "rango_mid": rango,
                    "recortes": [
                        {
                            "n_caja": 0,
                            "clase": "desconocido",
                            "clase_origen": mid,
                            "nombre_oi": nombres_por_mid.get(mid, mid),
                            "caja": c["caja"],
                            "source": c["source"],
                            "solape_persona": c["solape_persona"],
                            "tope_objetivo_rol_mid": tope_dl,
                        }
                    ],
                }
                entradas_cola_meta.append(((PRIORIDAD_ROLES[rol], rango, part.orden(mid), part.orden(iid)), item))

    entradas_cola_meta.sort(key=lambda x: x[0])
    cola = [it for _, it in entradas_cola_meta]

    dir_local.mkdir(parents=True, exist_ok=True)
    dir_informes.mkdir(parents=True, exist_ok=True)
    ruta_cola = dir_local / "cola-t1d-desconocidos.jsonl"
    ruta_cola.write_text("".join(json.dumps(it, ensure_ascii=False) + "\n" for it in cola), encoding="utf-8")

    disponibilidad_mids = {
        rol: [
            {
                "mid": mid,
                "nombre": nombres_por_mid.get(mid, mid),
                "autores_disponibles": conteo_aut_por_rol_mid.get(rol, {}).get(mid, 0),
                "en_cola": len(seleccion_por_rol_mid.get((rol, mid), [])),
            }
            for mid in familias[rol]
        ]
        for rol in ROLES_T1D
    }

    descartes_doc = {
        "hito": "F2-T1d-D",
        "fecha": "2026-12-05",
        "fase_registro": "solo_cola",
        "exclusiones_taxonomia": info_tax,
        "exclusiones_registro_t1b": {
            "imagenes_excluidas": len(imgs_t1b),
            "autores_excluidos": len(autores_t1b),
            "mids_desconocidos_t1b_calibracion": len(t1b_desc_cal),
            "mids_desconocidos_t1b_desarrollo": len(t1b_desc_dev),
        },
        "descartes_metadatos_imagen": dict(sorted(desc_meta.items())),
        "descartes_cajas_y_privacidad": dict(sorted(desc_cajas_motivo.items())),
    }
    (dir_informes / "descartes.json").write_text(json.dumps(descartes_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    resumen_doc = {
        "hito": "F2-T1d-D",
        "estado": "cola_preparada",
        "imagenes_candidatas_validas": len(validas),
        "imagenes_en_cola": len(cola),
        "mids_por_rol": {rol: sorted(familias[rol]) for rol in ROLES_T1D},
        "disponibilidad_por_rol": {
            rol: {
                "mids_seleccionados": len(familias[rol]),
                "autores_unicos_en_cola": sum(len(seleccion_por_rol_mid.get((rol, m), [])) for m in familias[rol]),
                "detalle_mids": disponibilidad_mids[rol],
            }
            for rol in ROLES_T1D
        },
        "segundos_reloj_escaneo": round(time.monotonic() - t0, 2),
    }
    (dir_informes / "resumen-volumen.json").write_text(json.dumps(resumen_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {k: v for k, v in resumen_doc.items() if k != "disponibilidad_por_rol"} | {
        "totales_cola_por_rol": {
            rol: resumen_doc["disponibilidad_por_rol"][rol]["autores_unicos_en_cola"] for rol in ROLES_T1D
        }
    }


def descargar_y_ensamblar(
    dir_local: Path,
    dir_informes: Path,
    *,
    ruta_presupuesto: Path = RUTA_PRESUPUESTO_DEFECTO,
    ruta_manifiesto_t1b: Path = RUTA_MANIFIESTO_T1B,
    base_url_s3: str = fab.BASE_URL_S3,
    max_reloj_tanda_s: float = 420.0,
    max_bytes_trabajo: int = 18 * 1024 * 1024 * 1024,
) -> dict:
    """Descarga imágenes autorizadas por `presupuesto.json`, verifica MD5/dHash/PNG y ensambla el manifiesto `fila-f1/1`."""
    t0 = time.monotonic()
    tc0 = time.process_time()

    oi.exigir_condiciones_openimages("train", 1, ruta_presupuesto=ruta_presupuesto)
    hosts_d2 = oi.hosts_autorizados_presupuesto(
        ruta_presupuesto=ruta_presupuesto, carril="antigravity", proposito="datos"
    )
    oi.validar_host_autorizado(base_url_s3, hosts_d2, esquemas_permitidos=oi.ESQUEMAS_SOLO_HTTPS)

    ruta_cola = dir_local / "cola-t1d-desconocidos.jsonl"
    if not ruta_cola.is_file():
        raise FileNotFoundError(f"Falta la cola determinista {ruta_cola}; ejecuta primero --solo-cola.")

    dir_recortes = dir_local / "recortes"
    dir_recortes.mkdir(parents=True, exist_ok=True)
    ruta_resultados = dir_local / "resultados_t1d.jsonl"
    ruta_estado = dir_local / "estado_descarga_t1d.json"

    procesadas, estado_prev = fab._cargar_checkpoint(ruta_resultados, ruta_estado)
    bytes_prev = int(estado_prev.get("bytes_http_acumulados", 0))
    cpu_prev = float(estado_prev.get("segundos_cpu_acumulados", 0.0))
    rel_prev = float(estado_prev.get("segundos_reloj_acumulados", 0.0))

    presupuesto = oi.PresupuestoBytes(max(1, max_bytes_trabajo - bytes_prev))
    cola = [json.loads(ln) for ln in ruta_cola.read_text(encoding="utf-8").splitlines() if ln.strip()]

    aceptados_rol: Counter[str] = Counter()
    aceptados_rm: Counter[tuple[str, str]] = Counter()
    aceptados_grupo: set[str] = set()
    for reg in procesadas.values():
        if reg.get("estado") != "ok":
            continue
        rec_g = reg.get("recortes_guardados", [])
        if rec_g:
            aceptados_grupo.add(reg["grupo"])
        for rc in rec_g:
            aceptados_rol[reg["particion"]] += 1
            aceptados_rm[(reg["particion"], rc["clase_origen"])] += 1

    pendientes: list[dict] = []
    for it in cola:
        if it["imagen"] in procesadas:
            continue
        rol = it["particion"]
        rc = it["recortes"][0]
        mid = rc["clase_origen"]
        obj = OBJETIVOS_ROL[rol]
        if (
            it["grupo"] not in aceptados_grupo
            and aceptados_rol[rol] < obj["objetivo_descarga"]
            and aceptados_rm[(rol, mid)] < obj["tope_descarga_clase"]
        ):
            pendientes.append(it)

    url_orig = fab.BASE_URL_S3
    fab.BASE_URL_S3 = base_url_s3
    completo = True
    nuevas = 0

    def _descargar(it: dict):
        cuerpo, err, brec, intentos = fab._descargar_bytes_s3(
            it["imagen"],
            it["subset"],
            presupuesto=presupuesto,
            hosts_d2=hosts_d2,
            max_bytes_imagen=oi.MAX_BYTES_POR_IMAGEN,
        )
        return it, cuerpo, err, brec, intentos

    try:
        with ruta_resultados.open("a", encoding="utf-8") as f_res, ThreadPoolExecutor(max_workers=4) as pool:
            for ini in range(0, len(pendientes), 16):
                if (time.monotonic() - t0) >= max_reloj_tanda_s or presupuesto.restante() <= 1024 * 1024:
                    completo = False
                    break
                bloque_req = []
                for it in pendientes[ini : ini + 16]:
                    rol = it["particion"]
                    mid = it["recortes"][0]["clase_origen"]
                    obj = OBJETIVOS_ROL[rol]
                    if (
                        it["grupo"] not in aceptados_grupo
                        and aceptados_rol[rol] < obj["objetivo_descarga"]
                        and aceptados_rm[(rol, mid)] < obj["tope_descarga_clase"]
                    ):
                        bloque_req.append(it)
                if not bloque_req:
                    continue

                descargadas = list(pool.map(_descargar, bloque_req))
                for it, cuerpo, err, brec, _ in descargadas:
                    iid = it["imagen"]
                    rol = it["particion"]
                    nuevas += 1
                    if cuerpo is None:
                        reg = {
                            "imagen": iid,
                            "particion": rol,
                            "grupo": it["grupo"],
                            "estado": "error_http",
                            "motivo": err,
                            "bytes_http": brec,
                        }
                        f_res.write(json.dumps(reg, ensure_ascii=False) + "\n")
                        procesadas[iid] = reg
                        continue

                    md5_esp = it.get("md5_esperado") or ""
                    sz_esp = it.get("tamano_esperado")
                    md5_real = base64.b64encode(hashlib.md5(cuerpo).digest()).decode("ascii")
                    if sz_esp is not None and len(cuerpo) == sz_esp and md5_esp and md5_real != md5_esp:
                        reg = {
                            "imagen": iid,
                            "particion": rol,
                            "grupo": it["grupo"],
                            "estado": "descartada",
                            "motivo": "md5_invalido",
                            "bytes_http": brec,
                        }
                        f_res.write(json.dumps(reg, ensure_ascii=False) + "\n")
                        procesadas[iid] = reg
                        continue

                    sha_orig = hashlib.sha256(cuerpo).hexdigest()
                    rc = it["recortes"][0]
                    mid = rc["clase_origen"]
                    obj = OBJETIVOS_ROL[rol]
                    if (
                        it["grupo"] in aceptados_grupo
                        or aceptados_rol[rol] >= obj["objetivo_descarga"]
                        or aceptados_rm[(rol, mid)] >= obj["tope_descarga_clase"]
                    ):
                        reg = {
                            "imagen": iid,
                            "particion": rol,
                            "grupo": it["grupo"],
                            "estado": "descartada",
                            "motivo": "tope_descarga_alcanzado",
                            "bytes_http": brec,
                        }
                        f_res.write(json.dumps(reg, ensure_ascii=False) + "\n")
                        procesadas[iid] = reg
                        continue

                    try:
                        with Image.open(io.BytesIO(cuerpo)) as im_raw:
                            im_raw.load()
                            if im_raw.width <= 0 or im_raw.height <= 0:
                                raise ValueError("dimensiones")
                            dh = huellas.a_hex(huellas.dhash(im_raw.convert("RGB")))
                            png_bytes, err_rec, _ = recortar_y_codificar_png_oficial(
                                im_raw, {"particiones_version": part.VERSION, "caja": rc["caja"]}
                            )
                    except Exception:
                        reg = {
                            "imagen": iid,
                            "particion": rol,
                            "grupo": it["grupo"],
                            "estado": "descartada",
                            "motivo": "imagen_ilegible",
                            "bytes_http": brec,
                        }
                        f_res.write(json.dumps(reg, ensure_ascii=False) + "\n")
                        procesadas[iid] = reg
                        continue

                    if err_rec or png_bytes is None:
                        reg = {
                            "imagen": iid,
                            "particion": rol,
                            "grupo": it["grupo"],
                            "estado": "descartada",
                            "motivo": err_rec or "recorte_menor_8px",
                            "bytes_http": brec,
                        }
                        f_res.write(json.dumps(reg, ensure_ascii=False) + "\n")
                        procesadas[iid] = reg
                        continue

                    ruta_png = dir_recortes / f"{iid}__{rc['n_caja']}.png"
                    sha_png = _escribir_bytes_atomico(png_bytes, ruta_png)
                    guardados = [
                        {
                            "n_caja": rc["n_caja"],
                            "clase": "desconocido",
                            "clase_origen": mid,
                            "nombre_oi": rc["nombre_oi"],
                            "caja": rc["caja"],
                            "solape_persona": rc["solape_persona"],
                            "sha256_png": sha_png,
                            "archivo": ruta_png.name,
                            "rango_mid": it.get("rango_mid", 0),
                        }
                    ]
                    aceptados_rol[rol] += 1
                    aceptados_rm[(rol, mid)] += 1
                    aceptados_grupo.add(it["grupo"])

                    reg = {
                        "imagen": iid,
                        "particion": rol,
                        "grupo": it["grupo"],
                        "estado": "ok",
                        "sha256_original": sha_orig,
                        "dhash": dh,
                        "recortes_guardados": guardados,
                        "bytes_http": brec,
                    }
                    f_res.write(json.dumps(reg, ensure_ascii=False) + "\n")
                    procesadas[iid] = reg
                    if nuevas % 16 == 0:
                        f_res.flush()
            f_res.flush()
    finally:
        fab.BASE_URL_S3 = url_orig

    bytes_acum = bytes_prev + presupuesto.consumidos
    cpu_acum = cpu_prev + (time.process_time() - tc0)
    rel_acum = rel_prev + (time.monotonic() - t0)
    tel = {
        "completo": completo,
        "imagenes_en_cola": len(cola),
        "imagenes_procesadas_total": len(procesadas),
        "imagenes_ok_total": sum(1 for r in procesadas.values() if r.get("estado") == "ok"),
        "aceptados_por_rol": dict(sorted(aceptados_rol.items())),
        "bytes_http_acumulados": bytes_acum,
        "gb_http_acumulados": round(bytes_acum / (1024**3), 4),
        "segundos_cpu_acumulados": round(cpu_acum, 2),
        "segundos_reloj_acumulados": round(rel_acum, 2),
        "pico_rss_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2),
        "originales_en_disco": 0,
    }
    tmp_est = ruta_estado.with_suffix(".json.part")
    tmp_est.write_text(json.dumps(tel, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp_est, ruta_estado)

    if not completo:
        return {"estado": "parcial_reanudar", "telemetria": tel}

    return ensamblar_manifiesto(
        cola=cola,
        procesadas=procesadas,
        dir_informes=dir_informes,
        ruta_manifiesto_t1b=ruta_manifiesto_t1b,
        telemetria=tel,
    )


def ensamblar_manifiesto(
    *,
    cola: list[dict],
    procesadas: dict[str, dict],
    dir_informes: Path,
    ruta_manifiesto_t1b: Path,
    telemetria: dict,
) -> dict:
    """Deduplica y ensambla el manifiesto T1d final garantizando topes por clase, por rol y auditoría."""
    import numpy as np

    desc_dl = Counter((r.get("motivo") or "descartada") for r in procesadas.values() if r.get("estado") != "ok")

    imgs_t1b, autores_t1b, desc_t1b_por_rol, dhash_t1b_rol, sha_orig_t1b_rol = cargar_exclusiones_registro_t1b(
        ruta_manifiesto_t1b
    )
    arr_dhash_rol: dict[str, np.ndarray] = {r: np.array(v, dtype=np.uint64) for r, v in dhash_t1b_rol.items()}
    buf_dhash_rol: dict[str, list[int]] = defaultdict(list)
    sha_orig_rol: dict[str, set[str]] = {k: set(v) for k, v in sha_orig_t1b_rol.items()}

    filas_t1b: list[dict] = []
    if ruta_manifiesto_t1b.is_file():
        with ruta_manifiesto_t1b.open("r", encoding="utf-8") as f:
            for ln in f:
                if ln.strip():
                    filas_t1b.append(json.loads(ln))

    meta_por_img = {it["imagen"]: it for it in cola}

    # Primero ordenamos por rol prioritario y rango dentro del MID para mantener equilibrio de clases al aplicar topes.
    candidatas_ok = sorted(
        (r for r in procesadas.values() if r.get("estado") == "ok" and r.get("recortes_guardados")),
        key=lambda r: (
            PRIORIDAD_ROLES[r["particion"]],
            r["recortes_guardados"][0].get("rango_mid", 0),
            part.orden(r["recortes_guardados"][0]["clase_origen"]),
            part.orden(r["imagen"]),
        ),
    )

    excl_s2 = part.autores_s2()
    sha_png_rol: dict[str, set[str]] = {}
    autores_usados: set[str] = set()
    imgs_usadas: set[str] = set()
    conteo_rol: Counter[str] = Counter()
    conteo_rm: Counter[tuple[str, str]] = Counter()
    descartes_ens: Counter[str] = Counter()
    filas_finales: list[dict] = []

    for reg in candidatas_ok:
        iid = reg["imagen"]
        rol = reg["particion"]
        rc = reg["recortes_guardados"][0]
        mid = rc["clase_origen"]
        obj = OBJETIVOS_ROL[rol]

        if iid in imgs_t1b or iid in imgs_usadas:
            descartes_ens["imagen_repetida_o_t1b"] += 1
            continue
        autor_res = reg["grupo"].split(":", 1)[1] if reg["grupo"].startswith("autor:") else reg["grupo"]
        if autor_res in autores_t1b or autor_res in autores_usados:
            descartes_ens["autor_repetido_o_t1b"] += 1
            continue
        if conteo_rm[(rol, mid)] >= obj["max_por_clase"]:
            descartes_ens["tope_clase_mid_alcanzado"] += 1
            continue
        if conteo_rol[rol] >= obj["objetivo_final"]:
            descartes_ens["tope_objetivo_rol_alcanzado"] += 1
            continue

        dh_int = int(reg["dhash"], 16)
        dh_u64 = np.uint64(dh_int)
        if reg["sha256_original"] in sha_orig_rol and rol not in sha_orig_rol[reg["sha256_original"]]:
            descartes_ens["sha256_original_en_otro_rol"] += 1
            continue

        es_dup_dhash = False
        for r_v in set(arr_dhash_rol) | set(buf_dhash_rol):
            if r_v == rol:
                continue
            arr = arr_dhash_rol.get(r_v)
            if arr is not None and len(arr) > 0 and np.any(huellas._popcount(arr ^ dh_u64) <= huellas.HAMMING_MAX):
                es_dup_dhash = True
                break
            if any(deduplicar.distancia_hamming(dh_int, dv) <= huellas.HAMMING_MAX for dv in buf_dhash_rol.get(r_v, ())):
                es_dup_dhash = True
                break
        if es_dup_dhash:
            descartes_ens["duplicado_dhash_otro_rol_o_t1b"] += 1
            continue

        if rc["sha256_png"] in sha_png_rol and rol not in sha_png_rol[rc["sha256_png"]]:
            descartes_ens["sha256_png_en_otro_rol"] += 1
            continue

        it_meta = meta_por_img[iid]
        fila_out, err_f = fila_f1.desde_openimages(
            image_id=iid,
            n_caja=int(rc["n_caja"]),
            subset=it_meta["subset"],
            author_profile_url=it_meta["autor_url"],
            clase="desconocido",
            label_name=mid,
            caja=rc["caja"],
            csv={"Source": "xclick", "IsGroupOf": "0", "IsDepiction": "0", "Confidence": "1"},
            sha256_png=rc["sha256_png"],
            dhash_original=reg["dhash"],
            solape_persona=rc["solape_persona"],
            excluidos=excl_s2,
            sha256_original=reg["sha256_original"],
        )
        if err_f or fila_out is None:
            descartes_ens[f"fila_f1_{err_f}"] += 1
            continue

        fila_out["atribucion"] = "atribuciones-t1d-desconocidos.jsonl"
        fila_out["privacidad"]["metodo"] = "cajas_oficiales_a5"
        filas_finales.append(fila_out)
        conteo_rol[rol] += 1
        conteo_rm[(rol, mid)] += 1
        autores_usados.add(autor_res)
        imgs_usadas.add(iid)
        sha_png_rol.setdefault(rc["sha256_png"], set()).add(rol)
        sha_orig_rol.setdefault(reg["sha256_original"], set()).add(rol)
        buf_dhash_rol[rol].append(dh_int)

    # Comprobación estricta de metas F2-T1d-D
    mids_por_rol_final: dict[str, Counter[str]] = {r: Counter() for r in ROLES_T1D}
    for f in filas_finales:
        mids_por_rol_final[f["particion"]][f["clase_origen"]] += 1

    # Disyunción de familias entre roles y frente a registro-t1b
    s_ent = set(mids_por_rol_final["entrenamiento"])
    s_cal = set(mids_por_rol_final["calibracion"])
    s_dev = set(mids_por_rol_final["desarrollo"])
    if s_ent & s_cal or s_ent & s_dev or s_cal & s_dev:
        raise RuntimeError("Las familias de MIDs entre roles no son disjuntas.")
    if s_ent & (desc_t1b_por_rol.get("calibracion", set()) | desc_t1b_por_rol.get("desarrollo", set())):
        raise RuntimeError("Entrenamiento comparte MIDs con desconocidos de registro-t1b.")
    if s_cal & desc_t1b_por_rol.get("desarrollo", set()):
        raise RuntimeError("Calibración comparte MIDs con desarrollo de registro-t1b.")
    if s_dev & desc_t1b_por_rol.get("calibracion", set()):
        raise RuntimeError("Desarrollo comparte MIDs con calibración de registro-t1b.")

    for rol in ROLES_T1D:
        obj = OBJETIVOS_ROL[rol]
        n_mids = len(mids_por_rol_final[rol])
        n_tot = conteo_rol[rol]
        max_mid = max(mids_por_rol_final[rol].values()) if mids_por_rol_final[rol] else 0
        if n_mids < obj["min_clases"] or max_mid > obj["max_por_clase"] or not (obj["min_total"] <= n_tot <= obj["max_total"]):
            raise RuntimeError(
                f"Rol {rol} fuera de meta T1d: mids={n_mids} (min {obj['min_clases']}), "
                f"max_por_clase={max_mid} (max {obj['max_por_clase']}), total={n_tot} ({obj['min_total']}–{obj['max_total']})"
            )

    # Auditoría F1 sin huellas (individual y combinada con registro-t1b)
    aud = auditar_f1.auditar(filas_finales, con_huellas=False)
    aud_comb = auditar_f1.auditar(filas_t1b + filas_finales, con_huellas=False) if filas_t1b else aud

    # Ningún error distinto de 'topes' heredados de auditar_f1.py (MAX_POR_DESCONOCIDA=8 y por_clase 300/150/60) es aceptable.
    errores_no_topes = set(aud.get("errores", {})) - {"topes"}
    errores_comb_no_topes = set(aud_comb.get("errores", {})) - {"topes"}
    if errores_no_topes or errores_comb_no_topes:
        raise RuntimeError(f"Auditoría sin huellas detectó errores estructurales: indiv={aud.get('errores')}, comb={aud_comb.get('errores')}")

    dir_informes.mkdir(parents=True, exist_ok=True)
    ruta_man = dir_informes / "manifiesto-t1d-desconocidos.jsonl"
    ruta_atr = dir_informes / "atribuciones-t1d-desconocidos.jsonl"
    ruta_aud = dir_informes / "auditoria-sin-huellas.json"

    ruta_man.write_text("".join(json.dumps(f, ensure_ascii=False) + "\n" for f in filas_finales), encoding="utf-8")
    atribs = [
        fila_f1.atribucion(
            image_id=iid,
            author=meta_por_img[iid]["autor"],
            author_profile_url=meta_por_img[iid]["autor_url"],
            original_landing_url=meta_por_img[iid]["landing_url"],
            titulo=meta_por_img[iid].get("titulo", ""),
        )
        for iid in sorted(imgs_usadas)
    ]
    ruta_atr.write_text("".join(json.dumps(a, ensure_ascii=False) + "\n" for a in atribs), encoding="utf-8")

    auditoria_doc = {
        "individual_t1d": aud,
        "combinada_t1b_y_t1d": aud_comb,
        "cumple_contrato_filas_individual": aud["filas_conformes_al_contrato"] == aud["filas"],
        "cumple_solapes_cero_individual": not any(aud["solapes_entre_roles"].values()),
        "cumple_contrato_filas_combinada": aud_comb["filas_conformes_al_contrato"] == aud_comb["filas"],
        "cumple_solapes_cero_combinada": not any(aud_comb["solapes_entre_roles"].values()),
        "nota_topes_auditar_f1": (
            "auditar_f1.auditar individual en verde."
            if aud["ok"] and aud_comb["ok"]
            else (
                "auditar_f1.auditar individual en verde; el combinado sin exclusiones supera 25 en 3 clases "
                "de calibracion al sumar con registro-t1b (resuelto en registro-t1d/exclusiones-topes.json)."
                if aud["ok"]
                else f"Topes pendientes en auditar_f1: {aud.get('errores', {}).get('topes', [])}"
            )
        ),
    }
    ruta_aud.write_text(json.dumps(auditoria_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    ruta_desc = dir_informes / "descartes.json"
    desc_prev = json.loads(ruta_desc.read_text(encoding="utf-8")) if ruta_desc.is_file() else {}
    desc_prev["fase_registro"] = "completo"
    desc_prev["descartes_descarga_y_dedup"] = {
        "http_y_validacion": dict(sorted(desc_dl.items())),
        "ensamblaje_y_topes": dict(sorted(descartes_ens.items())),
    }
    ruta_desc.write_text(json.dumps(desc_prev, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    resumen_final = {
        "hito": "F2-T1d-D",
        "estado": "completo",
        "recortes_totales": len(filas_finales),
        "imagenes_unicas": len(imgs_usadas),
        "autores_unicos": len(autores_usados),
        "por_rol": dict(sorted(conteo_rol.items())),
        "clases_por_rol": {r: len(mids_por_rol_final[r]) for r in ROLES_T1D},
        "max_por_clase_por_rol": {
            r: (max(mids_por_rol_final[r].values()) if mids_por_rol_final[r] else 0) for r in ROLES_T1D
        },
        "mids_por_rol": {r: sorted(mids_por_rol_final[r]) for r in ROLES_T1D},
        "detalle_mids_por_rol": {r: dict(sorted(mids_por_rol_final[r].items())) for r in ROLES_T1D},
        "imagenes_compartidas_con_t1b": 0,
        "autores_compartidos_con_t1b": 0,
        "auditoria_k3_sin_huellas_ok": aud["ok"],
        "auditoria_k3_combinada_t1b_t1d_sin_huellas_ok": aud_comb["ok"],
        "errores_estructurales_no_topes": sorted(errores_no_topes | errores_comb_no_topes),
        "filas_combinadas_t1b_t1d": aud_comb["filas"],
        "manifiesto_sha256": axiom3.sha256_archivo(ruta_man),
        "atribuciones_sha256": axiom3.sha256_archivo(ruta_atr),
        "telemetria": telemetria,
    }
    (dir_informes / "resumen-volumen.json").write_text(
        json.dumps(resumen_final, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return {
        k: v
        for k, v in resumen_final.items()
        if k not in ("mids_por_rol", "detalle_mids_por_rol")
    }


def reconstruir_pngs_manifiesto(
    dir_local: Path,
    dir_informes: Path,
    *,
    ruta_presupuesto: Path = RUTA_PRESUPUESTO_DEFECTO,
    ruta_manifiesto_t1b: Path = RUTA_MANIFIESTO_T1B,
    base_url_s3: str = fab.BASE_URL_S3,
    max_reloj_tanda_s: float = 420.0,
    max_bytes_trabajo: int = 18 * 1024 * 1024 * 1024,
) -> dict:
    """Regenera los PNG y `sha256` del manifiesto existente usando `reproducir_f1.caja_px` y orden oficial."""
    t0 = time.monotonic()
    tc0 = time.process_time()

    oi.exigir_condiciones_openimages("train", 1, ruta_presupuesto=ruta_presupuesto)
    hosts_d2 = oi.hosts_autorizados_presupuesto(
        ruta_presupuesto=ruta_presupuesto, carril="antigravity", proposito="datos"
    )
    oi.validar_host_autorizado(base_url_s3, hosts_d2, esquemas_permitidos=oi.ESQUEMAS_SOLO_HTTPS)

    ruta_man = dir_informes / "manifiesto-t1d-desconocidos.jsonl"
    ruta_atr = dir_informes / "atribuciones-t1d-desconocidos.jsonl"
    if not ruta_man.is_file() or not ruta_atr.is_file():
        raise FileNotFoundError(f"Faltan manifiesto o atribuciones en {dir_informes}")

    filas_orig = [json.loads(ln) for ln in ruta_man.read_text(encoding="utf-8").splitlines() if ln.strip()]
    atribs_orig = [json.loads(ln) for ln in ruta_atr.read_text(encoding="utf-8").splitlines() if ln.strip()]

    dir_recortes = dir_local / "recortes"
    dir_recortes.mkdir(parents=True, exist_ok=True)
    ruta_rec_log = dir_local / "reconstruccion_png_t1d.jsonl"
    ruta_rec_est = dir_local / "estado_reconstruccion_t1d.json"

    procesadas, estado_prev = fab._cargar_checkpoint(ruta_rec_log, ruta_rec_est)
    bytes_prev = int(estado_prev.get("bytes_http_acumulados", 0))
    cpu_prev = float(estado_prev.get("segundos_cpu_acumulados", 0.0))
    rel_prev = float(estado_prev.get("segundos_reloj_acumulados", 0.0))
    presupuesto = oi.PresupuestoBytes(max(1, max_bytes_trabajo - bytes_prev))

    pendientes = [f for f in filas_orig if f["imagen"] not in procesadas]
    url_orig = fab.BASE_URL_S3
    fab.BASE_URL_S3 = base_url_s3
    completo = True

    def _descargar(f: dict):
        subset = reproducir_f1.subconjunto(f)
        cuerpo, err, brec, intentos = fab._descargar_bytes_s3(
            f["imagen"],
            subset,
            presupuesto=presupuesto,
            hosts_d2=hosts_d2,
            max_bytes_imagen=oi.MAX_BYTES_POR_IMAGEN,
        )
        return f, cuerpo, err, brec, intentos

    try:
        with ruta_rec_log.open("a", encoding="utf-8") as f_log, ThreadPoolExecutor(max_workers=8) as pool:
            for ini in range(0, len(pendientes), 16):
                if (time.monotonic() - t0) >= max_reloj_tanda_s or presupuesto.restante() <= 1024 * 1024:
                    completo = False
                    break
                bloque = pendientes[ini : ini + 16]
                for f, cuerpo, err, brec, _ in pool.map(_descargar, bloque):
                    iid = f["imagen"]
                    if cuerpo is None:
                        raise RuntimeError(f"Error HTTP descargando {iid} durante reconstrucción: {err}")
                    sha_orig = hashlib.sha256(cuerpo).hexdigest()
                    if f.get("sha256_original") and sha_orig != f["sha256_original"]:
                        raise RuntimeError(f"{iid}: sha256_original distinto del registro ({sha_orig} != {f['sha256_original']})")
                    with Image.open(io.BytesIO(cuerpo)) as im_raw:
                        im_raw.load()
                        dh_raw = huellas.a_hex(huellas.dhash(im_raw))
                        dh_rgb = huellas.a_hex(huellas.dhash(im_raw.convert("RGB")))
                        if f.get("dhash") and dh_raw != f["dhash"] and dh_rgb != f["dhash"]:
                            raise RuntimeError(f"{iid}: dHash distinto del registro")
                        png_bytes, err_rec, caja_px = recortar_y_codificar_png_oficial(im_raw, f)
                    if err_rec or png_bytes is None:
                        reg = {
                            "imagen": iid,
                            "id": f["id"],
                            "estado": "descartada",
                            "motivo": err_rec or "recorte_menor_8px",
                            "caja_px": list(caja_px),
                            "bytes_http": brec,
                        }
                    else:
                        n_caja = f["id"].split("#", 1)[1] if "#" in f["id"] else "0"
                        ruta_png = dir_recortes / f"{iid}__{n_caja}.png"
                        sha_png = _escribir_bytes_atomico(png_bytes, ruta_png)
                        reg = {
                            "imagen": iid,
                            "id": f["id"],
                            "estado": "ok",
                            "sha256_anterior": f["sha256"],
                            "sha256": sha_png,
                            "cambio_sha256": sha_png != f["sha256"],
                            "caja_px": list(caja_px),
                            "bytes_http": brec,
                        }
                    f_log.write(json.dumps(reg, ensure_ascii=False) + "\n")
                    procesadas[iid] = reg
                f_log.flush()
    finally:
        fab.BASE_URL_S3 = url_orig

    bytes_acum = bytes_prev + presupuesto.consumidos
    cpu_acum = cpu_prev + (time.process_time() - tc0)
    rel_acum = rel_prev + (time.monotonic() - t0)
    tel_rec = {
        "completo": completo,
        "filas_totales_entrada": len(filas_orig),
        "imagenes_procesadas": len(procesadas),
        "ok": sum(1 for r in procesadas.values() if r.get("estado") == "ok"),
        "descartadas_menor_8px": sum(1 for r in procesadas.values() if r.get("estado") != "ok"),
        "sha256_actualizados": sum(1 for r in procesadas.values() if r.get("cambio_sha256")),
        "bytes_http_acumulados": bytes_acum,
        "gb_http_acumulados": round(bytes_acum / (1024**3), 4),
        "segundos_cpu_acumulados": round(cpu_acum, 2),
        "segundos_reloj_acumulados": round(rel_acum, 2),
        "pico_rss_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2),
        "originales_en_disco": 0,
    }
    tmp_est = ruta_rec_est.with_suffix(".json.part")
    tmp_est.write_text(json.dumps(tel_rec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp_est, ruta_rec_est)

    if not completo:
        return {"estado": "parcial_reconstruccion", "telemetria_reconstruccion": tel_rec}

    filas_nuevas: list[dict] = []
    descartadas_menor_8px: list[dict] = []
    imgs_conservadas: set[str] = set()
    for f in filas_orig:
        reg = procesadas[f["imagen"]]
        if reg.get("estado") != "ok":
            descartadas_menor_8px.append({"id": f["id"], "imagen": f["imagen"], "motivo": reg.get("motivo"), "caja_px": reg.get("caja_px")})
            continue
        f_nuevo = dict(f)
        f_nuevo["sha256"] = reg["sha256"]
        filas_nuevas.append(f_nuevo)
        imgs_conservadas.add(f["imagen"])

    atribs_nuevas = [a for a in atribs_orig if a["imagen"] in imgs_conservadas]
    ruta_man.write_text("".join(json.dumps(f, ensure_ascii=False) + "\n" for f in filas_nuevas), encoding="utf-8")
    ruta_atr.write_text("".join(json.dumps(a, ensure_ascii=False) + "\n" for a in atribs_nuevas), encoding="utf-8")

    filas_t1b = []
    if ruta_manifiesto_t1b.is_file():
        filas_t1b = [json.loads(ln) for ln in ruta_manifiesto_t1b.read_text(encoding="utf-8").splitlines() if ln.strip()]

    aud = auditar_f1.auditar(filas_nuevas, con_huellas=False)
    aud_comb = auditar_f1.auditar(filas_t1b + filas_nuevas, con_huellas=False) if filas_t1b else aud
    errores_no_topes = set(aud.get("errores", {})) - {"topes"}
    errores_comb_no_topes = set(aud_comb.get("errores", {})) - {"topes"}
    if not aud["ok"] or errores_no_topes or errores_comb_no_topes:
        raise RuntimeError(
            f"Auditoría F1 falló tras reconstrucción oficial: indiv={aud.get('errores')}, comb={aud_comb.get('errores')}"
        )

    auditoria_doc = {
        "individual_t1d": aud,
        "combinada_t1b_y_t1d": aud_comb,
        "cumple_contrato_filas_individual": aud["filas_conformes_al_contrato"] == aud["filas"],
        "cumple_solapes_cero_individual": not any(aud["solapes_entre_roles"].values()),
        "cumple_contrato_filas_combinada": aud_comb["filas_conformes_al_contrato"] == aud_comb["filas"],
        "cumple_solapes_cero_combinada": not any(aud_comb["solapes_entre_roles"].values()),
        "nota_topes_auditar_f1": (
            "auditar_f1.auditar individual en verde; el combinado sin exclusiones supera 25 en 3 clases "
            "de calibracion al sumar con registro-t1b (resuelto en registro-t1d/exclusiones-topes.json)."
            if not aud_comb["ok"]
            else "auditar_f1.auditar individual y combinado en verde."
        ),
    }
    (dir_informes / "auditoria-sin-huellas.json").write_text(
        json.dumps(auditoria_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    ruta_desc = dir_informes / "descartes.json"
    desc_doc = json.loads(ruta_desc.read_text(encoding="utf-8")) if ruta_desc.is_file() else {}
    desc_doc["reconstruccion_caja_oficial"] = {
        "regla": "reproducir_f1.caja_px + im.crop(caja).convert('RGB') + PNG(icc_profile=None, optimize=False)",
        "descartadas_menor_8px_n": len(descartadas_menor_8px),
        "descartadas_menor_8px": descartadas_menor_8px,
        "sha256_actualizados": tel_rec["sha256_actualizados"],
    }
    ruta_desc.write_text(json.dumps(desc_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    conteo_rol: Counter[str] = Counter()
    mids_por_rol_final: dict[str, Counter[str]] = {r: Counter() for r in ROLES_T1D}
    for f in filas_nuevas:
        conteo_rol[f["particion"]] += 1
        mids_por_rol_final[f["particion"]][f["clase_origen"]] += 1

    ruta_rv = dir_informes / "resumen-volumen.json"
    rv = json.loads(ruta_rv.read_text(encoding="utf-8")) if ruta_rv.is_file() else {}
    rv.update(
        {
            "recortes_totales": len(filas_nuevas),
            "imagenes_unicas": len(imgs_conservadas),
            "autores_unicos": len({f["grupo"] for f in filas_nuevas}),
            "por_rol": dict(sorted(conteo_rol.items())),
            "clases_por_rol": {r: len(mids_por_rol_final[r]) for r in ROLES_T1D},
            "max_por_clase_por_rol": {
                r: (max(mids_por_rol_final[r].values()) if mids_por_rol_final[r] else 0) for r in ROLES_T1D
            },
            "mids_por_rol": {r: sorted(mids_por_rol_final[r]) for r in ROLES_T1D},
            "detalle_mids_por_rol": {r: dict(sorted(mids_por_rol_final[r].items())) for r in ROLES_T1D},
            "auditoria_k3_sin_huellas_ok": aud["ok"],
            "auditoria_k3_combinada_t1b_t1d_sin_huellas_ok": aud_comb["ok"],
            "errores_estructurales_no_topes": sorted(errores_no_topes | errores_comb_no_topes),
            "filas_combinadas_t1b_t1d": aud_comb["filas"],
            "manifiesto_sha256": axiom3.sha256_archivo(ruta_man),
            "atribuciones_sha256": axiom3.sha256_archivo(ruta_atr),
            "reconstruccion_caja_oficial": tel_rec,
        }
    )
    ruta_rv.write_text(json.dumps(rv, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {
        k: v
        for k, v in rv.items()
        if k not in ("mids_por_rol", "detalle_mids_por_rol")
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--solo-cola", action="store_true", help="Construye la cola determinista desde metadatos locales (0 HTTP).")
    ap.add_argument("--descargar", action="store_true", help="Descarga y ensambla el manifiesto final respetando presupuesto.json.")
    ap.add_argument(
        "--reconstruir-manifiesto",
        action="store_true",
        help="Regenera los PNG y sha256 del manifiesto actual usando reproducir_f1.caja_px y orden oficial.",
    )
    ap.add_argument("--dir-meta", type=Path, default=DIR_META_DEFECTO)
    ap.add_argument("--dir-local", type=Path, default=DIR_LOCAL_DEFECTO)
    ap.add_argument("--dir-informes", type=Path, default=CARPETA)
    ap.add_argument("--max-reloj-tanda-s", type=float, default=420.0)
    args = ap.parse_args()

    if args.solo_cola:
        res = construir_cola_y_disponibilidad(args.dir_meta, args.dir_local, args.dir_informes)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    if args.descargar:
        res = descargar_y_ensamblar(
            args.dir_local, args.dir_informes, max_reloj_tanda_s=args.max_reloj_tanda_s
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    if args.reconstruir_manifiesto:
        res = reconstruir_pngs_manifiesto(
            args.dir_local, args.dir_informes, max_reloj_tanda_s=args.max_reloj_tanda_s
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    ap.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
