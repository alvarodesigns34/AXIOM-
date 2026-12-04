"""Fabricación real estratificada de un lote F1-D1 de Open Images V7 train y vectorización F1-D3 en lote 1.

Garantías operativas:
- Usa exclusivamente candidatas de train con AuthorProfileURL disjunto de validation y bucket_autor en [0, 69]
  (sin interferir con ninguna decisión pendiente sobre calibracion/desarrollo/piloto_maestros ni tocar test/S2).
- Solo HTTPS contra hosts_d2.antigravity (open-images-dataset.s3.amazonaws.com).
- Cero originales persistidos en disco: descarga, verifica OriginalMD5/OriginalSize y SHA-256 en memoria,
  extrae únicamente los recortes aprobados por privacidad A5 y los escribe atómicamente.
- Vectoriza todos los recortes aceptados en lote 1 con dinov2s-q8@1.0.0 (vectorizar_lote.vectorizar_reanudable),
  ejecuta deduplicación interna de 3 capas (exacta, dHash <= 6, coseno >= 0,97 dentro de clase) y mantiene
  biyección 1 a 1 entre filas del manifiesto final e IDs del paquete de vectores .npy.
- Declara honestamente privacidad_segunda_opinion_ejecutada=False, deduplicado_frente_a_sellados_k5=False y
  paridad_completa='pendiente_evaluador'.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import resource
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from jsonschema import Draft202012Validator

CARPETA = Path(__file__).resolve().parent
RAIZ = CARPETA.parents[2]
sys.path.insert(0, str(CARPETA))
sys.path.insert(0, str(RAIZ / "fabrica" / "comun"))
sys.path.insert(0, str(RAIZ / "fabrica" / "datos"))
sys.path.insert(0, str(RAIZ / "fabrica" / "datos" / "deduplicacion"))
sys.path.insert(0, str(RAIZ / "fabrica" / "datos" / "vectorizacion"))
sys.path.insert(0, str(RAIZ / "fabrica" / "evaluacion"))
import axiom3  # noqa: E402
import deduplicar  # noqa: E402
import descargar as oi  # noqa: E402
import sellado  # noqa: E402
import vectorizar_lote  # noqa: E402

BASE_URL_S3 = "https://open-images-dataset.s3.amazonaws.com"
SEMILLA_DEFECTO = 20261204


def _clave_orden(img_id: str, semilla: int) -> str:
    return hashlib.sha256(f"{semilla}:{img_id}".encode("utf-8")).hexdigest()


def seleccionar_lote_estratificado(
    ruta_candidatas: Path,
    *,
    limite_imagenes: int = 1200,
    max_bucket_autor: int = 69,
    max_por_autor_clase: int = 3,
    semilla: int = SEMILLA_DEFECTO,
) -> list[dict]:
    """Selecciona imágenes de train (bucket_autor <= max_bucket_autor) con reparto round-robin entre clases."""
    por_clase: dict[str, list[dict]] = defaultdict(list)
    with ruta_candidatas.open("r", encoding="utf-8") as f:
        for linea in f:
            if not linea.strip():
                continue
            item = json.loads(linea)
            if int(item.get("bucket_autor", 99)) > max_bucket_autor:
                continue
            for c in item.get("clases", []):
                por_clase[c].append(item)

    clases_ord = sorted(por_clase)
    for c in clases_ord:
        por_clase[c].sort(key=lambda x: _clave_orden(x["id"], semilla))

    elegidas: list[dict] = []
    vistas: set[str] = set()
    autor_clase: dict[str, Counter[str]] = defaultdict(Counter)
    punteros = {c: 0 for c in clases_ord}

    progreso = True
    while len(elegidas) < limite_imagenes and progreso:
        progreso = False
        for c in clases_ord:
            if len(elegidas) >= limite_imagenes:
                break
            lista = por_clase[c]
            ptr = punteros[c]
            while ptr < len(lista):
                cand = lista[ptr]
                ptr += 1
                img_id = cand["id"]
                if img_id in vistas:
                    continue
                ap = cand["autor_url"]
                if autor_clase[c][ap] >= max_por_autor_clase:
                    continue
                vistas.add(img_id)
                elegidas.append(cand)
                for cl in cand["clases"]:
                    autor_clase[cl][ap] += 1
                progreso = True
                break
            punteros[c] = ptr
    return elegidas


def ejecutar_lote_f1(
    ruta_candidatas: Path,
    dir_salida_d1: Path,
    dir_imagenes: Path,
    dir_salida_d3: Path,
    *,
    limite_imagenes: int = 1200,
    max_bytes_total: int = 2 * 1024 * 1024 * 1024,
    semilla: int = SEMILLA_DEFECTO,
    tam_fragmento: int = 256,
    publicar_d1_en: Path | None = None,
    publicar_d3_en: Path | None = None,
) -> dict:
    t_reloj0 = time.monotonic()
    t_cpu0 = time.process_time()

    oi.exigir_condiciones_openimages("train", limite_imagenes)
    hosts_d2 = oi.hosts_autorizados_presupuesto()
    oi.validar_host_autorizado(BASE_URL_S3, hosts_d2, esquemas_permitidos=oi.ESQUEMAS_SOLO_HTTPS)
    topes = oi.resolver_topes_efectivos(
        bytes_prefijo_cajas=oi.MAX_BYTES_PREFIJO_CAJAS_F0,
        max_bytes_imagenes_csv=oi.MAX_BYTES_IMAGENES_CSV_F0,
        max_bytes_total=max_bytes_total,
        max_bytes_imagen=oi.MAX_BYTES_POR_IMAGEN,
    )
    presupuesto = oi.PresupuestoBytes(topes["max_bytes_total"])

    elegidas = seleccionar_lote_estratificado(
        ruta_candidatas,
        limite_imagenes=limite_imagenes,
        semilla=semilla,
    )

    dir_salida_d1.mkdir(parents=True, exist_ok=True)
    dir_imagenes.mkdir(parents=True, exist_ok=True)
    dir_salida_d3.mkdir(parents=True, exist_ok=True)

    # 1. Descarga real en paralelo (<= 4 hilos) solo sobre HTTPS S3, guardando SOLO recortes en disco.
    t_desc0 = time.monotonic()
    descargadas: list[dict] = []
    errores: Counter[str] = Counter()

    def _descargar(ent: dict) -> tuple[dict | None, str | None]:
        return oi.descargar_una_imagen(
            ent,
            dir_imagenes,
            base_url_imagenes=BASE_URL_S3,
            presupuesto=presupuesto,
            hosts_autorizados=hosts_d2,
            esquemas_permitidos=oi.ESQUEMAS_SOLO_HTTPS,
            max_bytes_imagen=topes["max_bytes_imagen"],
            solo_recortes=True,
        )

    with ThreadPoolExecutor(max_workers=oi.MAX_WORKERS_DESCARGA) as pool:
        for fila, err in pool.map(_descargar, elegidas):
            if fila is not None:
                descargadas.append(fila)
            elif err is not None:
                errores[err] += 1

    t_desc = round(time.monotonic() - t_desc0, 2)
    descargadas.sort(key=lambda x: x["id"])

    # Verificar cero originales en disco
    fuera_recortes = [
        p for p in dir_imagenes.rglob("*") if p.is_file() and "recortes" not in p.parts
    ]
    if fuera_recortes:
        raise RuntimeError(f"Violación de minimización: hay {len(fuera_recortes)} archivos fuera de recortes/")

    # Expandir a tabla por recorte (unidad de vectorización y entrenamiento F1-D3)
    filas_recortes: list[dict] = []
    inventario_licencias: Counter[str] = Counter()
    autores_unicos: set[str] = set()
    for img in descargadas:
        inventario_licencias[img["licencia"]] += 1
        autores_unicos.add(img["autor_url"])
        for idx, rec in enumerate(img["recortes"]):
            rec_id = f"{img['id']}_{idx:02d}"
            filas_recortes.append(
                {
                    "conjunto": oi.CONJUNTO,
                    "id": rec_id,
                    "imagen": img["id"],
                    "ruta": rec["ruta"],
                    "sha256": rec["sha256"],
                    "sha256_original": img["sha256_original"],
                    "dhash": rec["dhash"],
                    "dhash_original": img["dhash"],
                    "licencia": img["licencia"],
                    "autor": img["autor"],
                    "autor_url": img["autor_url"],
                    "grupo": img["autor_url"],
                    "bucket_autor": img["bucket_autor"],
                    "particion": "entrenamiento",
                    "particion_origen": "train",
                    "fuente": "humana_conjunto",
                    "clase": rec["clase"],
                    "mid_oi": rec["mid_oi"],
                    "caja": rec["caja"],
                    "ancho": rec["ancho"],
                    "alto": rec["alto"],
                    "bytes": rec["bytes"],
                    "md5_aplicable": img["md5_aplicable"],
                    "md5_original_verificado": img["md5_original_verificado"],
                    "privacidad": rec["privacidad"],
                    "privacidad_segunda_opinion_ejecutada": False,
                    "deduplicado_frente_a_sellados_k5": False,
                    "apto_entrenamiento_definitivo": False,
                }
            )

    # Deduplicación interna capas 1 y 2 antes de vectorizar (para no malgastar CPU en duplicados exactos/visuales)
    filas_c1, desc_c1, _ = deduplicar.filtrar_exactos(filas_recortes)
    filas_c1_int = [{**f, "dhash": int(f["dhash"], 16)} for f in filas_c1]
    filas_c2_int, desc_c2, _ = deduplicar.filtrar_phash(filas_c1_int, [])
    ids_c2 = {f["id"] for f in filas_c2_int}
    filas_c2 = [f for f in filas_c1 if f["id"] in ids_c2]

    # 2. Vectorización real F1-D3 en lote 1 (dinov2s-q8@1.0.0) sobre todos los recortes supervivientes de capas 1 y 2.
    entradas_vec = [(f["id"], dir_imagenes / f["ruta"]) for f in filas_c2]
    dir_vec_bruto = dir_salida_d3 / "vectores-brutos"
    tel_vec = vectorizar_lote.vectorizar_reanudable(
        entradas_vec,
        dir_vec_bruto,
        conjuntos=[oi.CONJUNTO],
        tam_fragmento=tam_fragmento,
        hilos=1,
        lote=1,
    )
    vecs_brutos, ids_brutos, _ = axiom3.leer_vectores(
        dir_vec_bruto / "vectores.json", vectorizar_lote.ESPACIO_DEFECTO
    )
    if ids_brutos != [f["id"] for f in filas_c2]:
        raise ValueError("Desalineación de IDs tras vectorización lote 1 en F1-D3")

    # 3. Capa 3: deduplicación interna por coseno >= 0,97 dentro de clase, manteniendo biyección 1 a 1 con el .npy final.
    norm_vecs = deduplicar._normalizar_l2(vecs_brutos)
    indices_por_clase: dict[str, list[int]] = defaultdict(list)
    for i, f in enumerate(filas_c2):
        indices_por_clase[f["clase"]].append(i)
    descartados_idx: set[int] = set()
    desc_c3: list[dict] = []
    for clase, idxs in indices_por_clase.items():
        if len(idxs) < 2:
            continue
        sub = norm_vecs[idxs]
        sim = sub @ sub.T
        aceptados_local: list[int] = []
        for pos, idx_global in enumerate(idxs):
            dup_ref = None
            for prev_pos in aceptados_local:
                c = float(sim[pos, prev_pos])
                if c >= deduplicar.UMBRAL_COSENO - 1e-12:
                    dup_ref = (idxs[prev_pos], c)
                    break
            if dup_ref is not None:
                descartados_idx.add(idx_global)
                desc_c3.append(
                    {
                        "id": filas_c2[idx_global]["id"],
                        "clase": clase,
                        "motivo": "casi_duplicado_vector_interno",
                        "referencia": filas_c2[dup_ref[0]]["id"],
                        "coseno": round(dup_ref[1], 6),
                    }
                )
            else:
                aceptados_local.append(pos)

    indices_keep = [i for i in range(len(filas_c2)) if i not in descartados_idx]
    filas_finales = [filas_c2[i] for i in indices_keep]
    ids_finales = [f["id"] for f in filas_finales]
    vecs_finales = np.ascontiguousarray(vecs_brutos[indices_keep], dtype="<f4")

    dir_vec_final = dir_salida_d3 / "vectores-finales"
    dir_vec_final.mkdir(parents=True, exist_ok=True)
    cab_final = axiom3.escribir_vectores(
        dir_vec_final / "vectores",
        vecs_finales,
        ids_finales,
        espacio=vectorizar_lote.ESPACIO_DEFECTO,
        modelo=vectorizar_lote.EXTRACTOR_DEFECTO,
        normalizada_l2=False,
        conjuntos=[oi.CONJUNTO],
        aumento="ninguno",
    )
    esquema_vec = json.loads(
        (RAIZ / "coordinacion" / "contratos" / "vectores.schema.json").read_text(encoding="utf-8")
    )
    Draft202012Validator(esquema_vec).validate(cab_final)

    # Comprobar biyección 1 a 1 y ausencia de fugas selladas
    vecs_check, ids_check, _ = axiom3.leer_vectores(
        dir_vec_final / "vectores.json", vectorizar_lote.ESPACIO_DEFECTO
    )
    assert ids_check == ids_finales and vecs_check.shape == (len(filas_finales), 384)
    assert np.isfinite(vecs_check).all()
    fugas = sellado.fugas(filas_finales)
    if fugas:
        raise ValueError(f"Fugas selladas en lote F1-D1: {fugas[:5]}")

    # Escribir manifiesto final F1-D1 (por recorte, 1-a-1 con vectores-finales)
    man_texto = "".join(json.dumps(f, ensure_ascii=False) + "\n" for f in filas_finales)
    man_ruta = dir_salida_d1 / "manifiesto-lote-f1-d1.jsonl"
    tmp_man = dir_salida_d1 / ".manifiesto-lote-f1-d1.jsonl.part"
    tmp_man.write_text(man_texto, encoding="utf-8")
    os.replace(tmp_man, man_ruta)

    telemetria_imgs = oi._estadisticas_descargadas(descargadas)
    por_clase_final = Counter(f["clase"] for f in filas_finales)
    t_reloj = round(time.monotonic() - t_reloj0, 2)
    t_cpu = round(time.process_time() - t_cpu0, 2)
    rss_mb = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2)

    ms_img_reloj = float(tel_vec["latencia"]["media_ms"] or 0.0)
    ms_img_cpu = round(1000.0 * float(tel_vec["segundos_cpu"]) / max(1, len(filas_c2)), 2)
    horas_40k_cpu = round(40000.0 * (ms_img_cpu / 1000.0) / 3600.0, 2)
    horas_20k_cpu = round(20000.0 * (ms_img_cpu / 1000.0) / 3600.0, 2)
    horas_40k_reloj = round(40000.0 * (ms_img_reloj / 1000.0) / 3600.0, 2)

    entrega_d1 = {
        "hito": "F1-D1",
        "conjunto": oi.CONJUNTO,
        "particion_origen": "train",
        "buckets_autor_usados": "0..69 (disjunto de validation y de 70..99)",
        "particion_test_tocada": False,
        "semilla": semilla,
        "base_url_imagenes": BASE_URL_S3,
        "solo_https": True,
        "originales_en_disco": 0,
        "imagenes_candidatas": len(elegidas),
        "imagenes_descargadas": len(descargadas),
        "imagenes_no_disponibles": sum(errores.values()),
        "tasa_aceptacion": round(len(descargadas) / max(1, len(elegidas)), 4),
        "errores_descarga_por_tipo": dict(sorted(errores.items())),
        "autores_unicos_descargados": len(autores_unicos),
        "inventario_licencias": dict(inventario_licencias),
        "recortes_brutos": len(filas_recortes),
        "recortes_finales_post_dedup_interna": len(filas_finales),
        "descartes_dedup_interna": {
            "capa1_exacta": len(desc_c1),
            "capa2_dhash": len(desc_c2),
            "capa3_coseno": len(desc_c3),
        },
        "clases_cubiertas": len(por_clase_final),
        "recortes_por_clase": dict(sorted(por_clase_final.items())),
        "bytes_transferidos_http": presupuesto.consumidos,
        "bytes_guardados_disco_recortes": sum(f["bytes"] for f in filas_finales),
        "segundos_descarga_reloj": t_desc,
        "segundos_totales_reloj": t_reloj,
        "segundos_totales_cpu": t_cpu,
        "memoria_rss_max_mb": rss_mb,
        "fugas_sellados_exactas": 0,
        "privacidad_segunda_opinion_ejecutada": False,
        "deduplicado_frente_a_sellados_k5": False,
        "apto_entrenamiento_definitivo": False,
        "manifiesto_sha256": axiom3.sha256_archivo(man_ruta),
        **telemetria_imgs,
    }

    entrega_d3 = {
        "hito": "F1-D3",
        "extractor": vectorizar_lote.EXTRACTOR_DEFECTO,
        "extractor_sha256": axiom3.sha256_archivo(vectorizar_lote.ARTEFACTO_DEFECTO),
        "espacio": vectorizar_lote.ESPACIO_DEFECTO,
        "lote_produccion": 1,
        "hilos_ort": 1,
        "openimages_f1_d1": {
            "recortes_vectorizados_brutos": len(filas_c2),
            "recortes_finales_post_capa3": len(filas_finales),
            "descartes_capa3_coseno": len(desc_c3),
            "biyeccion_manifiesto_vectores_ok": True,
            "dimension_vector": 384,
            "vectores_finitos": True,
            "cabecera_vectores_sha256": axiom3.sha256_archivo(dir_vec_final / "vectores.json"),
            "npy_sha256": cab_final["npy"]["sha256"],
            "npy_bytes": (dir_vec_final / "vectores.npy").stat().st_size,
            "manifiesto_sha256": entrega_d1["manifiesto_sha256"],
            "telemetria_vectorizacion": tel_vec,
        },
        "presupuesto_cpu_recalculado_real": {
            "ms_por_imagen_cpu_medido": ms_img_cpu,
            "ms_por_imagen_reloj_medido": ms_img_reloj,
            "horas_cpu_estimadas_20000_vistas": horas_20k_cpu,
            "horas_cpu_estimadas_40000_vistas": horas_40k_cpu,
            "horas_reloj_estimadas_40000_vistas": horas_40k_reloj,
            "tope_f1_horas_cpu": 4.0,
            "cabe_40000_vistas_en_un_trabajo_f1": horas_40k_cpu <= 4.0,
        },
        "paridad_completa": "pendiente_evaluador",
        "deduplicado_frente_a_sellados_k5": False,
        "privacidad_segunda_opinion_ejecutada": False,
        "memoria_rss_max_mb": rss_mb,
    }

    (dir_salida_d1 / "entrega-f1-d1.json").write_text(
        json.dumps(entrega_d1, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (dir_salida_d3 / "entrega-f1-d3.json").write_text(
        json.dumps(entrega_d3, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    if publicar_d1_en is not None:
        publicar_d1_en.mkdir(parents=True, exist_ok=True)
        (publicar_d1_en / "entrega-f1-d1.json").write_text(
            json.dumps(entrega_d1, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        (publicar_d1_en / "manifiesto-lote-f1-d1.jsonl").write_text(man_texto, encoding="utf-8")

    if publicar_d3_en is not None:
        publicar_d3_en.mkdir(parents=True, exist_ok=True)
        (publicar_d3_en / "entrega-f1-d3.json").write_text(
            json.dumps(entrega_d3, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    return {"d1": {k: v for k, v in entrega_d1.items() if k != "recortes_por_clase"}, "d3": entrega_d3}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--candidatas",
        type=Path,
        default=RAIZ / "fabrica" / "datos" / "local" / "openimages-v7" / "meta" / "candidatas-train-f1.jsonl",
    )
    ap.add_argument("--limite-imagenes", type=int, default=1200)
    ap.add_argument("--salida-d1", type=Path, default=RAIZ / "fabrica" / "datos" / "salida" / "f1-d1-lote")
    ap.add_argument("--imagenes", type=Path, default=RAIZ / "fabrica" / "datos" / "local" / "openimages-f1-lote")
    ap.add_argument("--salida-d3", type=Path, default=RAIZ / "fabrica" / "datos" / "salida" / "f1-d3-openimages")
    ap.add_argument("--publicar-d1-en", type=Path, default=CARPETA)
    ap.add_argument("--publicar-d3-en", type=Path, default=RAIZ / "fabrica" / "datos" / "vectorizacion")
    args = ap.parse_args()
    res = ejecutar_lote_f1(
        args.candidatas.resolve(),
        args.salida_d1.resolve(),
        args.imagenes.resolve(),
        args.salida_d3.resolve(),
        limite_imagenes=args.limite_imagenes,
        publicar_d1_en=args.publicar_d1_en.resolve() if args.publicar_d1_en else None,
        publicar_d3_en=args.publicar_d3_en.resolve() if args.publicar_d3_en else None,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
