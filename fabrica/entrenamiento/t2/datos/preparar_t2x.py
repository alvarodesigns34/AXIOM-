"""Cuenta y selecciona candidatos de los metadatos oficiales de Open Images para T2-X."""

import argparse
import csv
import gzip
import json
import re
import sys
from collections import Counter, defaultdict
from itertools import groupby
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[4]
FABRICA = RAIZ / "fabrica"
for carpeta in (
    "comun", "datos", "datos/openimages-v7", "datos/t1d-desconocidos", "evaluacion",
    "entrenamiento/laboratorio", "entrenamiento/plantilla",
):
    sys.path.insert(0, str(FABRICA / carpeta))

import axiom3
import descargar as oi
import fila_f1
import particiones_f1 as part
import preparar_desconocidos_t1d as t1d
import privacidad
from receta import LOCAL, entorno, escribir_json, exigir_ruta, leer_json

ROLES = ("entrenamiento", "calibracion", "busqueda", "desarrollo_final")
FILA_F1 = dict(zip(ROLES, ("entrenamiento", "calibracion", "piloto_maestros", "desarrollo"), strict=True))
MINIMOS = {r: 150 if r == "entrenamiento" else 25 for r in ROLES}
LIMITES = {r: 1000 if r == "entrenamiento" else 60 for r in ROLES}
POR_AUTOR = {r: 3 if r == "entrenamiento" else 1 for r in ROLES}
TOPE_MID = {r: 50 if r == "entrenamiento" else 25 for r in ROLES}
DEBILES = {"silla", "mesa", "plato", "cuenco", "jarron", "libro", "taza", "televisor", "monitor"}
META = LOCAL / "t2x" / "meta"
DESTINO = LOCAL / "t2x" / "seleccion-final"
MAPA = FABRICA / "datos/openimages-v7/taxonomia.json"
METADATOS = {
    "clases.csv": 12064,
    "jerarquia.json": 86291,
    "train-imagenes.csv": 638407721,
    "train-cajas.csv": 2258447590,
    "validation-imagenes.csv": 15245485,
    "validation-cajas.csv": 25105048,
}
ARCHIVOS_VISTOS = (
    "evaluacion/registro-t1/manifiesto.jsonl",
    "evaluacion/registro-t1b/manifiesto.jsonl",
    "evaluacion/registro-t1d/manifiesto.jsonl",
    "datos/t1b-negativos/manifiesto-t1b-negativos.jsonl",
    "datos/t1d-desconocidos/manifiesto-t1d-desconocidos.jsonl",
    "datos/openimages-v7/manifiesto-lote-f1-d1.jsonl",
    "datos/openimages-v7/manifiesto-t1-36clases.jsonl",
    "datos/openimages-v7/manifiesto-v2-piloto-cal.jsonl",
    "datos/openimages-v7/piloto-f1-200-manifiesto.jsonl",
)


def exigir_autorizacion():
    coord = RAIZ / "coordinacion"
    presupuesto = leer_json(coord / "presupuesto.json")
    fase = presupuesto["fases"]["F2"]
    if presupuesto["fase_actual"] != "F2" or not fase["autorizada"]:
        raise PermissionError("T2-X requiere F2 autorizada")
    hitos = {h["id"]: h for h in leer_json(coord / "hitos.json")["hitos"]}
    hito = hitos["F2-T2V"]
    encargo = "coordinacion/solicitudes/claude-20261205-encargo-codex-t2x.md"
    if (encargo not in hito["criterios"] or not hito.get("autorizacion")
            or any(hitos[d]["estado"] != "integrada" for d in hito["depende_de"])):
        raise PermissionError("T2-X requiere su encargo y dependencias integradas")
    ampliaciones = fase["autorizacion_condicionada"]["ampliaciones"]
    if not any(a.get("solicitud") == encargo for a in ampliaciones):
        raise PermissionError("Falta la ampliación de presupuesto de T2-X")
    axiom3.exigir_uso(oi.CONJUNTO, "evaluacion")
    oi.exigir_condiciones_openimages("train", 1)
    if presupuesto["economico"]["usd_autorizados_axiom3"] != 0:
        raise PermissionError("Esta receta requiere presupuesto de cero USD")
    return int(fase["max_datos_gb"] * 10**9)


