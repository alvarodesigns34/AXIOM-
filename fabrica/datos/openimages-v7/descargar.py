"""Receta de descarga y manifiesto de Open Images V7 (partición train, A3).

Reglas estrictas aplicadas en código:
- Solo permite particiones 'train' y 'validation'; rechaza 'test' (reservada para S2 sellado).
- Verifica licencia de ficha (base-openimages-v7.json) y comprueba License == CC BY 2.0 imagen a imagen.
- Aplica el filtro de privacidad (A5: solape < 0,1 con subárboles sensibles) y registra descartes.
- Excluye toda imagen en fabrica/evaluacion/sellado/s2-openimages.jsonl (A6 + sellado.fugas).
- En F0 lee solo un prefijo acotado por rango HTTP de oidv6-train-annotations-bbox.csv (16 MB por defecto)
  y descarga <= 200 imágenes reales desde open-images-dataset.s3.amazonaws.com (<< 2 GB).

Uso desde la raíz del repositorio:
    python3 fabrica/datos/openimages-v7/descargar.py --limite 100 --salida fabrica/datos/salida/openimages-humo
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import os
import sys
import time
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

CARPETA = Path(__file__).resolve().parent
RAIZ = CARPETA.parents[2]
sys.path.insert(0, str(RAIZ / "fabrica" / "comun"))
sys.path.insert(0, str(RAIZ / "fabrica" / "datos"))
sys.path.insert(0, str(RAIZ / "fabrica" / "datos" / "deduplicacion"))
sys.path.insert(0, str(RAIZ / "fabrica" / "evaluacion"))
import axiom3  # noqa: E402
import deduplicar  # noqa: E402
import privacidad  # noqa: E402
import sellado  # noqa: E402

CONJUNTO = "openimages-v7"
LICENCIA_CC_BY_2 = "https://creativecommons.org/licenses/by/2.0/"
SEMILLA_DEFECTO = 20261203
MAX_IMAGENES_F0 = 200
LADO_MIN = 0.08
AREA_MIN = 0.01

URLS_OFICIALES = {
    "clases": "https://storage.googleapis.com/openimages/v7/oidv7-class-descriptions-boxable.csv",
    "jerarquia": "https://storage.googleapis.com/openimages/2018_04/bbox_labels_600_hierarchy.json",
    "train_imagenes": "https://storage.googleapis.com/openimages/2018_04/train/train-images-boxable-with-rotation.csv",
    "train_cajas": "https://storage.googleapis.com/openimages/v6/oidv6-train-annotations-bbox.csv",
    "validation_imagenes": "https://storage.googleapis.com/openimages/2018_04/validation/validation-images-with-rotation.csv",
    "validation_cajas": "https://storage.googleapis.com/openimages/v5/validation-annotations-bbox.csv",
}
SHA256_OFICIALES = {
    "oidv7-class-descriptions-boxable.csv": "1839e0e7e84130ae281f7f67413768601b031581c0c42e7fc17527b8e2a99aa9",
    "bbox_labels_600_hierarchy.json": "a28f06e83c8378c4285d92d768ceda7568a48cac3c02994b6c346df804e7d612",
}


def exigir_condiciones_openimages(particion: str, limite: int) -> dict:
    """Comprueba la ficha base-openimages-v7 y las restricciones de partición y cupo F0."""
    if particion not in ("train", "validation"):
        raise PermissionError(
            f"Partición «{particion}» prohibida para entrenamiento/descarga: test está reservada para S2 sellado."
        )
    if limite < 1 or limite > MAX_IMAGENES_F0:
        raise ValueError(f"En F0 el límite de descarga debe estar entre 1 y {MAX_IMAGENES_F0} imágenes (recibido {limite}).")
    ficha = axiom3.conjunto(CONJUNTO)
    if not ficha["licencia"]["verificada"]:
        raise PermissionError("Open Images V7 no tiene la licencia verificada en el registro.")
    if ficha["usos"]["entrenamiento"] not in ("permitido", "condicionado"):
        raise PermissionError(f"Uso de entrenamiento no autorizado: {ficha['usos']['entrenamiento']}")
    return ficha


def expandir_subarbol(jerarquia: dict, mids_raiz: set[str]) -> set[str]:
    """Devuelve todos los MID descendientes (incluidos) de mids_raiz en la jerarquía oficial."""
    salida: set[str] = set()

    def visitar(nodo: dict, dentro: bool) -> None:
        ahora = dentro or (nodo.get("LabelName") in mids_raiz)
        if ahora and "LabelName" in nodo:
            salida.add(nodo["LabelName"])
        for hijo in nodo.get("Subcategory", []):
            visitar(hijo, ahora)

    visitar(jerarquia, False)
    return salida


def descargar_archivo(url: str, destino: Path, *, max_bytes: int | None = None, sha_esperado: str | None = None) -> Path:
    """Descarga un archivo oficial completo o su prefijo por rango HTTP."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    if not destino.is_file():
        cabeceras = {"Range": f"bytes=0-{max_bytes - 1}"} if max_bytes is not None else {}
        req = urllib.request.Request(url, headers=cabeceras)
        parcial = destino.with_suffix(destino.suffix + ".part")
        with urllib.request.urlopen(req, timeout=180) as resp, parcial.open("wb") as out:
            while True:
                bloque = resp.read(1 << 20)
                if not bloque:
                    break
                out.write(bloque)
        os.replace(parcial, destino)
    if sha_esperado:
        actual = axiom3.sha256_archivo(destino)
        if actual != sha_esperado:
            raise ValueError(f"{destino.name}: SHA-256 inesperado ({actual} != {sha_esperado})")
    return destino


