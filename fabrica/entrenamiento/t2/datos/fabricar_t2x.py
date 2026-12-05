"""Reconstruye los recortes de T2-X y audita cuatro manifiestos, sin huellas privadas."""

import argparse
import gzip
import hashlib
import io
import json
import re
import sqlite3
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from itertools import islice
from pathlib import Path
from unittest.mock import patch

from PIL import Image, UnidentifiedImageError

from preparar_t2x import (
    DEBILES, DESTINO, FILA_F1, LIMITES, LOCAL, MINIMOS, POR_AUTOR, ROLES, TOPE_MID, exigir_autorizacion,
    exigir_ruta, fila_f1, historico, oi, part, rol_t2x, t1d,
)
import auditar_f1
import axiom3
import huellas
from receta import escribir_json, leer_json
from reconstruir_recortes import reintentar
from red_segura import Cliente, RedNoAutorizada

HOST = "open-images-dataset.s3.amazonaws.com"
DESCONOCIDO = "desconocido"
TOPE_DESCONOCIDOS = {r: 7500 if r == "entrenamiento" else 4000 for r in ROLES}
INVERSA = {rol_f1: rol for rol, rol_f1 in FILA_F1.items()}


def rol_fila_t2x(cubeta, subset):
    return FILA_F1.get(rol_t2x(cubeta, subset), "sin_uso")


def auditar(filas, familias, excluidos, historial):
    """Reutiliza K3 con el reparto y topes explícitos del encargo, más sus comprobaciones propias."""
    limites = {FILA_F1[r]: {"por_clase": LIMITES[r], "por_autor_y_clase": POR_AUTOR[r]} for r in ROLES}
    topes_mid = {FILA_F1[r]: TOPE_MID[r] for r in ROLES}
    topes_desc = {FILA_F1[r]: TOPE_DESCONOCIDOS[r] for r in ROLES}
    with (patch.object(part, "rol_de_cubeta", rol_fila_t2x),
          patch.object(part, "LIMITES", limites),
          patch.object(auditar_f1, "MAX_POR_DESCONOCIDA", topes_mid),
          patch.object(auditar_f1, "MAX_DESCONOCIDOS_ROL", topes_desc)):
        informe = auditar_f1.auditar(filas, excluidos=excluidos, con_huellas=False)
    familia_mid = {mid: familia for familia, mids in familias.items() for mid in mids}
    if len(familia_mid) != sum(map(len, familias.values())):
        raise ValueError("Las familias de desconocidos se solapan")
    errores = Counter()
    imagenes_vistas, dhashes_vistos, originales_vistos = historial
    for f in filas:
        rol = INVERSA[f["particion"]]
        if rol == "desarrollo_final" and (f["imagen"] in imagenes_vistas or f["dhash"] in dhashes_vistos
                                         or f.get("sha256_original") in originales_vistos):
            errores["final_presente_en_el_historico"] += 1
        if rol == "entrenamiento" and f["conjunto"] == "openimages-v7" and f["fuente"] != "openimages-v7-train":
            errores["entrenamiento_fuera_de_train"] += 1
        if f["clase"] == DESCONOCIDO:
            esperada = "ajuste" if rol in ROLES[:2] else rol
            if familia_mid.get(f["clase_origen"]) != esperada:
                errores["desconocido_fuera_de_su_familia"] += 1
    informe["comprobaciones_t2x"] = {"filas_incorrectas": dict(errores), "roles_fila_f1": FILA_F1,
                                     "limites": limites, "topes_desconocidos": topes_desc,
                                     "topes_por_mid_desconocido": topes_mid}
    informe["ok"] = informe["ok"] and not errores
    return informe


def cargar_cola(ruta):
    por_imagen = defaultdict(list)
    with gzip.open(ruta, "rt", encoding="utf-8") as flujo:
        for linea in flujo:
            rol, clave, imagen, mid, caja, solape, fuente, meta = json.loads(linea)
            if not re.fullmatch(r"[a-f0-9]{16}", imagen) or fuente not in ("train", "validation"):
                raise ValueError("ImageID o partición fuera de la receta")
            clase = DESCONOCIDO if clave == mid else clave
            por_imagen[imagen].append((rol, clase, mid, caja, solape, fuente, meta))
    prioridad = {r: i for i, r in enumerate(reversed(ROLES))}
    return sorted(por_imagen.items(), key=lambda par: (
        prioridad[par[1][0][0]], not any(c[1] in DEBILES for c in par[1]),
        all(c[1] == DESCONOCIDO for c in par[1]), part.orden(par[0]),
    ))