def filas_json(ruta):
    with ruta.open(encoding="utf-8") as flujo:
        for linea in flujo:
            if linea.strip():
                yield json.loads(linea)


def rol_t2x(cubeta, fuente):
    if cubeta < 550:
        return "entrenamiento" if fuente == "train" else "sin_uso"
    if cubeta < 680:
        return "calibracion"
    if cubeta < 810:
        return "busqueda"
    return "desarrollo_final"


def historico():
    imagenes, dhashes, originales = set(), set(), set()
    for relativo in ARCHIVOS_VISTOS:
        for fila in filas_json(FABRICA / relativo):
            imagen = fila.get("imagen")
            if imagen:
                imagenes.add(imagen)
            if fila.get("dhash"):
                dhashes.add(fila["dhash"])
            if fila.get("sha256_original"):
                originales.add(fila["sha256_original"])
    return imagenes, dhashes, originales


def leer_imagenes(ruta, fuente, excluidos, imagenes_vistas):
    salida = {}
    with ruta.open(encoding="utf-8", newline="") as flujo:
        for f in csv.DictReader(flujo):
            imagen = f["ImageID"].strip().lower()
            perfil, autor, pagina = (f[k].strip() for k in ("AuthorProfileURL", "Author", "OriginalLandingURL"))
            if (not re.fullmatch(r"[a-f0-9]{16}", imagen) or f["Subset"] != fuente
                    or not (perfil and autor and pagina) or f["License"].strip() != fila_f1.LICENCIA_OI
                    or not oi.rotacion_verificada_cero(f["Rotation"])):
                continue
            grupo = part.resumen(part.clave_autor(imagen, perfil))
            if grupo in excluidos:
                continue
            cubeta = part.cubeta_de_resumen(grupo)
            rol = rol_t2x(cubeta, fuente)
            if rol == "sin_uso":
                continue
            if rol == "desarrollo_final" and imagen in imagenes_vistas:
                continue
            tam = f["OriginalSize"].strip()
            salida[imagen] = (rol, grupo, cubeta, perfil, autor, pagina, f["Title"].strip(),
                              int(tam) if tam.isdigit() else None, f["OriginalMD5"].strip())
    return salida


def geometria(f):
    try:
        xmin, xmax, ymin, ymax = (float(f[k]) for k in ("XMin", "XMax", "YMin", "YMax"))
    except ValueError:
        return None
    if 0 <= xmin < xmax <= 1 and 0 <= ymin < ymax <= 1:
        return xmin, ymin, xmax - xmin, ymax - ymin
    return None


def cajas_validas(filas, mapeo, desconocidas, sensible, descartes):
    objetos, sensibles = [], []
    for f in filas:
        mid = f["LabelName"]
        if mid in sensible:
            caja = geometria(f)
            if caja is None:
                descartes["imagen_con_caja_sensible_invalida"] += 1
                return {}
            sensibles.append(privacidad.CajaSensible(caja, tipo=sensible[mid]))
        elif mid in mapeo or mid in desconocidas:
            if (f["Source"], f["Confidence"], f["IsGroupOf"], f["IsDepiction"]) != ("xclick", "1", "0", "0"):
                continue
            caja = geometria(f)
            if caja is not None and min(caja[2:]) >= oi.LADO_MIN and caja[2] * caja[3] >= oi.AREA_MIN:
                objetos.append((mapeo.get(mid, mid), mid, caja))
    mejores = {}
    for clase, mid, caja in objetos:
        # La privacidad se comprueba sobre la caja original y la redondeada del contrato.
        xyxy = fila_f1.caja_desde_xywh(caja)
        xmin, xmax, ymin, ymax = xyxy
        ajustada = (xmin, ymin, xmax - xmin, ymax - ymin)
        efectiva = privacidad.evaluar_recorte(ajustada, sensibles)
        original = privacidad.evaluar_recorte(caja, sensibles)
        if original["descartada"] or efectiva["descartada"]:
            descartes["recorte_privacidad"] += 1
            continue
        area = caja[2] * caja[3]
        if clase not in mejores or area > mejores[clase][0]:
            mejores[clase] = (area, mid, xyxy, max(original["solape_persona"], efectiva["solape_persona"]))
    return mejores


