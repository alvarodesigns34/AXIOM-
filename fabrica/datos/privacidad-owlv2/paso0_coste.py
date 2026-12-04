"""Paso 0 prerregistrado de F1-P1 (docs/axiom3/plan-f1-f2.md §6.3): medición real de coste CPU de OWLv2.

- Usa la población exacta de §6.3: 11 525 filas / 10 493 imágenes únicas de las 29 clases certificables
  (paquete b4756bd sin zapato ni guitarra, más desconocidos).
- Selecciona las 50 imágenes con `random.Random(20261209).sample(sorted(imagenes), 50)` y las descarga
  estrictamente en memoria desde S3 (0 originales en disco).
- Consultas fijas de §6.3 (7):
  "a photo of a person", "a human face", "a human head", "a human leg",
  "a human foot", "a human arm", "a human torso".
- Verifica `torch.cuda.is_available() is False` y SHA-256 de `model.safetensors` (`e1e130b9...`) antes de cargar
  con `local_files_only=True, trust_remote_code=False`.
- Mide las 50 imágenes completas en 480 px (la resolución mínima autorizada en §6.3) y una submuestra de 5 imágenes
  en 640, 768 y 960 px para documentar la curva completa de coste sin malgastar > 45 min CPU en 960 px.
- Aplica la regla de parada de §6.3: si ni a 480 px cabe en <= 4 h CPU con 25 % de margen (<= 3,0 h CPU para
  10 493 imágenes), se para y se informa sin trocear.
"""
from __future__ import annotations

import io
import json
import os
import random
import resource
import sys
import time
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image

CARPETA = Path(__file__).resolve().parent
RAIZ = CARPETA.parents[2]
sys.path.insert(0, str(RAIZ / "fabrica" / "comun"))
sys.path.insert(0, str(RAIZ / "fabrica" / "datos" / "maestros"))
sys.path.insert(0, str(RAIZ / "fabrica" / "datos" / "openimages-v7"))
import axiom3  # noqa: E402
import descargar as oi  # noqa: E402
import descargar_owlv2 as dowl  # noqa: E402
import evaluar_privacidad_owlv2_f1 as ev  # noqa: E402
import fabricar_v2_f1 as fab  # noqa: E402

CONSULTAS_6_3 = [
    "a photo of a person",
    "a human face",
    "a human head",
    "a human leg",
    "a human foot",
    "a human arm",
    "a human torso",
]
SEMILLA_6_3 = 20261209
RUTA_MANIFIESTO = RAIZ / "fabrica" / "datos" / "openimages-v7" / "manifiesto-t1-36clases.jsonl"
TOPE_CPU_HORAS_CON_MARGEN = 3.0  # 4 h CPU con 25 % de margen (§6.3)


def obtener_poblacion_29() -> tuple[int, dict[str, str]]:
    """Devuelve (n_filas, mapa image_id -> subset) de la población exacta §6.3 (29 clases + desconocidos)."""
    filas = [json.loads(l) for l in RUTA_MANIFIESTO.read_text(encoding="utf-8").splitlines() if l.strip()]
    cpr = Counter((f["particion"], f["clase"]) for f in filas)
    clases_29 = {
        c for c in {f["clase"] for f in filas if f["clase"] != "desconocido"}
        if c not in ("zapato", "guitarra") and cpr[("entrenamiento", c)] >= 200 and cpr[("desarrollo", c)] >= 30
    }
    assert len(clases_29) == 29, f"Esperadas 29 clases, obtenidas {len(clases_29)}"
    pob = [f for f in filas if f["clase"] in clases_29 or f["clase"] == "desconocido"]
    mapa_subset = {}
    for f in pob:
        mapa_subset[f["imagen"]] = "validation" if f["fuente"] == "openimages-v7-validation" else "train"
    return len(pob), mapa_subset


