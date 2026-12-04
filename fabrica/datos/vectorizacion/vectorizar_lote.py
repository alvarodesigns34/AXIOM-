"""Motor de vectorización a gran escala, incremental y reanudable en lote 1 (carril antigravity, B5).

Diseñado para generar ~40 000 representaciones visuales en F1 (plan-f1-f2.md) con:
- Extractor de producción dinov2s-q8@1.0.0 (SHA-256 verificado contra base-dinov2s-q8.json).
- Inferencia en lote 1 (idéntica a src/perception/live.ts y A0.2).
- Fragmentación en bloques con checkpoints atómicos (.part + os.replace) y verificación SHA-256 de
  cada fragmento: las interrupciones no repiten trabajo y un fragmento corrupto se detecta y regenera.
- Telemetría completa: extractor_sha256, espacio vectorial, preprocesado exacto, CPU/SIMD/ORT,
  latencia media/p50/p90/p99, memoria RSS máxima y proyección honesta a 40 000 vistas.
- Validación automática contra coordinacion/contratos/vectores.schema.json y rechazo estricto de
  espacios vectoriales incompatibles.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import resource
import sys
import time
from pathlib import Path

import numpy as np
from jsonschema import Draft202012Validator

CARPETA = Path(__file__).resolve().parent
RAIZ = CARPETA.parents[2]
sys.path.insert(0, str(RAIZ / "fabrica" / "comun"))
sys.path.insert(0, str(RAIZ / "fabrica" / "evaluacion"))
import axiom3  # noqa: E402
import vectorizar  # noqa: E402

EXTRACTOR_DEFECTO = "dinov2s-q8@1.0.0"
ESPACIO_DEFECTO = "dinov2s-q8-cls-v1"
ARTEFACTO_DEFECTO = RAIZ / "public" / "models" / "dinov2s-q8.onnx"
RUTA_PRESUPUESTO = RAIZ / "coordinacion" / "presupuesto.json"
ESQUEMA_VECTORES = RAIZ / "coordinacion" / "contratos" / "vectores.schema.json"
LOTE_PRODUCCION = 1
DIMENSION_ESPERADA = 384


def _escribir_json_atomico(ruta: Path, datos: dict) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_suffix(ruta.suffix + ".part")
    tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, ruta)


def _info_entorno() -> dict:
    import onnxruntime as ort
    import PIL

    modelo_cpu = platform.processor() or platform.machine()
    flags: list[str] = []
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.is_file():
        for linea in cpuinfo.read_text(encoding="utf-8", errors="ignore").splitlines():
            if linea.startswith("model name") and ":" in linea:
                modelo_cpu = linea.split(":", 1)[1].strip()
            elif linea.startswith("flags") and ":" in linea:
                todas = set(linea.split(":", 1)[1].split())
                flags = sorted(f for f in ("avx", "avx2", "avx512f", "avx512_vnni", "avx_vnni") if f in todas)
                break
    return {
        "cpu": modelo_cpu,
        "simd": flags,
        "python": platform.python_version(),
        "onnxruntime": ort.__version__,
        "numpy": np.__version__,
        "pillow": PIL.__version__,
    }


def _tope_cpu_fase(ruta_presupuesto: Path = RUTA_PRESUPUESTO) -> tuple[str, float]:
    datos = json.loads(ruta_presupuesto.read_text(encoding="utf-8"))
    fase = datos["fase_actual"]
    info = datos["fases"][fase]
    if not info.get("autorizada"):
        raise PermissionError(f"Fase «{fase}» no autorizada en {ruta_presupuesto}")
    return fase, float(info["max_cpu_horas_por_trabajo"]) * 3600.0


def verificar_compatibilidad_espacio(cabecera_ruta: Path, espacio_esperado: str = ESPACIO_DEFECTO) -> dict:
    """Comprueba que un paquete de vectores pertenece exactamente al espacio esperado y cumple contrato."""
    cabecera = json.loads(cabecera_ruta.read_text(encoding="utf-8"))
    esquema = json.loads(ESQUEMA_VECTORES.read_text(encoding="utf-8"))
    Draft202012Validator(esquema).validate(cabecera)
    if cabecera["espacio"] != espacio_esperado:
        raise ValueError(
            f"Espacio vectorial incompatible: {cabecera['espacio']!r} != {espacio_esperado!r}. "
            "Los espacios vectoriales distintos nunca se mezclan."
        )
    vecs, ids, _ = axiom3.leer_vectores(cabecera_ruta, espacio_esperado)
    normas = np.linalg.norm(vecs, axis=1)
    if not np.isfinite(vecs).all() or (normas < 1e-8).any():
        raise ValueError("El paquete contiene vectores no finitos o de norma nula")
    return {
        "ok": True,
        "espacio": cabecera["espacio"],
        "modelo": cabecera["modelo"],
        "filas": len(ids),
        "dimension": int(vecs.shape[1]),
        "norma_min": round(float(normas.min()), 4),
        "norma_max": round(float(normas.max()), 4),
    }


def _fragmento_valido(dir_frag: Path, meta_frag: dict, ids_esperados: list[str]) -> bool:
    ruta_npy = dir_frag / meta_frag["archivo_npy"]
    ruta_ids = dir_frag / meta_frag["archivo_ids"]
    if not ruta_npy.is_file() or not ruta_ids.is_file():
        return False
    if axiom3.sha256_archivo(ruta_npy) != meta_frag["sha256_npy"]:
        return False
    if axiom3.sha256_archivo(ruta_ids) != meta_frag["sha256_ids"]:
        return False
    ids_guardados = [json.loads(l) for l in ruta_ids.read_text(encoding="utf-8").splitlines() if l.strip()]
    if ids_guardados != ids_esperados:
        return False
    arr = np.load(ruta_npy, mmap_mode="r", allow_pickle=False)
    ok = (
        arr.shape == (len(ids_esperados), DIMENSION_ESPERADA)
        and arr.dtype.str == "<f4"
        and arr.flags.c_contiguous
    )
    del arr
    return ok


def vectorizar_reanudable(
    entradas: list[tuple[str, Path]],
    dir_salida: Path,
    *,
    conjuntos: list[str],
    extractor: str = EXTRACTOR_DEFECTO,
    espacio: str = ESPACIO_DEFECTO,
    artefacto: Path = ARTEFACTO_DEFECTO,
    tam_fragmento: int = 256,
    hilos: int = 1,
    lote: int = LOTE_PRODUCCION,
    max_segundos_cpu: float | None = None,
    max_segundos_reloj_tanda: float | None = None,
    fallar_en_fragmento: int | None = None,
    ruta_presupuesto: Path = RUTA_PRESUPUESTO,
) -> dict:
    """Vectoriza un conjunto de vistas por fragmentos con checkpoints atómicos y fusión verificada."""
    import onnxruntime as ort

    if not entradas:
        raise ValueError("La lista de entradas a vectorizar no puede estar vacía")
    if lote != LOTE_PRODUCCION:
        raise ValueError(f"Por consistencia con producción y A0.2, el lote debe ser {LOTE_PRODUCCION} (recibido {lote})")
    if tam_fragmento < 1:
        raise ValueError(f"tam_fragmento debe ser >= 1, recibido {tam_fragmento}")

    fase, tope_cpu_fase = _tope_cpu_fase(ruta_presupuesto)
    tope_cpu = tope_cpu_fase if max_segundos_cpu is None else min(float(max_segundos_cpu), tope_cpu_fase)

    # Verifica unicidad de IDs antes de gastar cómputo.
    ids_todos = [ident for ident, _ in entradas]
    if len(set(ids_todos)) != len(ids_todos):
        raise ValueError("Existen IDs duplicados en la lista de vistas a vectorizar")

    ficha_modelo = vectorizar.ficha(extractor)
    vectorizar.comprobar_artefacto(ficha_modelo, artefacto)
    extractor_sha = axiom3.sha256_archivo(artefacto)
    cargar = vectorizar.preprocesador(ficha_modelo, "bicubica")
    nombre_entrada = ficha_modelo["interfaz"]["entrada"]["nombre"]
    preproc_exacto = {
        **ficha_modelo["interfaz"]["entrada"]["preprocesado"],
        "filtro_interpolacion": "PIL.Image.Resampling.BICUBIC",
        "espacio_color": "RGB",
        "lote": lote,
        "aumento": "ninguno",
        "normalizada_l2": False,
    }

    dir_salida.mkdir(parents=True, exist_ok=True)
    dir_frag = dir_salida / "fragmentos"
    dir_frag.mkdir(parents=True, exist_ok=True)
    ruta_prog = dir_salida / "progreso_vectorizacion.json"

    progreso = {"extractor_sha256": extractor_sha, "espacio": espacio, "fragmentos": {}}
    if ruta_prog.is_file():
        prev = json.loads(ruta_prog.read_text(encoding="utf-8"))
        if prev.get("espacio") != espacio or prev.get("extractor_sha256") != extractor_sha:
            raise ValueError(
                "El progreso previo pertenece a otro extractor o espacio vectorial; "
                "no se pueden mezclar fragmentos de espacios distintos."
            )
        progreso = prev

    opciones = ort.SessionOptions()
    opciones.intra_op_num_threads = hilos
    opciones.inter_op_num_threads = 1
    sesion: ort.InferenceSession | None = None

    total_fragmentos = (len(entradas) + tam_fragmento - 1) // tam_fragmento
    reutilizados = 0
    corruptos_regenerados = 0
    latencias_ms: list[float] = []
    t_reloj_inicio = time.monotonic()
    t_cpu_inicio = time.process_time()
    cpu_prev_acum = sum(float(m.get("segundos_cpu", 0.0)) for m in progreso["fragmentos"].values())

    for idx_frag in range(total_fragmentos):
        inicio = idx_frag * tam_fragmento
        bloque = entradas[inicio : inicio + tam_fragmento]
        ids_bloque = [ident for ident, _ in bloque]
        clave = f"{idx_frag:05d}"

        meta_prev = progreso["fragmentos"].get(clave)
        if meta_prev is not None:
            if _fragmento_valido(dir_frag, meta_prev, ids_bloque):
                reutilizados += 1
                continue
            corruptos_regenerados += 1

        if fallar_en_fragmento is not None and idx_frag == fallar_en_fragmento:
            raise RuntimeError(f"Interrupción simulada en fragmento {idx_frag} para prueba de reanudación")

        if max_segundos_reloj_tanda is not None and (time.monotonic() - t_reloj_inicio) >= max_segundos_reloj_tanda:
            return {
                "completo": False,
                "parada": "limite_reloj_tanda",
                "fase": fase,
                "extractor": extractor,
                "espacio_vectorial": espacio,
                "fragmentos_completados": len(progreso["fragmentos"]),
                "fragmentos_totales": total_fragmentos,
                "fragmentos_reutilizados": reutilizados,
                "vistas_completadas": sum(int(m.get("filas", 0)) for m in progreso["fragmentos"].values()),
                "vistas_totales": len(entradas),
                "segundos_reloj_tanda": round(time.monotonic() - t_reloj_inicio, 3),
                "segundos_cpu_tanda": round(time.process_time() - t_cpu_inicio, 3),
                "segundos_cpu_acumulados_fragmentos": round(
                    sum(float(m.get("segundos_cpu", 0.0)) for m in progreso["fragmentos"].values()), 3
                ),
                "memoria_rss_max_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2),
            }

        cpu_actual = cpu_prev_acum + (time.process_time() - t_cpu_inicio)
        if cpu_actual >= tope_cpu:
            raise TimeoutError(
                f"Presupuesto de CPU ({tope_cpu:.1f}s) alcanzado en fragmento {idx_frag}/{total_fragmentos}; "
                "el progreso previo queda guardado y es reanudable."
            )

        if sesion is None:
            sesion = ort.InferenceSession(str(artefacto), opciones, providers=["CPUExecutionProvider"])

        t_f0 = time.monotonic()
        t_c0 = time.process_time()
        vectores_bloque = np.empty((len(bloque), DIMENSION_ESPERADA), dtype="<f4")
        for pos, (_, ruta_img) in enumerate(bloque):
            t_i0 = time.monotonic()
            x = np.expand_dims(cargar(ruta_img)[0], axis=0).astype(np.float32)
            out = vectorizar.extraer(ficha_modelo, sesion.run(None, {nombre_entrada: x}))
            vec = np.asarray(out[0], dtype="<f4")
            if vec.shape != (DIMENSION_ESPERADA,) or not np.isfinite(vec).all() or float(np.linalg.norm(vec)) < 1e-8:
                raise ValueError(f"Vector inválido producido para {ruta_img}")
            vectores_bloque[pos] = vec
            latencias_ms.append((time.monotonic() - t_i0) * 1000.0)

        nom_npy = f"frag_{clave}.npy"
        nom_ids = f"frag_{clave}.jsonl"
        tmp_npy = dir_frag / f".{nom_npy}.part"
        with tmp_npy.open("wb") as fh:
            np.save(fh, np.ascontiguousarray(vectores_bloque, dtype="<f4"), allow_pickle=False)
        os.replace(tmp_npy, dir_frag / nom_npy)

        tmp_ids = dir_frag / f".{nom_ids}.part"
        tmp_ids.write_text("".join(json.dumps(i, ensure_ascii=False) + "\n" for i in ids_bloque), encoding="utf-8")
        os.replace(tmp_ids, dir_frag / nom_ids)

        progreso["fragmentos"][clave] = {
            "indice": idx_frag,
            "filas": len(bloque),
            "archivo_npy": nom_npy,
            "archivo_ids": nom_ids,
            "sha256_npy": axiom3.sha256_archivo(dir_frag / nom_npy),
            "sha256_ids": axiom3.sha256_archivo(dir_frag / nom_ids),
            "segundos_reloj": round(time.monotonic() - t_f0, 3),
            "segundos_cpu": round(time.process_time() - t_c0, 3),
        }
        _escribir_json_atomico(ruta_prog, progreso)

    # Fusión ordenada en paquete canónico AXIOM 3.0.
    bloques_finales: list[np.ndarray] = []
    ids_finales: list[str] = []
    for idx_frag in range(total_fragmentos):
        clave = f"{idx_frag:05d}"
        meta = progreso["fragmentos"][clave]
        bloques_finales.append(np.load(dir_frag / meta["archivo_npy"], allow_pickle=False))
        ids_finales.extend(
            json.loads(l)
            for l in (dir_frag / meta["archivo_ids"]).read_text(encoding="utf-8").splitlines()
            if l.strip()
        )
    matriz = np.ascontiguousarray(np.concatenate(bloques_finales, axis=0), dtype="<f4")
    if matriz.shape != (len(entradas), DIMENSION_ESPERADA) or ids_finales != ids_todos:
        raise ValueError("Inconsistencia al fusionar los fragmentos vectorizados")

    cabecera = axiom3.escribir_vectores(
        dir_salida / "vectores",
        matriz,
        ids_finales,
        espacio=espacio,
        modelo=extractor,
        normalizada_l2=False,
        conjuntos=sorted(set(conjuntos)),
        aumento="ninguno",
    )
    verif = verificar_compatibilidad_espacio(dir_salida / "vectores.json", espacio)

    seg_reloj = round(time.monotonic() - t_reloj_inicio, 3)
    seg_cpu = round(time.process_time() - t_cpu_inicio, 3)
    rss_mb = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2)

    if latencias_ms:
        arr_lat = np.asarray(latencias_ms, dtype=np.float64)
        lat_res = {
            "medidas": int(len(arr_lat)),
            "media_ms": round(float(arr_lat.mean()), 2),
            "p50_ms": round(float(np.percentile(arr_lat, 50)), 2),
            "p90_ms": round(float(np.percentile(arr_lat, 90)), 2),
            "p99_ms": round(float(np.percentile(arr_lat, 99)), 2),
            "max_ms": round(float(arr_lat.max()), 2),
        }
        imgs_s = round(1000.0 / float(arr_lat.mean()), 3) if float(arr_lat.mean()) > 0 else 0.0
        proy_40k_h = round((float(arr_lat.mean()) / 1000.0) * 40_000 / 3600.0, 2)
    else:
        lat_res = {"medidas": 0, "media_ms": None, "p50_ms": None, "p90_ms": None, "p99_ms": None, "max_ms": None}
        imgs_s = None
        proy_40k_h = None

    registro_ejecucion = {
        "fragmentos_reutilizados": reutilizados,
        "fragmentos_corruptos_regenerados": corruptos_regenerados,
        "segundos_reloj": seg_reloj,
        "segundos_cpu": seg_cpu,
        "memoria_rss_max_mb": rss_mb,
        "latencia": lat_res,
        "imagenes_por_segundo_medidas": imgs_s,
        "proyeccion_40000_vistas_horas": proy_40k_h,
    }
    ruta_tel = dir_salida / "telemetria.json"
    prev_tel = json.loads(ruta_tel.read_text(encoding="utf-8")) if ruta_tel.is_file() else {}
    historial = list(prev_tel.get("historial_ejecuciones") or [])
    if not historial and prev_tel:
        historial.append(
            {
                "fragmentos_reutilizados": prev_tel.get("fragmentos_reutilizados"),
                "fragmentos_corruptos_regenerados": prev_tel.get("fragmentos_corruptos_regenerados"),
                "segundos_reloj": prev_tel.get("segundos_reloj"),
                "segundos_cpu": prev_tel.get("segundos_cpu"),
                "memoria_rss_max_mb": prev_tel.get("memoria_rss_max_mb"),
                "latencia": prev_tel.get("latencia"),
                "imagenes_por_segundo_medidas": prev_tel.get("imagenes_por_segundo_medidas"),
                "proyeccion_40000_vistas_horas": prev_tel.get("proyeccion_40000_vistas_horas"),
            }
        )
    historial.append(registro_ejecucion)
    primera_frio = prev_tel.get("primera_ejecucion_en_frio")
    if primera_frio is None:
        primera_frio = next((h for h in historial if h.get("fragmentos_reutilizados") == 0), historial[0])

    # Conserva las medidas de la primera ejecución en frío si la ejecución actual solo reutilizó fragmentos.
    efectiva = primera_frio if (reutilizados == total_fragmentos and primera_frio.get("segundos_cpu")) else registro_ejecucion

    cpu_acum_frag = round(sum(float(m.get("segundos_cpu", 0.0)) for m in progreso["fragmentos"].values()), 3)
    reloj_acum_frag = round(sum(float(m.get("segundos_reloj", 0.0)) for m in progreso["fragmentos"].values()), 3)

    telemetria = {
        "completo": True,
        "fase": fase,
        "extractor": extractor,
        "extractor_sha256": extractor_sha,
        "espacio_vectorial": espacio,
        "preprocesado_exacto": preproc_exacto,
        "hilos_ort": hilos,
        "vistas_totales": len(ids_finales),
        "fragmentos_totales": total_fragmentos,
        "fragmentos_reutilizados": reutilizados,
        "fragmentos_corruptos_regenerados": corruptos_regenerados,
        "segundos_reloj": efectiva["segundos_reloj"],
        "segundos_cpu": efectiva["segundos_cpu"],
        "segundos_reloj_acumulados_fragmentos": reloj_acum_frag,
        "segundos_cpu_acumulados_fragmentos": cpu_acum_frag,
        "memoria_rss_max_mb": efectiva["memoria_rss_max_mb"],
        "latencia": efectiva["latencia"],
        "imagenes_por_segundo_medidas": efectiva["imagenes_por_segundo_medidas"],
        "proyeccion_40000_vistas_horas": efectiva["proyeccion_40000_vistas_horas"],
        "primera_ejecucion_en_frio": primera_frio,
        "historial_ejecuciones": historial,
        "verificacion_integridad": verif,
        "cabecera_sha256": axiom3.sha256_archivo(dir_salida / "vectores.json"),
        "entorno": _info_entorno(),
    }
    _escribir_json_atomico(ruta_tel, telemetria)
    return telemetria


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--manifiesto", type=Path, required=True, help="JSONL con campos 'id' (o 'vista_id') y 'ruta' (o 'ruta_png')")
    ap.add_argument("--base-imagenes", type=Path, required=True, help="Directorio base de las rutas del manifiesto")
    ap.add_argument("--salida", type=Path, required=True, help="Directorio de salida del paquete y telemetría")
    ap.add_argument("--conjunto", default="openimages-v7")
    ap.add_argument("--tam-fragmento", type=int, default=256)
    ap.add_argument("--hilos", type=int, default=1)
    ap.add_argument("--max-reloj-tanda-s", type=float, default=None)
    args = ap.parse_args()

    filas = [json.loads(l) for l in args.manifiesto.read_text(encoding="utf-8").splitlines() if l.strip()]
    entradas = [
        (f.get("vista_id") or f["id"], (args.base_imagenes / (f.get("ruta") or f["ruta_png"])).resolve())
        for f in filas
    ]
    res = vectorizar_reanudable(
        entradas,
        args.salida.resolve(),
        conjuntos=[args.conjunto],
        tam_fragmento=args.tam_fragmento,
        hilos=args.hilos,
        max_segundos_reloj_tanda=args.max_reloj_tanda_s,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