def leer_cajas(ruta, imagenes, mapeo, desconocidas, sensible, descartes):
    pools = defaultdict(list)
    vistas = set()
    with ruta.open(encoding="utf-8", newline="") as flujo:
        for imagen, filas in groupby(csv.DictReader(flujo), key=lambda f: f["ImageID"]):
            if imagen not in imagenes:
                continue
            if imagen in vistas:
                raise ValueError(f"{ruta.name}: las cajas de una imagen no están agrupadas")
            vistas.add(imagen)
            rol, grupo, *_ = imagenes[imagen]
            for clase, (_, mid, caja, solape) in cajas_validas(filas, mapeo, desconocidas, sensible, descartes).items():
                pools[rol, clase].append((imagen, grupo, mid, caja, solape))
    return pools


def seleccionar_pool(piscina, limite_autor, reserva):
    por_autor = Counter(f[1] for f in piscina)
    disponibles = sum(min(n, limite_autor) for n in por_autor.values())
    cola, elegidos = [], Counter()
    for fila in sorted(piscina, key=lambda x: part.orden(x[0])):
        grupo = fila[1]
        if elegidos[grupo] < limite_autor * 2:
            cola.append(fila)
            elegidos[grupo] += 1
            if len(cola) == reserva:
                break
    return disponibles, cola


def familias_desconocidas(por_rol_mid, mids):
    roles_familia = {"ajuste": ROLES[:2], "busqueda": ("busqueda",), "desarrollo_final": ("desarrollo_final",)}
    familias = {f: [] for f in roles_familia}
    disponibles = {
        mid: {f: sum(por_rol_mid.get((r, mid), 0) for r in rs) for f, rs in roles_familia.items()}
        for mid in sorted(mids)
    }
    for mid, soportes in sorted(disponibles.items(), key=lambda par: sum(v > 0 for v in par[1].values())):
        if max(soportes.values()) == 0:
            continue
        candidata = min((f for f, n in soportes.items() if n),
                        key=lambda f: (len(familias[f]), -soportes[f], f))
        familias[candidata].append(mid)
    return familias


def cargar_taxonomias(meta):
    clases = {c["id"] for c in axiom3.clases_activas()}
    tax = leer_json(MAPA)
    jerarquia = leer_json(meta / "jerarquia.json")
    with (meta / "clases.csv").open(newline="", encoding="utf-8") as f:
        mids = {mid for mid, _ in csv.reader(f)}
    especiales = {"Human face": "rostro", "Human head": "cabeza", "Vehicle registration plate": "matricula"}
    sensible = {}
    for nombre, raiz in tax["sensibles"]["mids"].items():
        if nombre not in especiales:
            sensible.update({mid: "persona" for mid in oi.expandir_subarbol(jerarquia, {raiz})})
    for nombre, tipo in especiales.items():
        sensible.update({mid: tipo for mid in oi.expandir_subarbol(jerarquia, {tax["sensibles"]["mids"][nombre]})})
    mapeo = {e["mid"]: clase for clase, items in tax["clases_detalle"].items() if clase in clases
             for e in items if e["mid"] not in sensible}
    desconocidas, origen = t1d.calcular_mids_elegibles(jerarquia, tax, mids)
    return clases, mapeo, desconocidas, sensible, origen


def verificar_metadatos(meta):
    huellas = {}
    for nombre, bytes_esperados in METADATOS.items():
        ruta = meta / nombre
        if ruta.stat().st_size != bytes_esperados:
            raise ValueError(f"Tamaño inesperado en {nombre}")
        huellas[nombre] = {"sha256": axiom3.sha256_archivo(ruta), "bytes": ruta.stat().st_size}
    for nombre, oficial in (("clases.csv", "oidv7-class-descriptions-boxable.csv"),
                            ("jerarquia.json", "bbox_labels_600_hierarchy.json")):
        if huellas[nombre]["sha256"] != oi.SHA256_OFICIALES[oficial]:
            raise ValueError(f"SHA-256 inesperado en {nombre}")
    return huellas