def main() -> None:
    n_filas, mapa_subset = obtener_poblacion_29()
    imgs_ord = sorted(mapa_subset)
    n_imgs_tot = len(imgs_ord)
    muestra_50 = random.Random(SEMILLA_6_3).sample(imgs_ord, 50)

    oi.exigir_condiciones_openimages("train", 1)
    hosts_d2 = oi.hosts_autorizados_presupuesto(proposito="datos")
    oi.validar_host_autorizado(fab.BASE_URL_S3, hosts_d2, esquemas_permitidos=oi.ESQUEMAS_SOLO_HTTPS)
    presupuesto = oi.PresupuestoBytes(200 * 1024 * 1024)

    # Descargar las 50 originales estrictamente en memoria (0 archivos a disco)
    imagenes_mem: list[tuple[str, Image.Image]] = []
    errores_dl = 0
    for img_id in muestra_50:
        cuerpo, err, _, _ = fab._descargar_bytes_s3(
            img_id,
            mapa_subset[img_id],
            presupuesto=presupuesto,
            hosts_d2=hosts_d2,
            max_bytes_imagen=oi.MAX_BYTES_POR_IMAGEN,
        )
        if cuerpo is None:
            errores_dl += 1
            continue
        im = Image.open(io.BytesIO(cuerpo)).convert("RGB")
        im.load()
        imagenes_mem.append((img_id, im))

    torch, proc, modelo = ev._verificar_y_cargar_owlv2(dowl.DIR_DESTINO_DEFECTO, hilos=2)
    # Precomputar también tiempo de texto para reporte transparente
    mediciones = {}
    planes = [(480, len(imagenes_mem)), (640, 5), (768, 5), (960, 5)]

    for sz, n_eval in planes:
        t_rel_list: list[float] = []
        t_cpu_list: list[float] = []
        for _, im in imagenes_mem[:n_eval]:
            t0 = time.monotonic()
            tc0 = time.process_time()
            inp = proc(text=[CONSULTAS_6_3], images=im, return_tensors="pt", size={"height": sz, "width": sz})
            with torch.no_grad():
                _ = modelo(**inp, interpolate_pos_encoding=(sz != 960))
            t_rel_list.append(time.monotonic() - t0)
            t_cpu_list.append(time.process_time() - tc0)
        med_rel = float(np.mean(t_rel_list))
        med_cpu = float(np.mean(t_cpu_list))
        proy_h_cpu = (med_cpu * n_imgs_tot) / 3600.0
        proy_h_rel = (med_rel * n_imgs_tot) / 3600.0
        mediciones[str(sz)] = {
            "resolucion_px": sz,
            "parches": (sz // 16) ** 2,
            "imagenes_medidas": n_eval,
            "media_s_reloj": round(med_rel, 3),
            "media_s_cpu": round(med_cpu, 3),
            "p50_s_cpu": round(float(np.percentile(t_cpu_list, 50)), 3),
            "p90_s_cpu": round(float(np.percentile(t_cpu_list, 90)), 3),
            "proyeccion_10493_horas_cpu": round(proy_h_cpu, 2),
            "proyeccion_10493_horas_reloj": round(proy_h_rel, 2),
            "cabe_en_4h_con_25pct_margen": proy_h_cpu <= TOPE_CPU_HORAS_CON_MARGEN,
            "cabe_en_4h_sin_margen": proy_h_cpu <= 4.0,
        }

    rss_mb = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2)
    cabe_alguna = any(m["cabe_en_4h_con_25pct_margen"] for m in mediciones.values())

    informe = {
        "hito": "F1-P1",
        "paso": "paso_0_coste",
        "protocolo": "docs/axiom3/plan-f1-f2.md §6.3",
        "modelo": "owlv2-base-patch16-ensemble@1.0.0",
        "repo": dowl.REPO,
        "revision": dowl.REVISION,
        "safetensors_sha256": dowl.SHA256_SAFETENSORS,
        "lockfile_dependencias": "fabrica/datos/maestros/requirements-owlv2.lock",
        "lockfile_sha256": axiom3.sha256_archivo(RAIZ / "fabrica" / "datos" / "maestros" / "requirements-owlv2.lock"),
        "consultas_fijas": CONSULTAS_6_3,
        "semilla_muestra": SEMILLA_6_3,
        "poblacion_objetivo": {
            "filas": n_filas,
            "imagenes_unicas": n_imgs_tot,
        },
        "muestra_descargada_en_memoria": len(imagenes_mem),
        "errores_descarga": errores_dl,
        "originales_en_disco": 0,
        "bytes_http_consumidos": presupuesto.consumidos,
        "entorno": {
            "cpu_hilos_torch": 2,
            "cuda_disponible": False,
            "torch": torch.__version__,
            "memoria_rss_max_mb": rss_mb,
        },
        "tope_cpu_horas_con_25pct_margen": TOPE_CPU_HORAS_CON_MARGEN,
        "mediciones_por_resolucion": mediciones,
        "decision_paso_0": "continuar_paso_1" if cabe_alguna else "parada_obligatoria_presupuesto_6_3",
        "motivo_parada": (
            None
            if cabe_alguna
            else (
                f"Ni a la resolución mínima autorizada (480 px) cabe OWLv2 en un trabajo de <= 4 h CPU "
                f"(con 25 % margen = 3,0 h): medido {mediciones['480']['media_s_cpu']} s CPU/img en 50 imágenes -> "
                f"{mediciones['480']['proyeccion_10493_horas_cpu']} h CPU para {n_imgs_tot} imágenes "
                f"(960 px: {mediciones['960']['proyeccion_10493_horas_cpu']} h CPU). "
                "Conforme a §6.3, se para antes del paso 1 y no se trocea para eludir el límite."
            )
        ),
    }

    ruta_out = CARPETA / "paso0-coste.json"
    tmp = ruta_out.with_suffix(".json.part")
    tmp.write_text(json.dumps(informe, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, ruta_out)
    print(json.dumps(informe, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