def leer_cajas_prefijo(ruta_csv: Path, *, truncado: bool = True) -> dict[str, list[dict]]:
    """Lee las filas de cajas y descarta el último ImageID si el CSV fue cortado por rango."""
    texto = ruta_csv.read_bytes().decode("utf-8", errors="ignore")
    lineas = texto.splitlines()
    if truncado and len(lineas) > 2:
        # Elimina la última línea posiblemente partida y todas las del último ImageID incompleto.
        lineas = lineas[:-1]
        ultimo_id = lineas[-1].split(",", 1)[0]
        while len(lineas) > 1 and lineas[-1].split(",", 1)[0] == ultimo_id:
            lineas.pop()
    por_imagen: dict[str, list[dict]] = defaultdict(list)
    for fila in csv.DictReader(io.StringIO("\n".join(lineas))):
        por_imagen[fila["ImageID"]].append(fila)
    return por_imagen


def cargar_metadatos_imagenes(ruta_csv: Path, ids_objetivo: set[str], particion: str) -> dict[str, dict]:
    """Lee en streaming el CSV oficial de imágenes reteniendo solo los ImageID de interés."""
    encontradas: dict[str, dict] = {}
    with ruta_csv.open(encoding="utf-8", newline="") as fh:
        for fila in csv.DictReader(fh):
            img_id = fila["ImageID"]
            if img_id in ids_objetivo:
                if fila.get("Subset") and fila["Subset"] != particion:
                    continue
                encontradas[img_id] = {
                    "License": fila.get("License", ""),
                    "Author": fila.get("Author", ""),
                    "OriginalLandingURL": fila.get("OriginalLandingURL", ""),
                    "Rotation": fila.get("Rotation", ""),
                    "Thumbnail300KURL": fila.get("Thumbnail300KURL", ""),
                }
                if len(encontradas) == len(ids_objetivo):
                    break
    return encontradas