def preparar(meta, destino):
    exigir_autorizacion()
    huellas = verificar_metadatos(meta)
    clases, mapeo, desconocidas, sensible, origen = cargar_taxonomias(meta)
    imagenes_vistas, _, _ = historico()
    excluidos = part.autores_s2()
    disponibles = defaultdict(int)
    reservas = {}
    descartes = Counter()
    destino.mkdir(parents=True, exist_ok=True)
    todas_imagenes = {}
    todos_pools = defaultdict(list)
    for fuente in ("validation", "train"):
        metadatos = leer_imagenes(meta / f"{fuente}-imagenes.csv", fuente, excluidos, imagenes_vistas)
        print(f"{fuente}: {len(metadatos)} imágenes con metadatos admisibles", flush=True)
        if todas_imagenes.keys() & metadatos.keys():
            raise ValueError("Los metadatos oficiales reutilizan un ImageID en dos fuentes")
        pools = leer_cajas(meta / f"{fuente}-cajas.csv", metadatos, mapeo, desconocidas, sensible, descartes)
        todas_imagenes.update((i, (fuente, m)) for i, m in metadatos.items())
        for clave, pool in pools.items():
            todos_pools[clave].extend(pool)
        del pools, metadatos
        print(f"{fuente}: cajas evaluadas con el filtro oficial", flush=True)
    while todos_pools:
        (rol, clase), pool = todos_pools.popitem()
        limite = LIMITES[rol] if clase in clases else TOPE_MID[rol]
        cantidad, cola = seleccionar_pool(pool, POR_AUTOR[rol], 3 * limite)
        disponibles[rol, clase] = cantidad
        reservas[rol, clase] = [
            (imagen, mid, caja, solape, *todas_imagenes[imagen]) for imagen, _, mid, caja, solape in cola
        ]
    por_clase = {c: {r: disponibles[r, c] for r in ROLES} for c in sorted(clases)}
    vocabulario = [c for c, ns in por_clase.items() if all(ns[r] >= MINIMOS[r] for r in ROLES)]
    familias = familias_desconocidas(disponibles, desconocidas)
    temporal = destino / "cola.jsonl.gz.tmp"
    with gzip.open(temporal, "wt", encoding="utf-8") as flujo:
        for (rol, clase), cola in sorted(reservas.items()):
            familia = "ajuste" if rol in ROLES[:2] else rol
            if clase not in clases and clase not in familias[familia]:
                continue
            for imagen, mid, caja, solape, fuente, metadato in cola:
                flujo.write(json.dumps([rol, clase, imagen, mid, caja, solape, fuente, metadato],
                                       ensure_ascii=False, separators=(",", ":")) + "\n")
    cola = destino / "cola.jsonl.gz"
    temporal.replace(cola)
    informe = {
        "formato": "axiom-codex-t2x-disponibilidad-v1",
        "metadatos": huellas,
        "entorno": entorno(("pillow",), ()),
        "por_clase": por_clase,
        "vocabulario": vocabulario,
        "conocidas_fuera_vocabulario": [c for c, ns in por_clase.items() if c not in vocabulario and any(ns.values())],
        "minimos": MINIMOS,
        "limites": LIMITES,
        "por_autor": POR_AUTOR,
        "desconocidos": familias,
        "resumen_jerarquia": origen,
        "descartes": dict(descartes),
        "cola_sha256": axiom3.sha256_archivo(cola),
    }
    escribir_json(destino / "disponibilidad.json", informe)
    print(f"{len(vocabulario)} clases alcanzan los mínimos en los metadatos", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--meta", type=Path, default=META)
    p.add_argument("--salida", type=Path, default=DESTINO)
    a = p.parse_args()
    preparar(exigir_ruta(a.meta, LOCAL), exigir_ruta(a.salida, LOCAL))
