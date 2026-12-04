"""Ejecutor real de extremo a extremo de F1-D2 · CORe50 ampliado para E1–E6 y ajuste (carril antigravity).

Cumple docs/axiom3/plan-f1-f2.md §2.1–2.2 y el panel diagnóstico E1–E6 de fabrica/entrenamiento/laboratorio/README.md:
- Exclusión absoluta de sesiones selladas 3, 7, 10 y 11 (verificada contra fotogramas.jsonl y sellado.fugas).
- Composición real de 1 440 fotogramas no sellados:
  * entrenamiento (ajuste + panel): s1, s2, s4, s5, s6 · instancias 1–3 · 8 clases conocidas (sin pelota/rotulador) ·
    30 fotogramas equiespaciados por objeto físico (24 objetos × 30 = 720 fotogramas).
  * calibracion (solo panel diagnóstico E1–E6): s8 · instancias 1–4 · 10 clases · 8/captura = 320 fotogramas.
  * desarrollo (solo panel diagnóstico E1–E6): s9 · instancias 1–4 · 10 clases · 8/captura = 320 fotogramas.
  * desarrollo_i5 (solo panel diagnóstico E1/E2 instancia no vista): s9 · instancia 5 · 10 clases · 8/captura = 80 fotogramas.
- Descarga real por rangos HTTP desde bias.csr.unibo.it verificando 100 % de los SHA-256 contra fotogramas.jsonl.
- Cálculo real de dHash 9×8 LANCZOS (fabrica/evaluacion/huellas.py) para comprobación F1-K5 del evaluador.
- Vectorización real emparejada con dinov2s-q8@1.0.0:
  1. Individual en lote 1 (incremental y reanudable vía vectorizar_lote.py).
  2. Alternativa emparejada en lote 8 (como la reindexación de la app, para E5).
- Conserva intactas las referencias históricas de A0/C3 y A0.2.
"""
from __future__ import annotations

import argparse
import json
import os
import resource
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from jsonschema import Draft202012Validator
from PIL import Image

CARPETA = Path(__file__).resolve().parent
RAIZ = CARPETA.parents[2]
sys.path.insert(0, str(RAIZ / "fabrica" / "comun"))
sys.path.insert(0, str(RAIZ / "fabrica" / "datos" / "core50"))
sys.path.insert(0, str(RAIZ / "fabrica" / "datos" / "vectorizacion"))
sys.path.insert(0, str(RAIZ / "fabrica" / "evaluacion"))
sys.path.insert(0, str(CARPETA))
import axiom3  # noqa: E402
import huellas  # noqa: E402
import motor  # noqa: E402
import preparar as core50_prep  # noqa: E402
import sellado  # noqa: E402
import vectorizar_lote  # noqa: E402

FOTOGRAMAS_JSONL = RAIZ / "fabrica" / "comun" / "core50" / "fotogramas.jsonl"
SESIONES_AJUSTE = frozenset({1, 2, 4, 5, 6})
SESIONES_SELLADAS = frozenset({3, 7, 10, 11})
DESCONOCIDAS = frozenset({"pelota", "rotulador"})
LOTE_ALTERNATIVO_E5 = 8
MAX_BYTES_CORE50_F1 = 160 * 1024 * 1024  # 160 MB (18 MB dir central + ~55 MB para 1440 PNG + margen << 20 GB F1)