def seleccionar_candidatos(
    cajas_por_imagen: dict[str, list[dict]],
    meta_imagenes: dict[str, dict],
    mapeo: dict,
    jerarquia: dict,
    *,
    particion: str,
    limite: int,
    semilla: int = SEMILLA_DEFECTO,
) -> tuple[list[dict], dict]:
    """Aplica licencia por imagen, privacidad (A5), exclusión de sellados (A6) y muestreo equilibrado."""
    mid_a_clase: dict[str, str] = {}
    for clase_tax, lista in mapeo["clases_detalle"].items():
        for elem in lista:
            mid_a_clase[elem["mid"]] = clase_tax

    mids_sensibles = expandir_subarbol(jerarquia, set(mapeo["sensibles"]["mids"].values()))
    mid_matricula = mapeo["sensibles"]["mids"].get("Vehicle registration plate")
    mids_matricula = expandir_subarbol(jerarquia, {mid_matricula}) if mid_matricula else set()

    # Filtrado de capa 1 contra sellados (s2-openimages.jsonl).
    candidatos_ids = [{"conjunto": CONJUNTO, "id": img_id} for img_id in sorted(cajas_por_imagen)]
    no_sellados, desc_sellados, _ = deduplicar.filtrar_exactos(candidatos_ids)
    ids_limpios = [c["id"] for c in no_sellados]

    estad = Counter()
    estad["imagenes_selladas_descartadas"] = len(desc_sellados)
    reg_priv = privacidad.RegistroDescartes()
    por_clase_img: dict[str, list[dict]] = defaultdict(list)

    for img_id in ids_limpios:
        meta = meta_imagenes.get(img_id)
        if not meta:
            estad["imagenes_sin_metadatos"] += 1
            continue
        if meta["License"] != LICENCIA_CC_BY_2:
            estad["imagenes_sin_cc_by_2"] += 1
            continue

        filas = cajas_por_imagen[img_id]
        cajas_sensibles = []
        for f in filas:
            m = f["LabelName"]
            if m in mids_sensibles:
                caja_s = privacidad.desde_openimages(
                    float(f["XMin"]), float(f["XMax"]), float(f["YMin"]), float(f["YMax"])
                )
                if privacidad.caja_valida(caja_s):
                    tipo = "matricula" if m in mids_matricula else "persona"
                    cajas_sensibles.append(privacidad.CajaSensible(caja_s, tipo=tipo))

        recortes_ok = []
        clases_en_img = set()
        for f in filas:
            m = f["LabelName"]
            if m not in mid_a_clase:
                continue
            if f.get("Confidence") != "1" or f.get("IsGroupOf") == "1" or f.get("IsDepiction") == "1":
                estad["recortes_grupo_o_dibujo"] += 1
                continue
            caja = privacidad.desde_openimages(
                float(f["XMin"]), float(f["XMax"]), float(f["YMin"]), float(f["YMax"])
            )
            if min(caja[2], caja[3]) < LADO_MIN or caja[2] * caja[3] < AREA_MIN:
                estad["recortes_pequenos"] += 1
                continue
            clase_tax = mid_a_clase[m]
            res_priv = privacidad.evaluar_recorte(caja, cajas_sensibles, clase=clase_tax, registro=reg_priv)
            if res_priv["descartada"]:
                continue
            recortes_ok.append(
                {
                    "clase": clase_tax,
                    "mid_oi": m,
                    "caja": [round(x, 6) for x in caja],
                    "privacidad": res_priv,
                }
            )
            clases_en_img.add(clase_tax)

        if not recortes_ok:
            continue

        entrada = {
            "conjunto": CONJUNTO,
            "id": img_id,
            "particion": particion,
            "licencia": "CC-BY-2.0",
            "licencia_url": meta["License"],
            "autor": meta["Author"],
            "url_origen": meta["OriginalLandingURL"],
            "rotacion": meta["Rotation"],
            "recortes": recortes_ok,
        }
        # Asigna la imagen al cubo de su clase principal (primera alfabéticamente) para muestreo equilibrado.
        clase_clave = sorted(clases_en_img)[0]
        por_clase_img[clase_clave].append(entrada)

    # Muestreo determinista en rondas por clase hasta alcanzar 'limite'.
    rng = np.random.default_rng(semilla)
    colas = {}
    for cl in sorted(por_clase_img):
        lista = sorted(por_clase_img[cl], key=lambda x: x["id"])
        perm = rng.permutation(len(lista)).tolist()
        colas[cl] = [lista[i] for i in perm]

    elegidas: list[dict] = []
    clases_ordenadas = sorted(colas)
    while len(elegidas) < limite and clases_ordenadas:
        siguientes = []
        for cl in clases_ordenadas:
            if len(elegidas) >= limite:
                break
            if colas[cl]:
                elegidas.append(colas[cl].pop(0))
            if colas[cl]:
                siguientes.append(cl)
        clases_ordenadas = siguientes

    elegidas.sort(key=lambda x: x["id"])
    return elegidas, {
        "estadisticas_filtrado": dict(sorted(estad.items())),
        "privacidad": reg_priv.resumen(),
        "clases_candidatas": len(por_clase_img),
    }


