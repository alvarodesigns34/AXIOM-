"""Fabricación real a escala de Open Images V7 bajo particiones v2.0, contrato fila-f1/1 y segunda opinión EfficientDet-Lite0.

Cumple íntegramente `coordinacion/contratos/particiones-f1.json`, `coordinacion/contratos/fila-f1.schema.json`
y `coordinacion/solicitudes/claude-20261204-f1-decisiones-antigravity.md`:
- Usa la cola determinista generada con `fabrica/comun/particiones_f1.py` (`seleccion-v2-f1.jsonl`).
- Solo HTTPS sobre `hosts_d2.antigravity` (`https://open-images-dataset.s3.amazonaws.com`), sin redirecciones
  fuera de `hosts_d2`, con verificación `OriginalMD5` condicionada a `OriginalSize`.
- Contabilidad exacta de TODOS los bytes HTTP realmente recibidos (incluyendo reintentos, errores parciales y
  cuerpos descartados) con tope duro ligado a `coordinacion/presupuesto.json`.
- Privacidad real en dos etapas sobre la imagen original en memoria (CERO originales persistidos en disco,
  tampoco tras interrupción):
  1. Filtro primario A3.2/A5 (cajas humanas de Open Images ya verificadas en `disponibilidad_v2.py`).
  2. Segunda opinión no biométrica **EfficientDet-Lite0** (`public/models/detector.tflite`, SHA-256 verificado,
     clase `person` con puntuación >= 0,30 y solape >= 0,10 con el recorte).
- Guarda cada recorte aceptado como **PNG sin perfil ICC** de forma atómica (`.part` + `os.replace`) y calcula
  `sha256` del PNG sin ICC y `dhash` (`huellas.dhash`) del original en memoria.
- Reanudable por checkpoints atómicos (`estado_descarga_v2.json` + `resultados_v2.jsonl`) conservando las
  estadísticas acumuladas originales entre reanudaciones (nunca las sobreescribe con ceros de caché).
- Aplica los topes exactos de `particiones_f1.LIMITES` por `(rol, clase)` y deduplicación inter-roles por dHash
  (Hamming <= 6) con prioridad `desarrollo > piloto_maestros > calibracion > entrenamiento`.
- Emite manifiesto 100 % conforme a `fila-f1/1` (sin campos extra), `atribuciones.jsonl` CC-BY-2.0,
  `candidatos-k5.jsonl` (solo `id`, `sha256`, `dhash`) y resumen de ejecución con evidencia de privacidad.
"""
from __future__ import annotations

import argparse
import hashlib
import http.client
import io
import json
import os
import resource
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image

CARPETA = Path(__file__).resolve().parent
RAIZ = CARPETA.parents[2]
sys.path.insert(0, str(CARPETA))
sys.path.insert(0, str(RAIZ / "fabrica" / "comun"))
sys.path.insert(0, str(RAIZ / "fabrica" / "datos"))
sys.path.insert(0, str(RAIZ / "fabrica" / "datos" / "deduplicacion"))
sys.path.insert(0, str(RAIZ / "fabrica" / "evaluacion"))
import axiom3  # noqa: E402
import deduplicar  # noqa: E402
import descargar as oi  # noqa: E402
import huellas  # noqa: E402
import particiones_f1 as part  # noqa: E402
import segunda_opinion_efficientdet as se  # noqa: E402
import sellado  # noqa: E402

BASE_URL_S3 = "https://open-images-dataset.s3.amazonaws.com"
PRIORIDAD_ROLES = {"desarrollo": 0, "piloto_maestros": 1, "calibracion": 2, "entrenamiento": 3}