def planificar_core50_f1(
    *,
    max_fotogramas_por_objeto_ajuste: int = 30,
    fotogramas_por_captura_eval: int = 8,
    ruta_fotogramas: Path = FOTOGRAMAS_JSONL,
) -> dict:
    """Construye el plan determinista de F1-D2 (1 440 fotogramas no sellados) desde fotogramas.jsonl."""
    axiom3.exigir_uso("core50", "entrenamiento")
    axiom3.exigir_uso("core50", "evaluacion")

    ficha_datos = axiom3.conjunto("core50")
    if ruta_fotogramas == FOTOGRAMAS_JSONL:
        sha_real = axiom3.sha256_archivo(ruta_fotogramas)
        if sha_real != ficha_datos["manifiesto"]["sha256"]:
            raise ValueError(f"SHA-256 de fotogramas.jsonl alterado: {sha_real}")

    mapa_core50 = core50_prep.mapa_clases_core50()
    filas = [
        json.loads(linea)
        for linea in ruta_fotogramas.read_text(encoding="utf-8").splitlines()
        if linea.strip()
    ]
    sellados_ids = axiom3.sellados()
    sellados_prefijos = [p for c, p in axiom3.prefijos_sellados() if c == "core50"]
    hashes_sellados: set[str] = set()

    grupos_ajuste: dict[tuple[str, int], list[dict]] = defaultdict(list)
    grupos_cal: dict[tuple[str, int], list[dict]] = defaultdict(list)
    grupos_dev: dict[tuple[str, int], list[dict]] = defaultdict(list)
    grupos_dev_i5: dict[tuple[str, int], list[dict]] = defaultdict(list)

    for fila in filas:
        sesion = fila["sesion"]
        inst = fila["instancia"]
        clase = fila["clase"]
        id_ = fila["id"]
        sha = fila["sha256"]
        if (
            fila.get("sellado", False)
            or sesion in SESIONES_SELLADAS
            or ("core50", id_) in sellados_ids
            or any(id_.startswith(p) for p in sellados_prefijos)
        ):
            hashes_sellados.add(sha)
            continue

        if sesion in SESIONES_AJUSTE and inst in (1, 2, 3) and clase not in DESCONOCIDAS:
            grupos_ajuste[(clase, inst)].append(fila)
        elif sesion == 8 and inst in (1, 2, 3, 4):
            grupos_cal[(clase, inst)].append(fila)
        elif sesion == 9 and inst in (1, 2, 3, 4):
            grupos_dev[(clase, inst)].append(fila)
        elif sesion == 9 and inst == 5:
            grupos_dev_i5[(clase, inst)].append(fila)

    seleccion: list[dict] = []
    # Ajuste: hasta 30 fotogramas equiespaciados por (clase, instancia) en s1, 2, 4, 5, 6.
    for _, lista in sorted(grupos_ajuste.items()):
        lista.sort(key=lambda r: (r["sesion"], r["id"]))
        if len(lista) <= max_fotogramas_por_objeto_ajuste:
            eleg = lista
        else:
            paso = len(lista) / max_fotogramas_por_objeto_ajuste
            eleg = [lista[int(i * paso)] for i in range(max_fotogramas_por_objeto_ajuste)]
        for r in eleg:
            seleccion.append(
                {
                    **r,
                    "clase_core50": mapa_core50[r["clase"]],
                    "particion": "entrenamiento",
                    "uso_previsto": "ajuste_y_panel_diagnostico",
                }
            )

    # Panel diagnóstico E1–E6 (separado explícitamente del conjunto independiente de selección de candidatos).
    for part, grupos in (
        ("calibracion", grupos_cal),
        ("desarrollo", grupos_dev),
        ("desarrollo_i5", grupos_dev_i5),
    ):
        for _, lista in sorted(grupos.items()):
            lista.sort(key=lambda r: r["id"])
            for r in lista[:fotogramas_por_captura_eval]:
                seleccion.append(
                    {
                        **r,
                        "clase_core50": mapa_core50[r["clase"]],
                        "particion": part,
                        "uso_previsto": "solo_panel_diagnostico_e1_e6",
                    }
                )

    seleccion.sort(key=lambda r: r["id"])
    ids_vistos: set[str] = set()
    shas_vistos: set[str] = set()
    for s in seleccion:
        if s["id"] in ids_vistos or s["sha256"] in shas_vistos:
            raise ValueError(f"Duplicado en plan F1-D2: {s['id']}")
        if (
            s["sesion"] in SESIONES_SELLADAS
            or s["sha256"] in hashes_sellados
            or axiom3.esta_sellado("core50", s["id"], s["sha256"])
        ):
            raise ValueError(f"Fuga sellada en plan F1-D2: {s['id']}")
        ids_vistos.add(s["id"])
        shas_vistos.add(s["sha256"])

    por_part = Counter(s["particion"] for s in seleccion)
    return {
        "receta": "F1-D2",
        "conjunto": "core50",
        "total_fotogramas": len(seleccion),
        "por_particion": dict(sorted(por_part.items())),
        "hashes_sellados_contrastados": len(hashes_sellados),
        "sesiones_selladas_excluidas": sorted(SESIONES_SELLADAS),
        "max_fotogramas_por_objeto_ajuste": max_fotogramas_por_objeto_ajuste,
        "fotogramas_por_captura_eval": fotogramas_por_captura_eval,
        "entradas": seleccion,
    }