def _descargar_una_imagen(entrada: dict, dir_img: Path) -> dict | None:
    particion = entrada["particion"]
    img_id = entrada["id"]
    rel = f"{particion}/{img_id}.jpg"
    destino = dir_img / rel
    destino.parent.mkdir(parents=True, exist_ok=True)
    url_s3 = f"https://open-images-dataset.s3.amazonaws.com/{particion}/{img_id}.jpg"

    if not destino.is_file():
        parcial = destino.with_suffix(".jpg.part")
        for intento in range(3):
            try:
                req = urllib.request.Request(url_s3, headers={"User-Agent": "AXIOM3-DataFactory/1.0"})
                with urllib.request.urlopen(req, timeout=30) as resp:
                    parcial.write_bytes(resp.read())
                os.replace(parcial, destino)
                break
            except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError):
                parcial.unlink(missing_ok=True)
                if intento == 2:
                    return None
                time.sleep(1.0 * (intento + 1))

    try:
        with Image.open(destino) as im:
            im.load()
            ancho, alto = im.size
            dhash = deduplicar.dhash64_hex(im)
    except Exception:
        destino.unlink(missing_ok=True)
        return None

    return {
        **entrada,
        "ruta": rel,
        "sha256": axiom3.sha256_archivo(destino),
        "dhash64": dhash,
        "bytes": destino.stat().st_size,
        "ancho": ancho,
        "alto": alto,
        "url_descarga": url_s3,
    }