def _guardar_png_sin_icc_atomico(im_recorte: Image.Image, destino: Path) -> tuple[str, int]:
    """Guarda un recorte RGB como PNG sin perfil ICC de forma atómica y devuelve (sha256, bytes)."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp = destino.with_suffix(".png.part")
    try:
        rgb = im_recorte.convert("RGB")
        # Eliminar explícitamente cualquier metadato / perfil ICC (s2_preparar.py / fila-f1.schema.json)
        rgb.save(tmp, format="PNG", icc_profile=None, optimize=False)
        sha = axiom3.sha256_archivo(tmp)
        tam = tmp.stat().st_size
        os.replace(tmp, destino)
        return sha, tam
    except Exception:
        tmp.unlink(missing_ok=True)
        raise


def _descargar_bytes_s3(
    img_id: str,
    subset: str,
    *,
    presupuesto: oi.PresupuestoBytes,
    hosts_d2: frozenset[str],
    max_bytes_imagen: int,
    timeout: int = 30,
) -> tuple[bytes | None, str | None, int, int]:
    """Descarga una imagen en memoria desde S3 solo HTTPS. Devuelve (cuerpo, error, bytes_recibidos, intentos)."""
    url = f"{BASE_URL_S3}/{subset}/{img_id}.jpg"
    oi.validar_host_autorizado(url, hosts_d2, esquemas_permitidos=oi.ESQUEMAS_SOLO_HTTPS)

    bytes_intentos = 0
    ultimo_error = "error_desconocido"
    for intento in range(3):
        try:
            presupuesto.comprobar_disponible(1)
            req = urllib.request.Request(url, headers={"User-Agent": "AXIOM3-DataFactory-v2/1.0"})
            with oi._abrir_http_seguro(
                req,
                hosts_autorizados=hosts_d2,
                esquemas_permitidos=oi.ESQUEMAS_SOLO_HTTPS,
                timeout=timeout,
            ) as resp:
                status = getattr(resp, "status", resp.getcode())
                if status != 200:
                    ultimo_error = f"http_{status}"
                    if 400 <= status < 500:
                        return None, ultimo_error, bytes_intentos, intento + 1
                    continue
                ct = (resp.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
                if not ct.startswith("image/"):
                    return None, "content_type_invalido", bytes_intentos, intento + 1
                cl = oi._parsear_content_length(resp.headers, obligatorio=False)
                if cl is not None:
                    if cl > max_bytes_imagen:
                        return None, "tamano_imagen_excedido", bytes_intentos, intento + 1
                    if cl > presupuesto.restante():
                        return None, "presupuesto_agotado", bytes_intentos, intento + 1

                buf = io.BytesIO()
                leidos = 0
                while True:
                    pedir = min(oi.TAM_BLOQUE_LECTURA, max_bytes_imagen - leidos + 1)
                    bloque = resp.read(pedir)
                    if not bloque:
                        break
                    n = len(bloque)
                    leidos += n
                    bytes_intentos += n
                    if leidos > max_bytes_imagen:
                        presupuesto.registrar(n)
                        return None, "tamano_imagen_excedido", bytes_intentos, intento + 1
                    presupuesto.registrar(n)
                    buf.write(bloque)
                cuerpo = buf.getvalue()
                if cl is not None and len(cuerpo) < cl:
                    ultimo_error = "transferencia_parcial"
                    continue
                return cuerpo, None, bytes_intentos, intento + 1
        except PermissionError:
            raise
        except oi.ErrorHttpOpenImages:
            return None, "presupuesto_agotado", bytes_intentos, intento + 1
        except urllib.error.HTTPError as exc:
            ultimo_error = f"http_{exc.code}"
            if 400 <= exc.code < 500:
                return None, ultimo_error, bytes_intentos, intento + 1
        except (
            urllib.error.URLError,
            TimeoutError,
            ConnectionResetError,
            ConnectionError,
            http.client.IncompleteRead,
            http.client.HTTPException,
            OSError,
        ) as exc:
            ultimo_error = type(exc).__name__
        if intento < 2:
            time.sleep(0.25 * (intento + 1))

    return None, ultimo_error, bytes_intentos, 3


def _cargar_checkpoint(ruta_resultados: Path, ruta_estado: Path) -> tuple[dict[str, dict], dict]:
    procesadas: dict[str, dict] = {}
    if ruta_resultados.is_file():
        for linea in ruta_resultados.read_text(encoding="utf-8").splitlines():
            if not linea.strip():
                continue
            try:
                reg = json.loads(linea)
                if "imagen" in reg:
                    procesadas[reg["imagen"]] = reg
            except json.JSONDecodeError:
                continue
    estado_prev = {}
    if ruta_estado.is_file():
        try:
            estado_prev = json.loads(ruta_estado.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            estado_prev = {}
    return procesadas, estado_prev


def ejecutar_fabricacion_v2(
    ruta_seleccion: Path,
    dir_salida: Path,
    dir_recortes: Path,
    *,
    roles_objetivo: set[str] | None = None,
    clases_objetivo: set[str] | None = None,
    max_imagenes_tanda: int | None = None,
    max_bytes_trabajo: int = 18 * 1024 * 1024 * 1024,
    max_cpu_segundos: float = 3.5 * 3600.0,
    max_reloj_tanda_s: float = 420.0,
    nombre_atribuciones: str = "atribuciones-v2.jsonl",
) -> dict:
    """Ejecuta (o reanuda) la fabricación real v2 con EfficientDet-Lite0 y contrato fila-f1/1."""
    t_reloj0 = time.monotonic()
    t_cpu0 = time.process_time()

    oi.exigir_condiciones_openimages("train", 1)
    hosts_d2 = oi.hosts_autorizados_presupuesto()
    oi.validar_host_autorizado(BASE_URL_S3, hosts_d2, esquemas_permitidos=oi.ESQUEMAS_SOLO_HTTPS)
    topes = oi.resolver_topes_efectivos(
        bytes_prefijo_cajas=oi.MAX_BYTES_PREFIJO_CAJAS_F0,
        max_bytes_imagenes_csv=oi.MAX_BYTES_IMAGENES_CSV_F0,
        max_bytes_total=max_bytes_trabajo,
        max_bytes_imagen=oi.MAX_BYTES_POR_IMAGEN,
    )

    dir_salida.mkdir(parents=True, exist_ok=True)
    dir_recortes.mkdir(parents=True, exist_ok=True)
    ruta_resultados = dir_salida / "resultados_v2.jsonl"
    ruta_estado = dir_salida / "estado_descarga_v2.json"

    procesadas, estado_prev = _cargar_checkpoint(ruta_resultados, ruta_estado)
    bytes_acum_prev = int(estado_prev.get("bytes_http_acumulados", 0))
    cpu_acum_prev = float(estado_prev.get("segundos_cpu_acumulados", 0.0))
    reloj_acum_prev = float(estado_prev.get("segundos_reloj_acumulados", 0.0))
    tandas_prev = int(estado_prev.get("tandas_ejecutadas", 0))

    presupuesto_restante = max(1, topes["max_bytes_total"] - bytes_acum_prev)
    presupuesto = oi.PresupuestoBytes(presupuesto_restante)
    limite_cpu_efectivo = min(max_cpu_segundos, float(topes["max_cpu_segundos"]) - 300.0)

    # Cargar cola determinista filtrada por roles/clases objetivo
    cola_completa: list[dict] = []
    with ruta_seleccion.open("r", encoding="utf-8") as f:
        for linea in f:
            if not linea.strip():
                continue
            item = json.loads(linea)
            if roles_objetivo and item["particion"] not in roles_objetivo:
                continue
            if clases_objetivo:
                recs_filtrados = [r for r in item["recortes"] if r["clase"] in clases_objetivo]
                if not recs_filtrados:
                    continue
                item = {**item, "recortes": recs_filtrados}
            cola_completa.append(item)

    # Contabilizar cuántos recortes aceptados ya tenemos por (rol, clase), (rol, clase, grupo) y (rol, clase_origen) en desconocidos
    aceptados_rc: Counter[tuple[str, str]] = Counter()
    aceptados_rcg: Counter[tuple[str, str, str]] = Counter()
    aceptados_desc_orig: Counter[tuple[str, str]] = Counter()
    for reg in procesadas.values():
        if reg.get("estado") != "ok":
            continue
        rol_r = reg["particion"]
        grp_r = reg["grupo"]
        for rec in reg.get("recortes_aceptados", []):
            cl = rec["clase"]
            aceptados_rc[(rol_r, cl)] += 1
            aceptados_rcg[(rol_r, cl, grp_r)] += 1
            if cl == "desconocido":
                aceptados_desc_orig[(rol_r, rec["clase_origen"])] += 1

    # Instanciar un intérprete EfficientDet-Lite0 por hilo worker (12 MB/hilo) para aprovechar los 2 vCPUs en paralelo
    det_local = threading.local()
    det_meta = se.DetectorPersonasEfficientDet(hilos=1)

    def _detector_hilo() -> se.DetectorPersonasEfficientDet:
        d = getattr(det_local, "detector", None)
        if d is None:
            d = se.DetectorPersonasEfficientDet(hilos=1)
            det_local.detector = d
        return d

    lock_io = threading.Lock()

    tandas_errores: Counter[str] = Counter()
    nuevas_procesadas = 0
    parada_motivo = "cola_completada"

    def _necesita_imagen(item: dict) -> bool:
        rol_i = item["particion"]
        grp_i = item["grupo"]
        lim = part.LIMITES[rol_i]
        for r in item["recortes"]:
            cl = r["clase"]
            if aceptados_rc[(rol_i, cl)] < lim["por_clase"] and aceptados_rcg[(rol_i, cl, grp_i)] < lim["por_autor_y_clase"]:
                if cl == "desconocido" and aceptados_desc_orig[(rol_i, r["clase_origen"])] >= 8:
                    continue
                return True
        return False

    # Filtrar pendientes que realmente aportan a algún (rol, clase) aún bajo tope
    pendientes: list[dict] = []
    for item in cola_completa:
        if item["imagen"] in procesadas:
            continue
        if _necesita_imagen(item):
            pendientes.append(item)
    if max_imagenes_tanda is not None:
        pendientes = pendientes[:max_imagenes_tanda]

    def _procesar_una(item: dict) -> dict:
        img_id = item["imagen"]
        subset = item["subset"]
        t0_img = time.monotonic()

        cuerpo, err, bytes_rec, intentos = _descargar_bytes_s3(
            img_id,
            subset,
            presupuesto=presupuesto,
            hosts_d2=hosts_d2,
            max_bytes_imagen=topes["max_bytes_imagen"],
        )
        if cuerpo is None:
            return {
                "imagen": img_id,
                "particion": item["particion"],
                "grupo": item["grupo"],
                "estado": "error_descarga",
                "motivo": err,
                "bytes_http": bytes_rec,
                "intentos": intentos,
                "recortes_aceptados": [],
            }

        sha_orig = hashlib.sha256(cuerpo).hexdigest()
        md5_ok, md5_ap, md5_ver = oi.verificar_original_md5(cuerpo, item.get("original_md5"), item.get("original_size"))
        if not md5_ok:
            return {
                "imagen": img_id,
                "particion": item["particion"],
                "grupo": item["grupo"],
                "estado": "error_md5",
                "motivo": "md5_original_invalido",
                "bytes_http": bytes_rec,
                "intentos": intentos,
                "recortes_aceptados": [],
            }

        try:
            im = Image.open(io.BytesIO(cuerpo))
            im.load()
        except Exception:
            return {
                "imagen": img_id,
                "particion": item["particion"],
                "grupo": item["grupo"],
                "estado": "error_decodificacion",
                "motivo": "imagen_corrupta",
                "bytes_http": bytes_rec,
                "intentos": intentos,
                "recortes_aceptados": [],
            }

        with im:
            ancho_o, alto_o = im.size
            dhash_orig = huellas.a_hex(huellas.dhash(im))
            # Segunda opinión real EfficientDet-Lite0 sobre la imagen ORIGINAL en memoria
            t0_det = time.monotonic()
            det = _detector_hilo()
            dets_persona = det.detectar_personas(im)
            ms_det = round((time.monotonic() - t0_det) * 1000.0, 2)

            rec_aceptados: list[dict] = []
            descartes_so = 0
            for idx_r, rec in enumerate(item["recortes"]):
                x0n, x1n, y0n, y1n = rec["caja"]
                caja_xywh = (x0n, y0n, x1n - x0n, y1n - y0n)
                reg_so, sol_so = det.evaluar_recorte(caja_xywh, dets_persona)
                if reg_so["descartada"] or float(rec.get("solape_persona", 0.0)) > 0.0:
                    descartes_so += 1
                    continue

                px0 = max(0, int(round(x0n * ancho_o)))
                py0 = max(0, int(round(y0n * alto_o)))
                px1 = min(ancho_o, max(px0 + 1, int(round(x1n * ancho_o))))
                py1 = min(alto_o, max(py0 + 1, int(round(y1n * alto_o))))
                rec_im = im.crop((px0, py0, px1, py1))
                rec_id = f"{img_id}#{idx_r}"
                rel_png = f"{item['particion']}/recortes/{img_id}_{idx_r}.png"
                try:
                    sha_png, bytes_png = _guardar_png_sin_icc_atomico(rec_im, dir_recortes / rel_png)
                except Exception:
                    return {
                        "imagen": img_id,
                        "particion": item["particion"],
                        "grupo": item["grupo"],
                        "estado": "error_guardado_recorte",
                        "motivo": "error_guardado_recorte",
                        "bytes_http": bytes_rec,
                        "intentos": intentos,
                        "recortes_aceptados": [],
                    }
                rec_aceptados.append(
                    {
                        "id": rec_id,
                        "ruta_png": rel_png,
                        "clase": rec["clase"],
                        "clase_origen": rec["clase_origen"],
                        "origen_etiqueta": rec["origen_etiqueta"],
                        "caja": rec["caja"],
                        "sha256": sha_png,
                        "bytes_png": bytes_png,
                        "ancho_px": px1 - px0,
                        "alto_px": py1 - py0,
                        "solape_persona_a5": rec["solape_persona"],
                        "solape_persona_so": sol_so,
                        "segunda_opinion": reg_so,
                    }
                )

        return {
            "imagen": img_id,
            "subset": subset,
            "fuente": item["fuente"],
            "particion": item["particion"],
            "grupo": item["grupo"],
            "cubeta": item["cubeta"],
            "instancia_fisica": item["instancia_fisica"],
            "autor": item["autor"],
            "autor_url": item["autor_url"],
            "original_url": item["original_url"],
            "landing_url": item["landing_url"],
            "titulo": item.get("titulo", ""),
            "orden_v2": item["orden_v2"],
            "sha256_original": sha_orig,
            "dhash": dhash_orig,
            "md5_aplicable": md5_ap,
            "md5_verificado": md5_ver,
            "bytes_http": bytes_rec,
            "bytes_original": len(cuerpo),
            "intentos": intentos,
            "ms_efficientdet": ms_det,
            "detecciones_persona_original": len(dets_persona),
            "descartes_segunda_opinion": descartes_so,
            "segundos_img": round(time.monotonic() - t0_img, 3),
            "estado": "ok" if rec_aceptados else "descartada_segunda_opinion",
            "recortes_aceptados": rec_aceptados,
        }

    # Ejecutar en bloques pequeños con persistencia inmediata (reanudable tras cualquier interrupción)
    TAM_BLOQUE = 32
    with ruta_resultados.open("a", encoding="utf-8") as f_out:
        with ThreadPoolExecutor(max_workers=oi.MAX_WORKERS_DESCARGA) as pool:
            for ini in range(0, len(pendientes), TAM_BLOQUE):
                # Control de límites de tiempo de tanda, CPU acumulada y presupuesto HTTP
                if (time.monotonic() - t_reloj0) >= max_reloj_tanda_s:
                    parada_motivo = "limite_reloj_tanda"
                    break
                if (cpu_acum_prev + (time.process_time() - t_cpu0)) >= limite_cpu_efectivo:
                    parada_motivo = "limite_cpu_fase_f1"
                    break
                if presupuesto.restante() < 5 * 1024 * 1024:
                    parada_motivo = "limite_bytes_fase_f1"
                    break

                bloque = [x for x in pendientes[ini : ini + TAM_BLOQUE] if _necesita_imagen(x)]
                if not bloque:
                    continue
                for res in pool.map(_procesar_una, bloque):
                    with lock_io:
                        f_out.write(json.dumps(res, ensure_ascii=False) + "\n")
                        procesadas[res["imagen"]] = res
                        nuevas_procesadas += 1
                        if res["estado"] == "ok":
                            for r in res["recortes_aceptados"]:
                                aceptados_rc[(res["particion"], r["clase"])] += 1
                                aceptados_rcg[(res["particion"], r["clase"], res["grupo"])] += 1
                                if r["clase"] == "desconocido":
                                    aceptados_desc_orig[(res["particion"], r["clase_origen"])] += 1
                        else:
                            tandas_errores[res.get("motivo") or res["estado"]] += 1
                f_out.flush()

    # Verificar CERO originales en disco
    fuera = [p for p in dir_recortes.rglob("*") if p.is_file() and "recortes" not in p.parts]
    if fuera:
        raise RuntimeError(f"Violación de minimización: hay {len(fuera)} archivos fuera de recortes/")

    # Ensamblar manifiesto final 100 % conforme a fila-f1/1 respetando topes exactos + dedup inter-roles por dHash
    # Prioridad inter-roles: desarrollo > piloto_maestros > calibracion > entrenamiento
    cand_por_rc: dict[tuple[str, str], list[tuple[str, dict, dict]]] = defaultdict(list)
    for reg in procesadas.values():
        if reg.get("estado") != "ok":
            continue
        for r in reg["recortes_aceptados"]:
            if clases_objetivo and r["clase"] not in clases_objetivo:
                continue
            if roles_objetivo and reg["particion"] not in roles_objetivo:
                continue
            # Verificar que el PNG sigue existiendo en disco
            if not (dir_recortes / r["ruta_png"]).is_file():
                continue
            cand_por_rc[(reg["particion"], r["clase"])].append((reg["orden_v2"], reg, r))

    # Selección determinista por orden_v2 aplicando topes exactos de particiones_f1.LIMITES y dedup inter-roles dHash<=6
    filas_seleccionadas: list[tuple[dict, dict]] = []  # (fila_f1, meta_local)
    descartes_inter_rol_dhash = 0
    descartes_sha_duplicado = 0
    shas_vistos: set[str] = set()
    dhashes_roles_previos: set[int] = set()
    umbral_hamming = deduplicar.UMBRAL_HAMMING

    for rol_ in ("desarrollo", "piloto_maestros", "calibracion", "entrenamiento"):
        if roles_objetivo and rol_ not in roles_objetivo:
            continue
        lim = part.LIMITES[rol_]
        dhashes_prev_lista = tuple(dhashes_roles_previos)
        dhashes_rol_actual: set[int] = set()
        clases_en_rol = sorted({cl for (r, cl) in cand_por_rc if r == rol_})
        for cl in clases_en_rol:
            lista = sorted(cand_por_rc[(rol_, cl)], key=lambda x: (x[0], x[2]["id"]))
            n_cl = 0
            aut_cl: Counter[str] = Counter()
            imgs_cl: set[str] = set()
            orig_desc_cl: Counter[str] = Counter()
            for _, reg, r in lista:
                if n_cl >= lim["por_clase"]:
                    break
                if reg["imagen"] in imgs_cl or aut_cl[reg["grupo"]] >= lim["por_autor_y_clase"]:
                    continue
                if cl == "desconocido" and orig_desc_cl[r["clase_origen"]] >= 8:
                    continue
                if r["sha256"] in shas_vistos:
                    descartes_sha_duplicado += 1
                    continue
                dh_int = int(reg["dhash"], 16)
                # Comprobar casi-duplicado dHash <= 6 frente a roles ya aceptados de mayor prioridad
                if dhashes_prev_lista and any((dh_int ^ dh_otro).bit_count() <= umbral_hamming for dh_otro in dhashes_prev_lista):
                    descartes_inter_rol_dhash += 1
                    continue

                shas_vistos.add(r["sha256"])
                imgs_cl.add(reg["imagen"])
                aut_cl[reg["grupo"]] += 1
                if cl == "desconocido":
                    orig_desc_cl[r["clase_origen"]] += 1
                n_cl += 1
                dhashes_rol_actual.add(dh_int)

                solape_ef = max(float(r["solape_persona_a5"]), float(r["solape_persona_so"]))
                fila_f1 = {
                    "conjunto": "openimages-v7",
                    "id": r["id"],
                    "fuente": reg["fuente"],
                    "particion": rol_,
                    "particiones_version": part.VERSION,
                    "grupo": reg["grupo"],
                    "cubeta": int(reg["cubeta"]),
                    "instancia_fisica": reg["instancia_fisica"],
                    "imagen": reg["imagen"],
                    "clase": cl,
                    "clase_origen": r["clase_origen"],
                    "caja": r["caja"],
                    "sha256": r["sha256"],
                    "sha256_original": reg["sha256_original"],
                    "dhash": reg["dhash"],
                    "licencia": oi.LICENCIA_CC_BY_2,
                    "origen_etiqueta": r["origen_etiqueta"],
                    "privacidad": {
                        "apta": True,
                        "metodo": "a5_primario+efficientdet_lite0_0.30_m2_solape_0",
                        "solape_persona": round(solape_ef, 6),
                        "interseccion_sensible": 0,
                        "segunda_opinion": r["segunda_opinion"],
                    },
                    "atribucion": nombre_atribuciones,
                }
                meta_local = {
                    "id": r["id"],
                    "ruta_png": r["ruta_png"],
                    "imagen": reg["imagen"],
                    "autor": reg["autor"],
                    "autor_url": reg["autor_url"],
                    "original_url": reg["original_url"],
                    "landing_url": reg["landing_url"],
                    "titulo": reg.get("titulo", ""),
                    "bytes_png": r["bytes_png"],
                    "ancho_px": r["ancho_px"],
                    "alto_px": r["alto_px"],
                }
                filas_seleccionadas.append((fila_f1, meta_local))
        dhashes_roles_previos.update(dhashes_rol_actual)

    # Orden determinista global
    filas_seleccionadas.sort(key=lambda x: (PRIORIDAD_ROLES[x[0]["particion"]], x[0]["clase"], x[0]["id"]))
    filas_f1 = [x[0] for x in filas_seleccionadas]

    fugas = sellado.fugas(filas_f1)
    if fugas:
        raise ValueError(f"Fugas selladas detectadas: {fugas[:5]}")

    # Escribir manifiesto fila-f1/1, índice local de rutas, candidatos K5 y atribuciones CC-BY-2.0
    man_ruta = dir_salida / "manifiesto-v2.jsonl"
    man_tmp = dir_salida / ".manifiesto-v2.jsonl.part"
    man_tmp.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in filas_f1), encoding="utf-8")
    os.replace(man_tmp, man_ruta)

    rutas_idx = dir_salida / "rutas-recortes-v2.jsonl"
    rutas_tmp = dir_salida / ".rutas-recortes-v2.jsonl.part"
    rutas_tmp.write_text(
        "".join(json.dumps({"id": m["id"], "ruta_png": m["ruta_png"], "particion": f["particion"], "clase": f["clase"]}, ensure_ascii=False) + "\n" for f, m in filas_seleccionadas),
        encoding="utf-8",
    )
    os.replace(rutas_tmp, rutas_idx)

    k5_ruta = dir_salida / "candidatos-k5-v2.jsonl"
    k5_tmp = dir_salida / ".candidatos-k5-v2.jsonl.part"
    k5_tmp.write_text(
        "".join(json.dumps({"id": f["id"], "sha256": f["sha256"], "dhash": f["dhash"]}, ensure_ascii=False) + "\n" for f in filas_f1),
        encoding="utf-8",
    )
    os.replace(k5_tmp, k5_ruta)

    # Atribuciones CC-BY-2.0 por ImageID único usando la referencia común fabrica/comun/fila_f1.atribucion (D-2)
    import fila_f1 as ff1  # noqa: E402

    atrib_por_img: dict[str, dict] = {}
    for _, m in filas_seleccionadas:
        if m["imagen"] not in atrib_por_img:
            atrib_por_img[m["imagen"]] = ff1.atribucion(
                image_id=m["imagen"],
                author=m["autor"],
                author_profile_url=m["autor_url"],
                original_landing_url=m["landing_url"] or m["original_url"],
                titulo=m.get("titulo", ""),
            )
    atrib_ruta = dir_salida / nombre_atribuciones
    atrib_tmp = dir_salida / f".{nombre_atribuciones}.part"
    atrib_tmp.write_text(
        "".join(json.dumps(atrib_por_img[k], ensure_ascii=False) + "\n" for k in sorted(atrib_por_img)),
        encoding="utf-8",
    )
    os.replace(atrib_tmp, atrib_ruta)

    # Estadísticas reales acumuladas de solo anexión (conserva acumulados originales al reanudar!)
    t_reloj_tanda = round(time.monotonic() - t_reloj0, 2)
    t_cpu_tanda = round(time.process_time() - t_cpu0, 2)
    bytes_http_acum = bytes_acum_prev + presupuesto.consumidos
    cpu_acum = round(cpu_acum_prev + t_cpu_tanda, 2)
    reloj_acum = round(reloj_acum_prev + t_reloj_tanda, 2)
    rss_mb = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2)
    historial_tandas = list(estado_prev.get("historial_tandas") or [])
    historial_tandas.append(
        {
            "tanda": tandas_prev + 1,
            "parada": parada_motivo,
            "nuevas_imagenes": nuevas_procesadas,
            "bytes_http": presupuesto.consumidos,
            "segundos_reloj": t_reloj_tanda,
            "segundos_cpu": t_cpu_tanda,
            "memoria_rss_max_mb": rss_mb,
        }
    )

    errores_acum = Counter()
    total_rec_evaluados_so = 0
    total_rec_descartados_so = 0
    imgs_con_persona_so = 0
    md5_ap_tot = 0
    md5_no_tot = 0
    ms_ed_list = []
    bytes_por_img_ok = []
    for reg in procesadas.values():
        est = reg.get("estado")
        if est in ("ok", "descartada_segunda_opinion"):
            n_acc = len(reg.get("recortes_aceptados", []))
            n_desc = int(reg.get("descartes_segunda_opinion", 0))
            total_rec_evaluados_so += n_acc + n_desc
            total_rec_descartados_so += n_desc
            if int(reg.get("detecciones_persona_original", 0)) > 0:
                imgs_con_persona_so += 1
            if reg.get("md5_aplicable"):
                md5_ap_tot += 1
            else:
                md5_no_tot += 1
            if "ms_efficientdet" in reg:
                ms_ed_list.append(float(reg["ms_efficientdet"]))
            if "bytes_original" in reg:
                bytes_por_img_ok.append(int(reg["bytes_original"]))
            if est == "descartada_segunda_opinion":
                errores_acum["descartada_segunda_opinion"] += 1
        else:
            errores_acum[reg.get("motivo") or est or "desconocido"] += 1

    por_rol = Counter(f["particion"] for f in filas_f1)
    por_rol_clase = defaultdict(Counter)
    for f in filas_f1:
        por_rol_clase[f["particion"]][f["clase"]] += 1

    estado = {
        "hito": "F1-D1",
        "particiones_version": part.VERSION,
        "parada_motivo_ultima_tanda": parada_motivo,
        "tandas_ejecutadas": tandas_prev + 1,
        "nuevas_imagenes_en_esta_tanda": nuevas_procesadas,
        "imagenes_procesadas_acumuladas": len(procesadas),
        "pendientes_restantes_en_cola": sum(1 for x in cola_completa if x["imagen"] not in procesadas and _necesita_imagen(x)),
        "bytes_http_esta_tanda": presupuesto.consumidos,
        "bytes_http_acumulados": bytes_http_acum,
        "bytes_por_imagen_media_real": round(sum(bytes_por_img_ok) / max(1, len(bytes_por_img_ok)), 1),
        "segundos_reloj_esta_tanda": t_reloj_tanda,
        "segundos_reloj_acumulados": reloj_acum,
        "segundos_cpu_esta_tanda": t_cpu_tanda,
        "segundos_cpu_acumulados": cpu_acum,
        "memoria_rss_max_mb": max(rss_mb, float(estado_prev.get("memoria_rss_max_mb", 0.0))),
        "historial_tandas": historial_tandas,
        "originales_en_disco": 0,
        "fugas_sellados_exactas": 0,
        "md5_aplicables": md5_ap_tot,
        "md5_no_aplicables_reescaladas": md5_no_tot,
        "segunda_opinion_efficientdet": {
            "modelo": det_meta.modelo,
            "sha256": det_meta.sha256,
            "umbral_persona": det_meta.umbral_persona,
            "umbral_solape": det_meta.umbral_solape,
            "imagenes_con_persona_detectada": imgs_con_persona_so,
            "recortes_evaluados": total_rec_evaluados_so,
            "recortes_descartados_segunda_opinion": total_rec_descartados_so,
            "tasa_descarte_segunda_opinion": round(total_rec_descartados_so / max(1, total_rec_evaluados_so), 4),
            "ms_por_imagen_media": round(sum(ms_ed_list) / max(1, len(ms_ed_list)), 2) if ms_ed_list else None,
            "limitacion": "Reducción de alcance D-V: EfficientDet-Lite0 detecta 'person', no 'human hand' ni 'license plate' (cubiertos por filtro primario A5).",
        },
        "descartes_inter_rol_dhash": descartes_inter_rol_dhash,
        "descartes_sha_duplicado": descartes_sha_duplicado,
        "errores_y_descartes_imagenes": dict(sorted(errores_acum.items())),
        "filas_manifiesto_final": len(filas_f1),
        "filas_por_rol": dict(sorted(por_rol.items())),
        "clases_por_rol": {r: dict(sorted(c.items())) for r, c in sorted(por_rol_clase.items())},
        "manifiesto_sha256": axiom3.sha256_archivo(man_ruta),
        "candidatos_k5_sha256": axiom3.sha256_archivo(k5_ruta),
        "atribuciones_sha256": axiom3.sha256_archivo(atrib_ruta),
        "deduplicado_frente_a_sellados_k5": False,
        "apto_entrenamiento_definitivo": False,
    }
    est_tmp = dir_salida / ".estado_descarga_v2.json.part"
    est_tmp.write_text(json.dumps(estado, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(est_tmp, ruta_estado)
    return {k: v for k, v in estado.items() if k != "clases_por_rol"}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--seleccion",
        type=Path,
        default=RAIZ / "fabrica" / "datos" / "local" / "openimages-v7" / "meta" / "seleccion-v2-f1.jsonl",
    )
    ap.add_argument("--salida", type=Path, default=RAIZ / "fabrica" / "datos" / "salida" / "f1-v2-openimages")
    ap.add_argument("--recortes", type=Path, default=RAIZ / "fabrica" / "datos" / "local" / "openimages-v2-recortes")
    ap.add_argument("--roles", nargs="*", default=None, help="Filtrar roles (ej. piloto_maestros calibracion)")
    ap.add_argument("--clases", nargs="*", default=None, help="Filtrar clases específicas")
    ap.add_argument("--max-imagenes-tanda", type=int, default=None)
    ap.add_argument("--max-reloj-tanda-s", type=float, default=420.0)
    ap.add_argument("--nombre-atribuciones", default="atribuciones-v2.jsonl")
    args = ap.parse_args()
    res = ejecutar_fabricacion_v2(
        args.seleccion.resolve(),
        args.salida.resolve(),
        args.recortes.resolve(),
        roles_objetivo=set(args.roles) if args.roles else None,
        clases_objetivo=set(args.clases) if args.clases else None,
        max_imagenes_tanda=args.max_imagenes_tanda,
        max_reloj_tanda_s=args.max_reloj_tanda_s,
        nombre_atribuciones=args.nombre_atribuciones,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