def fabricar_imagen(cliente, imagen, candidatos):
    rol, _, _, _, _, fuente, meta = candidatos[0]
    _, grupo, cubeta, perfil, autor, pagina, titulo, tam, md5 = meta
    try:
        datos = reintentar(lambda: cliente.obtener(f"https://{HOST}/{fuente}/{imagen}.jpg"))
    except RedNoAutorizada as e:
        if str(e).startswith(("HTTP 404 ", "HTTP 410 ")):
            return [], None, "original_ausente"
        raise
    valido, _, _ = oi.verificar_original_md5(datos, md5, tam)
    if not valido:
        return [], None, "original_md5_distinto"
    original_sha = hashlib.sha256(datos).hexdigest()
    filas = []
    try:
        with Image.open(io.BytesIO(datos)) as im:
            imagen_dhash = huellas.a_hex(huellas.dhash(im))
            for n, (rol_i, clase, mid, caja, solape, fuente_i, meta_i) in enumerate(candidatos):
                if (rol_i, fuente_i, meta_i) != (rol, fuente, meta):
                    raise ValueError("La misma imagen presenta metadatos incompatibles")
                png, _, _ = t1d.recortar_y_codificar_png_oficial(
                    im, {"caja": caja, "particiones_version": part.VERSION},
                )
                if png is None:
                    continue
                filas.append({
                    "conjunto": "openimages-v7", "id": f"{imagen}#{n}",
                    "fuente": f"openimages-v7-{fuente}", "particion": FILA_F1[rol],
                    "particiones_version": part.VERSION, "grupo": f"autor:{grupo}",
                    "cubeta": cubeta, "instancia_fisica": f"oi:{imagen}", "imagen": imagen,
                    "clase": clase, "clase_origen": mid, "caja": caja, "dhash": imagen_dhash,
                    "sha256": hashlib.sha256(png).hexdigest(), "sha256_original": original_sha,
                    "licencia": fila_f1.LICENCIA_OI, "origen_etiqueta": "humana-xclick",
                    "privacidad": {"apta": True, "metodo": "A5", "solape_persona": solape,
                                   "interseccion_sensible": 0},
                    "atribucion": f"atribuciones-{rol}-{imagen[0]}.jsonl.gz",
                })
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        return [], None, "original_ilegible"
    atribucion = fila_f1.atribucion(image_id=imagen, author=autor, author_profile_url=perfil,
                                    original_landing_url=pagina, titulo=titulo)
    atribucion["cambios"] = "Recorte de una caja anotada, convertido a RGB y guardado como PNG sin perfil ICC."
    return filas, atribucion, None if filas else "recortes_menores_8px"


class Seleccion:
    def __init__(self, core50=(), fuera=(), historial=None):
        self.fuera = set(fuera)
        self.clases = Counter(("entrenamiento", f["clase"]) for f in core50)
        self.autores = Counter()
        self.mids = Counter()
        self.vistas = set()
        self.huella_rol = {f["dhash"]: "entrenamiento" for f in core50}
        self.sha = {f["sha256"] for f in core50}
        self.historial = historial or (set(), set(), set())

    def admite(self, rol, clase, mid, grupo, imagen):
        maximo = TOPE_DESCONOCIDOS[rol] if clase == DESCONOCIDO else LIMITES[rol]
        if rol == "entrenamiento" and clase in self.fuera:
            maximo = MINIMOS[rol]
        return (self.clases[rol, clase] < maximo
                and self.autores[rol, clase, grupo] < POR_AUTOR[rol]
                and (rol, clase, imagen) not in self.vistas
                and (clase != DESCONOCIDO or self.mids[rol, mid] < TOPE_MID[rol]))

    def aceptar(self, fila):
        rol, clase = INVERSA[fila["particion"]], fila["clase"]
        mid, imagen = fila["clase_origen"], fila["imagen"]
        grupo = fila["grupo"].removeprefix("autor:")
        if not self.admite(rol, clase, mid, grupo, imagen):
            return False
        vistas, dhashes, originales = self.historial
        if rol == "desarrollo_final" and (imagen in vistas or fila["dhash"] in dhashes
                                         or fila["sha256_original"] in originales):
            return False
        if self.huella_rol.get(fila["dhash"], rol) != rol or fila["sha256"] in self.sha:
            return False
        self.clases[rol, clase] += 1
        self.autores[rol, clase, grupo] += 1
        self.vistas.add((rol, clase, imagen))
        self.huella_rol[fila["dhash"]] = rol
        self.sha.add(fila["sha256"])
        if clase == DESCONOCIDO:
            self.mids[rol, mid] += 1
        return True