def ejecutar(
    salida: Path,
    dir_meta: Path,
    dir_imagenes: Path,
    *,
    particion: str = "train",
    limite: int = 100,
    semilla: int = SEMILLA_DEFECTO,
    bytes_prefijo_cajas: int = 16 * 1024 * 1024,
    publicar_manifiesto: bool = False,
) -> dict:
    exigir_condiciones_openimages(particion, limite)
    mapeo = json.loads((CARPETA / "taxonomia.json").read_text(encoding="utf-8"))

    descargar_archivo(
        URLS_OFICIALES["clases"],
        dir_meta / "oidv7-class-descriptions-boxable.csv",
        sha_esperado=SHA256_OFICIALES["oidv7-class-descriptions-boxable.csv"],
    )
    ruta_jer = descargar_archivo(
        URLS_OFICIALES["jerarquia"],
        dir_meta / "bbox_labels_600_hierarchy.json",
        sha_esperado=SHA256_OFICIALES["bbox_labels_600_hierarchy.json"],
    )
    jerarquia = json.loads(ruta_jer.read_text(encoding="utf-8"))

    ruta_cajas = descargar_archivo(
        URLS_OFICIALES[f"{particion}_cajas"],
        dir_meta / f"{particion}-annotations-bbox-prefijo.csv",
        max_bytes=bytes_prefijo_cajas if particion == "train" else None,
    )
    cajas_por_img = leer_cajas_prefijo(ruta_cajas, truncado=(particion == "train"))

    ruta_imgs = descargar_archivo(
        URLS_OFICIALES[f"{particion}_imagenes"],
        dir_meta / f"{particion}-images-with-rotation.csv",
    )
    meta_imgs = cargar_metadatos_imagenes(ruta_imgs, set(cajas_por_img), particion)

    elegidas, info_sel = seleccionar_candidatos(
        cajas_por_img,
        meta_imgs,
        mapeo,
        jerarquia,
        particion=particion,
        limite=limite,
        semilla=semilla,
    )

    descargadas: list[dict] = []
    fallidas = 0
    with ThreadPoolExecutor(max_workers=8) as pool:
        for res in pool.map(lambda e: _descargar_una_imagen(e, dir_imagenes), elegidas):
            if res is None:
                fallidas += 1
            else:
                descargadas.append(res)

    descargadas.sort(key=lambda x: x["id"])
    fugas = sellado.fugas(descargadas)
    if fugas:
        raise ValueError(f"Fugas selladas detectadas en Open Images: {fugas[:5]}")

    salida.mkdir(parents=True, exist_ok=True)
    man_ruta = salida / "manifiesto.jsonl"
    man_texto = "".join(json.dumps(f, ensure_ascii=False) + "\n" for f in descargadas)
    man_ruta.write_text(man_texto, encoding="utf-8")

    clases_cubiertas = sorted({r["clase"] for f in descargadas for r in f["recortes"]})
    total_recortes = sum(len(f["recortes"]) for f in descargadas)
    total_bytes = sum(f["bytes"] for f in descargadas)

    resumen = {
        "conjunto": CONJUNTO,
        "particion": particion,
        "semilla": semilla,
        "limite_solicitado": limite,
        "imagenes_descargadas": len(descargadas),
        "imagenes_no_disponibles": fallidas,
        "recortes_aceptados": total_recortes,
        "clases_cubiertas": len(clases_cubiertas),
        "bytes_imagenes": total_bytes,
        "fugas_sellados": len(fugas),
        "manifiesto_sha256": axiom3.sha256_archivo(man_ruta),
        **info_sel,
    }
    resumen_texto = json.dumps(resumen, ensure_ascii=False, indent=2) + "\n"
    (salida / "resumen.json").write_text(resumen_texto, encoding="utf-8")

    if publicar_manifiesto:
        (CARPETA / "manifiesto-humo-f0.jsonl").write_text(man_texto, encoding="utf-8")
        (CARPETA / "resumen-humo-f0.json").write_text(resumen_texto, encoding="utf-8")

    return resumen


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--particion", default="train", help="Partición autorizada: train o validation (nunca test)")
    ap.add_argument("--limite", type=int, default=100, help="Número máximo de imágenes (<= 200 en F0)")
    ap.add_argument("--semilla", type=int, default=SEMILLA_DEFECTO)
    ap.add_argument("--bytes-prefijo-cajas", type=int, default=16 * 1024 * 1024)
    ap.add_argument("--salida", type=Path, default=RAIZ / "fabrica" / "datos" / "salida" / "openimages-humo")
    ap.add_argument("--metadatos", type=Path, default=RAIZ / "fabrica" / "datos" / "local" / "openimages-v7" / "meta")
    ap.add_argument("--imagenes", type=Path, default=RAIZ / "fabrica" / "datos" / "local" / "openimages-v7" / "imagenes")
    ap.add_argument("--publicar-manifiesto", action="store_true")
    args = ap.parse_args()
    res = ejecutar(
        args.salida.resolve(),
        args.metadatos.resolve(),
        args.imagenes.resolve(),
        particion=args.particion,
        limite=args.limite,
        semilla=args.semilla,
        bytes_prefijo_cajas=args.bytes_prefijo_cajas,
        publicar_manifiesto=args.publicar_manifiesto,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