def ejecutar_core50_f1(
    salida: Path,
    dir_imagenes: Path | None = None,
    *,
    lote_alternativo: int = LOTE_ALTERNATIVO_E5,
    hilos: int = 1,
    tam_fragmento: int = 240,
    publicar_resumen_en: Path | None = None,
    ruta_presupuesto: Path = motor.RUTA_PRESUPUESTO,
) -> dict:
    """Ejecuta de extremo a extremo F1-D2: descarga real verificada, dHash LANCZOS, lote 1 y lote alternativo E5."""
    t_reloj0 = time.monotonic()
    t_cpu0 = time.process_time()

    motor.exigir_fase_autorizada("F1", ruta_presupuesto=ruta_presupuesto)
    hosts = core50_prep.json.loads(ruta_presupuesto.read_text(encoding="utf-8"))["fases"]["F1"][
        "autorizacion_condicionada"
    ]["hosts_d2"]["antigravity"]
    if "bias.csr.unibo.it" not in hosts:
        raise PermissionError("bias.csr.unibo.it no figura en hosts_d2.antigravity de presupuesto.json")

    plan = planificar_core50_f1()
    seleccion = plan["entradas"]
    dir_imgs = (dir_imagenes or (RAIZ / "fabrica" / "datos" / "local" / "core50-f1-d2")).resolve()
    salida = salida.resolve()
    salida.mkdir(parents=True, exist_ok=True)

    # 1. Descarga real por rangos HTTP + verificación SHA-256 de todos los 1 440 PNG.
    descargados, bytes_http, info_trans = core50_prep.descargar_seleccion(
        seleccion,
        dir_imgs,
        max_bytes_total=MAX_BYTES_CORE50_F1,
        ruta_presupuesto=ruta_presupuesto,
    )

    rutas = [dir_imgs / item["id"] for item in seleccion]
    ids = [item["id"] for item in seleccion]

    # 2. dHash 9x8 LANCZOS (fabrica/evaluacion/huellas.py) para comprobación F1-K5 del evaluador.
    dhashes_hex: list[str] = []
    for ruta in rutas:
        with Image.open(ruta) as im:
            dhashes_hex.append(huellas.a_hex(huellas.dhash(im)))

    # 3. Vectorización real individual (lote 1) usando motor reanudable por fragmentos B5.
    dir_lote1 = salida / "vectores-lote1"
    tel_lote1 = vectorizar_lote.vectorizar_reanudable(
        list(zip(ids, rutas, strict=True)),
        dir_lote1,
        conjuntos=["core50"],
        tam_fragmento=tam_fragmento,
        hilos=hilos,
        lote=1,
        ruta_presupuesto=ruta_presupuesto,
    )
    vecs_l1, ids_l1, cab_l1 = axiom3.leer_vectores(dir_lote1 / "vectores.json", core50_prep.ESPACIO)
    if ids_l1 != ids:
        raise ValueError("Desalineación de IDs tras vectorización lote 1 en F1-D2")

    # 4. Vectorización real alternativa emparejada (lote 8) para E5.
    dir_lote_alt = salida / f"vectores-lote{lote_alternativo}"
    dir_lote_alt.mkdir(parents=True, exist_ok=True)
    vecs_alt, tiempo_alt = core50_prep.vectorizar_originales(rutas, lote=lote_alternativo, hilos=hilos)
    cab_alt = axiom3.escribir_vectores(
        dir_lote_alt / "vectores",
        vecs_alt,
        ids,
        espacio=core50_prep.ESPACIO,
        modelo=core50_prep.EXTRACTOR,
        normalizada_l2=False,
        conjuntos=["core50"],
        aumento="ninguno",
    )
    esquema_vec = json.loads(
        (RAIZ / "coordinacion" / "contratos" / "vectores.schema.json").read_text(encoding="utf-8")
    )
    Draft202012Validator(esquema_vec).validate(cab_alt)

    # Comparación emparejada real lote 1 vs lote alternativo (diagnóstico E5).
    v1_f64 = vecs_l1.astype(np.float64)
    va_f64 = vecs_alt.astype(np.float64)
    cos_emp = np.sum(v1_f64 * va_f64, axis=1) / (np.linalg.norm(v1_f64, axis=1) * np.linalg.norm(va_f64, axis=1))
    diff_comp = np.max(np.abs(v1_f64 - va_f64), axis=1)
    comparacion_e5 = {
        "lote_referencia": 1,
        "lote_alternativo": lote_alternativo,
        "filas": len(ids),
        "coseno_minimo": round(float(cos_emp.min()), 6),
        "coseno_mediana": round(float(np.median(cos_emp)), 6),
        "coseno_p05": round(float(np.percentile(cos_emp, 5)), 6),
        "delta_componente_max": round(float(diff_comp.max()), 4),
        "delta_componente_mediana": round(float(np.median(diff_comp)), 4),
    }

    # 5. Manifiesto F1-D2 con campos F1-D3 (grupo, particion, fuente, dhash) y separación diagnóstico vs ajuste.
    filas_manifiesto: list[dict] = []
    for item, dh, v1, va in zip(seleccion, dhashes_hex, vecs_l1, vecs_alt, strict=True):
        filas_manifiesto.append(
            {
                "conjunto": "core50",
                "id": item["id"],
                "imagen": item["id"],
                "ruta": item["id"],
                "sha256": item["sha256"],
                "dhash": dh,
                "licencia": "CC-BY-4.0",
                "sesion": item["sesion"],
                "instancia": item["instancia"],
                "objeto": item["objeto"],
                "grupo": f"o{item['objeto']}",
                "origen": f"s{item['sesion']}",
                "fuente": "humana_conjunto",
                "clase": item["clase"],
                "clase_core50": item["clase_core50"],
                "particion": item["particion"],
                "uso_previsto": item["uso_previsto"],
                "privacidad": {
                    "apta": True,
                    "solape_persona": 0.0,
                    "interseccion_sensible": False,
                    "metodo": "ficha_conjunto_y_revision_core50",
                },
                "resumen_vector": core50_prep.resumen_vector(v1),
                f"resumen_vector_lote{lote_alternativo}": core50_prep.resumen_vector(va),
            }
        )

    fugas = sellado.fugas(filas_manifiesto)
    if fugas:
        raise ValueError(f"Fugas selladas detectadas en F1-D2: {fugas[:5]}")

    man_ruta = salida / "manifiesto-f1-d2.jsonl"
    man_texto = "".join(json.dumps(f, ensure_ascii=False) + "\n" for f in filas_manifiesto)
    man_tmp = salida / ".manifiesto-f1-d2.jsonl.part"
    man_tmp.write_text(man_texto, encoding="utf-8")
    os.replace(man_tmp, man_ruta)

    # También genera submanifiesto exclusivo de ajuste (720 filas, s1/2/4/5/6, sin s8/s9) para selección limpia.
    filas_ajuste = [f for f in filas_manifiesto if f["particion"] == "entrenamiento"]
    man_aj_ruta = salida / "manifiesto-f1-d2-solo-ajuste.jsonl"
    man_aj_tmp = salida / ".manifiesto-f1-d2-solo-ajuste.jsonl.part"
    man_aj_tmp.write_text("".join(json.dumps(f, ensure_ascii=False) + "\n" for f in filas_ajuste), encoding="utf-8")
    os.replace(man_aj_tmp, man_aj_ruta)

    t_reloj = round(time.monotonic() - t_reloj0, 2)
    t_cpu = round(time.process_time() - t_cpu0, 2)
    rss_mb = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2)

    entrega = {
        "version_paquete": "F1-D2",
        "conjunto": "core50",
        "carril": "antigravity",
        "extractor": core50_prep.EXTRACTOR,
        "extractor_sha256": axiom3.sha256_archivo(core50_prep.ARTEFACTO_EXTRACTOR),
        "espacio": core50_prep.ESPACIO,
        "lote_referencia": 1,
        "lote_alternativo_e5": lote_alternativo,
        "filas": len(filas_manifiesto),
        "filas_solo_ajuste": len(filas_ajuste),
        "filas_por_particion": plan["por_particion"],
        "grupos_fisicos_por_particion": {
            part: len({f["grupo"] for f in filas_manifiesto if f["particion"] == part})
            for part in sorted(plan["por_particion"])
        },
        "clases_por_particion": {
            part: len({f["clase"] for f in filas_manifiesto if f["particion"] == part})
            for part in sorted(plan["por_particion"])
        },
        "separacion_diagnostico_vs_ajuste": (
            "Las particiones calibracion (s8 i1-4), desarrollo (s9 i1-4) y desarrollo_i5 (s9 i5) son "
            "exclusivamente para el panel diagnóstico E1–E6 (comparten objetos físicos con entrenamiento en "
            "sesiones distintas). El archivo manifiesto-f1-d2-solo-ajuste.jsonl contiene únicamente las 720 filas "
            "de entrenamiento (s1,2,4,5,6; instancias 1–3; 8 clases conocidas)."
        ),
        "manifiesto_sha256": axiom3.sha256_archivo(man_ruta),
        "manifiesto_solo_ajuste_sha256": axiom3.sha256_archivo(man_aj_ruta),
        "cabecera_lote1_sha256": axiom3.sha256_archivo(dir_lote1 / "vectores.json"),
        "vectores_lote1_sha256": cab_l1["npy"]["sha256"],
        "cabecera_lote_alternativo_sha256": axiom3.sha256_archivo(dir_lote_alt / "vectores.json"),
        "vectores_lote_alternativo_sha256": cab_alt["npy"]["sha256"],
        "fugas_sellados_exactas": len(fugas),
        "hashes_sellados_contrastados": plan["hashes_sellados_contrastados"],
        "deduplicado_frente_a_sellados_k5": False,
        "nota_k5": "Pendiente de comprobación de exclusiones F1-K5/F1-K2 por el evaluador (dHash 9x8 LANCZOS incluido en cada fila).",
        "comparacion_emparejada_e5": comparacion_e5,
        "transferencia_http": info_trans,
        "telemetria_lote1": tel_lote1,
        "telemetria_lote_alternativo": tiempo_alt,
        "consumo_total": {
            "segundos_reloj": t_reloj,
            "segundos_cpu": t_cpu,
            "memoria_rss_max_mb": rss_mb,
            "archivos_descargados_ejecucion": descargados,
            "bytes_http_ejecucion": bytes_http,
        },
        "referencias_historicas_conservadas": {
            "a0_lote16_manifiesto_sha256": "454cf7bb1700418ba0a0e633cbddac768807be97ea4c80b63fb7a647ae5e2720",
            "a02_lote1_manifiesto_sha256": "5fbe3cef227058775de88888d098dd40998bfc824b76a7653ea0a8f0b5e5cc42",
        },
        "entorno": core50_prep.info_entorno(),
    }

    ent_texto = json.dumps(entrega, ensure_ascii=False, indent=2) + "\n"
    ent_tmp = salida / ".entrega-f1-d2.json.part"
    ent_tmp.write_text(ent_texto, encoding="utf-8")
    os.replace(ent_tmp, salida / "entrega-f1-d2.json")

    if publicar_resumen_en is not None:
        publicar_resumen_en.mkdir(parents=True, exist_ok=True)
        (publicar_resumen_en / "manifiesto-f1-d2.jsonl").write_text(man_texto, encoding="utf-8")
        (publicar_resumen_en / "manifiesto-f1-d2-solo-ajuste.jsonl").write_text(
            man_aj_ruta.read_text(encoding="utf-8"), encoding="utf-8"
        )
        (publicar_resumen_en / "entrega-f1-d2.json").write_text(ent_texto, encoding="utf-8")

    return entrega


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--salida", type=Path, default=RAIZ / "fabrica" / "datos" / "salida" / "core50-f1-d2")
    ap.add_argument("--imagenes", type=Path, default=RAIZ / "fabrica" / "datos" / "local" / "core50-f1-d2")
    ap.add_argument("--lote-alternativo", type=int, default=LOTE_ALTERNATIVO_E5)
    ap.add_argument("--hilos", type=int, default=1)
    ap.add_argument("--tam-fragmento", type=int, default=240)
    ap.add_argument("--publicar-resumen-en", type=Path, default=None)
    args = ap.parse_args()
    res = ejecutar_core50_f1(
        args.salida.resolve(),
        args.imagenes.resolve(),
        lote_alternativo=args.lote_alternativo,
        hilos=args.hilos,
        tam_fragmento=args.tam_fragmento,
        publicar_resumen_en=args.publicar_resumen_en.resolve() if args.publicar_resumen_en else None,
    )
    print(json.dumps({k: v for k, v in res.items() if k != "telemetria_lote1"}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