def jsonl(ruta, filas):
    temporal = ruta.with_suffix(".tmp")
    with temporal.open("wb") as bruto, gzip.GzipFile(filename="", fileobj=bruto, mode="wb", mtime=0) as datos:
        with io.TextIOWrapper(datos, encoding="utf-8", newline="\n") as f:
            for fila in filas:
                f.write(json.dumps(fila, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n")
    temporal.replace(ruta)
    return {"filas": len(filas), "bytes": ruta.stat().st_size, "sha256": axiom3.sha256_archivo(ruta)}


def generar_informes(destino, seleccion, disponibilidad, resultados, bytes_red, core50, bytes_core50):
    todas = [*core50, *(f for filas, _ in resultados for f in filas)]
    historial = seleccion.historial
    excluidos = part.autores_s2()
    familias = disponibilidad["desconocidos"]
    auditorias = {"combinada": auditar(todas, familias, excluidos, historial)}
    archivos = {}
    atribuciones = {a["imagen"]: a for _, a in resultados if a}
    if len(atribuciones) != sum(bool(a) for _, a in resultados):
        raise ValueError("Hay atribuciones duplicadas")
    for rol, particion in FILA_F1.items():
        filas = sorted((f for f in todas if f["particion"] == particion), key=lambda f: f["id"])
        auditorias[rol] = auditar(filas, familias, excluidos, historial)
        nombre = f"manifiesto-{rol}"
        for i in range(0, len(filas), 12000):
            ruta = destino / f"{nombre}-{i // 12000 + 1:02d}.jsonl.gz"
            archivos[ruta.name] = jsonl(ruta, filas[i:i + 12000])
        por_archivo = defaultdict(set)
        for fila in filas:
            if fila["conjunto"] == "openimages-v7":
                por_archivo[fila["atribucion"]].add(fila["imagen"])
        for nombre_atrib, imagenes in sorted(por_archivo.items()):
            archivos[nombre_atrib] = jsonl(destino / nombre_atrib, [atribuciones[i] for i in sorted(imagenes)])
    escribir_json(destino / "auditorias.json", auditorias)
    if not all(a["ok"] for a in auditorias.values()):
        raise ValueError("K3 público rechazó los manifiestos")
    por_clase = {c: {r: seleccion.clases[r, c] for r in ROLES} for c in disponibilidad["por_clase"]}
    vocabulario = [c for c in disponibilidad["vocabulario"] if all(por_clase[c][r] >= MINIMOS[r] for r in ROLES)]
    if not vocabulario:
        raise ValueError("El lote realizado no contiene clases que alcancen los mínimos")
    escribir_json(destino / "entrega.json", {
        "vocabulario": vocabulario,
        "totales": {r: sum(n for (p, _), n in seleccion.clases.items() if p == r) for r in ROLES},
        "por_clase": por_clase,
        "desconocidos": {r: seleccion.clases[r, DESCONOCIDO] for r in ROLES},
        "mids_por_rol": {r: len([m for (p, m) in seleccion.mids if p == r]) for r in ROLES},
        "archivos": archivos,
        "bytes_imagenes_recibidos": bytes_red,
        "filas_core50": len(core50),
        "bytes_core50_recibidos": bytes_core50,
        "recortes_conservados": "SHA-256 de los PNG producidos en memoria, regenerables desde los originales",
    })


def fabricar(origen, destino, trabajadores):
    limite = exigir_autorizacion()
    disponibilidad = leer_json(origen / "disponibilidad.json")
    ruta_cola = origen / "cola.jsonl.gz"
    digest = axiom3.sha256_archivo(ruta_cola)
    if disponibilidad["cola_sha256"] != digest or not disponibilidad["vocabulario"]:
        raise ValueError("La cola de disponibilidad no está verificada o carece de vocabulario")
    cola = cargar_cola(ruta_cola)
    destino.mkdir(parents=True, exist_ok=True)
    ruta_estado = destino / "progreso.sqlite3"
    ruta_core50 = LOCAL / "t2x" / "core50" / "recuperacion.json"
    recuperacion = leer_json(ruta_core50) if ruta_core50.is_file() else {"filas": [], "bytes_recibidos": 0}
    vocabulario = set(disponibilidad["vocabulario"])
    core50 = [f for f in recuperacion["filas"] if f["clase"] in vocabulario]
    for f in core50:
        ruta = exigir_ruta(ruta_core50.parent / f["id"], ruta_core50.parent)
        if axiom3.sha256_archivo(ruta) != f["sha256"]:
            raise ValueError("El fotograma CORe50 local difiere de su huella")
    identidad = hashlib.sha256((digest + json.dumps(core50, sort_keys=True)).encode()).hexdigest()
    seleccion = Seleccion(core50, disponibilidad["conocidas_fuera_vocabulario"], historico())
    with sqlite3.connect(ruta_estado) as estado:
        estado.execute("CREATE TABLE IF NOT EXISTS control (cola TEXT PRIMARY KEY, bytes INTEGER NOT NULL)")
        estado.execute("CREATE TABLE IF NOT EXISTS imagenes (imagen TEXT PRIMARY KEY, datos TEXT NOT NULL)")
        estado.execute("INSERT OR IGNORE INTO control VALUES (?, 0)", (identidad,))
        control = estado.execute("SELECT cola, bytes FROM control").fetchall()
        if len(control) != 1:
            raise ValueError("El destino ya está vinculado a otra cola")
        consumido = control[0][1]
        procesadas = set()
        descartes = Counter()
        for imagen, resultado in estado.execute("SELECT imagen, datos FROM imagenes ORDER BY rowid"):
            procesadas.add(imagen)
            filas, _, motivo = json.loads(resultado)
            if motivo:
                descartes[motivo] += 1
            for fila in filas:
                if not seleccion.aceptar(fila):
                    raise ValueError("El registro de reanudación incumple la política de selección")
        restante = (limite - consumido - recuperacion["bytes_recibidos"]
                    - sum(m["bytes"] for m in disponibilidad["metadatos"].values()))
        if restante <= 0:
            raise PermissionError("Presupuesto de bytes agotado")
        cliente = Cliente({HOST}, restante, oi.MAX_BYTES_POR_IMAGEN, tiempo=30)
        pendientes = iter((i, cs) for i, cs in cola if i not in procesadas)
        registrados = len(procesadas)
        try:
            with ThreadPoolExecutor(trabajadores) as ejecutor:
                while bloque := list(islice(pendientes, trabajadores * 2)):
                    tareas = [
                        (imagen, [c for c in cs if seleccion.admite(*c[:3], c[-1][1], imagen)])
                        for imagen, cs in bloque
                    ]
                    futuros = [(i, ejecutor.submit(fabricar_imagen, cliente, i, cs)) for i, cs in tareas if cs]
                    for imagen, futuro in futuros:
                        filas, atribucion, motivo = futuro.result()
                        aceptadas = [f for f in filas if seleccion.aceptar(f)]
                        if motivo:
                            descartes[motivo] += 1
                        resultado = (aceptadas, atribucion if aceptadas else None, motivo)
                        estado.execute("INSERT INTO imagenes VALUES (?, ?)", (imagen, json.dumps(resultado)))
                        registrados += 1
                    estado.execute("UPDATE control SET bytes = ?", (consumido + cliente.total,))
                    estado.commit()
                    if futuros and registrados % 500 < len(futuros):
                        print(f"{registrados} originales comprobados, {sum(seleccion.clases.values())} recortes",
                              flush=True)
        finally:
            estado.execute("UPDATE control SET bytes = ?", (consumido + cliente.total,))
            estado.commit()
            escribir_json(destino / "progreso.json", {
                "originales_procesados": registrados, "recortes": sum(seleccion.clases.values()),
                "descartes": dict(descartes), "bytes_imagenes_recibidos": consumido + cliente.total,
            })
        resultados = [(fs, a) for (d,) in estado.execute("SELECT datos FROM imagenes")
                      for fs, a, _ in (json.loads(d),) if fs]
        generar_informes(destino, seleccion, disponibilidad, resultados, consumido + cliente.total,
                         core50, recuperacion["bytes_recibidos"])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--seleccion", type=Path, default=DESTINO)
    p.add_argument("--salida", type=Path, default=LOCAL / "t2x" / "lote")
    p.add_argument("--trabajadores", type=int, default=16)
    a = p.parse_args()
    if not 1 <= a.trabajadores <= 24:
        p.error("Elige entre 1 y 24 conexiones simultáneas")
    fabricar(exigir_ruta(a.seleccion, LOCAL), exigir_ruta(a.salida, LOCAL), a.trabajadores)
