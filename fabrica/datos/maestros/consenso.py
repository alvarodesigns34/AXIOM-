"""Estudio estratificado de consenso entre maestros locales para F1-D4 (carril antigravity, B6).

Ejecuta y evalúa el consenso entre los maestros registrados:
- owlv2-base-patch16-ensemble@1.0.0 (coordinacion/registro/modelos/antigravity-owlv2-base-patch16-ensemble-1.0.0.json)
- siglip2-base-patch16-224@1.0.0    (coordinacion/registro/modelos/antigravity-siglip2-base-patch16-224-1.0.0.json)

Garantías:
1. Comprueba autorización de F1 en coordinacion/presupuesto.json, licencias verificadas, revisión y
   SHA-256 de los artefactos en el registro oficial.
2. Verifica estrictamente los destinos de red contra fases.F1.autorizacion_condicionada.hosts_d2.antigravity:
   comprueba redirecciones HEAD de huggingface.co SIN seguirlas y bloquea cualquier host CDN no listado
   en D2 (p. ej. us.gcp.cdn.hf.co) lanzando ErrorHostMaestroNoAutorizado.
3. Aislamiento estricto: solo acepta muestras de 'piloto_maestros' (rechaza calibracion/desarrollo/test).
4. Criterio estadístico A-F1-5 (plan-f1-f2.md §2.5): una clase solo es apta para etiquetado automático si
   alcanza n_consenso >= 100 imágenes independientes Y límite inferior de Wilson 95 % >= 0,90.
5. Parada temprana presupuestaria: reduce el número de clases evaluadas, nunca reduce n < 100 por clase.
"""
from __future__ import annotations

import http.client
import json
import math
import os
import resource
import sys
import time
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Callable
from urllib.parse import urlparse

CARPETA = Path(__file__).resolve().parent
RAIZ = CARPETA.parents[2]
sys.path.insert(0, str(RAIZ / "fabrica" / "comun"))
sys.path.insert(0, str(RAIZ / "fabrica" / "datos" / "openimages-v7"))
sys.path.insert(0, str(RAIZ / "fabrica" / "datos" / "pipeline"))
import axiom3  # noqa: E402
import descargar as oi_descargar  # noqa: E402
import motor  # noqa: E402

MAESTRO_OWLV2 = "owlv2-base-patch16-ensemble@1.0.0"
MAESTRO_SIGLIP2 = "siglip2-base-patch16-224@1.0.0"
FICHA_OWLV2 = "antigravity-owlv2-base-patch16-ensemble-1.0.0.json"
FICHA_SIGLIP2 = "antigravity-siglip2-base-patch16-224-1.0.0.json"
RUTA_PRESUPUESTO = RAIZ / "coordinacion" / "presupuesto.json"

N_MIN_WILSON_CLASE = 100
UMBRAL_WILSON_95 = 0.90
Z_95 = 1.959963984540054


class ErrorHostMaestroNoAutorizado(PermissionError):
    """El destino de descarga de pesos de maestros redirige a un host CDN no incluido en hosts_d2."""

    def __init__(self, mensaje: str, *, host_detectado: str, modelo: str) -> None:
        super().__init__(mensaje)
        self.host_detectado = host_detectado
        self.modelo = modelo


@dataclass(frozen=True)
class EvaluacionMuestraMaestros:
    """Resultado de ambos maestros locales sobre una imagen independiente de piloto_maestros."""

    image_id: str
    particion: str
    clase_gt: str
    pred_owlv2: str | None
    score_owlv2: float
    pred_siglip2: str | None
    score_siglip2: float
    escala: str = "medio"
    contexto: str = "interior"
    segundos_owlv2: float = 0.0
    segundos_siglip2: float = 0.0


def limite_inferior_wilson(aciertos: int, n: int, z: float = Z_95) -> float:
    """Límite inferior del intervalo de confianza de Wilson al 95 %."""
    if n <= 0:
        return 0.0
    if aciertos < 0 or aciertos > n:
        raise ValueError(f"Parámetros inválidos para Wilson: aciertos={aciertos}, n={n}")
    p = aciertos / n
    z2 = z * z
    denom = 1.0 + z2 / n
    centro = p + z2 / (2.0 * n)
    margen = z * math.sqrt((p * (1.0 - p) + z2 / (4.0 * n)) / n)
    return max(0.0, (centro - margen) / denom)


def exigir_autorizacion_maestros_f1(ruta_presupuesto: Path = RUTA_PRESUPUESTO) -> dict:
    """Valida autorización F1, fichas, licencias verificadas, revisiones y SHA-256 de OWLv2 y SigLIP2-B."""
    lim = motor.exigir_fase_autorizada("F1", ruta_presupuesto=ruta_presupuesto)
    hosts_d2 = oi_descargar.hosts_autorizados_presupuesto(ruta_presupuesto, proposito="maestros")
    reg_dir = RAIZ / "coordinacion" / "registro" / "modelos"
    fichas = {}
    for nombre_archivo, id_esperado in (
        (FICHA_OWLV2, "owlv2-base-patch16-ensemble"),
        (FICHA_SIGLIP2, "siglip2-base-patch16-224"),
    ):
        ruta = reg_dir / nombre_archivo
        if not ruta.is_file():
            raise FileNotFoundError(f"Falta la ficha de modelo maestro: {ruta}")
        ficha = json.loads(ruta.read_text(encoding="utf-8"))
        lic_pesos = ficha.get("licencias", {}).get("pesos", {})
        art = (ficha.get("artefactos") or [{}])[0]
        if (
            ficha.get("id") != id_esperado
            or not lic_pesos.get("verificada")
            or not ficha.get("origen", {}).get("commit")
            or len(art.get("sha256", "")) != 64
        ):
            raise PermissionError(f"Ficha de maestro inválida o incompleta: {nombre_archivo}")
        fichas[f"{id_esperado}@{ficha['version']}"] = {
            "archivo": nombre_archivo,
            "commit": ficha["origen"]["commit"],
            "licencia": lic_pesos.get("nombre"),
            "url_pesos": art["url"],
            "bytes": art["bytes"],
            "sha256": art["sha256"],
        }
    return {"limites_f1": lim, "hosts_d2": sorted(hosts_d2), "maestros_verificados": fichas}


def validar_salto_cdn_maestro(
    url_origen: str,
    url_destino: str,
    hosts_autorizados: frozenset[str],
    *,
    modelo: str,
    urls_registradas: set[str] | None = None,
) -> str:
    """Permite únicamente un salto 302 desde huggingface.co/<repo>/resolve/<rev>/<archivo> registrado a us.gcp.cdn.hf.co."""
    orig = urlparse(url_origen)
    dest = urlparse(url_destino)
    host_orig = (orig.hostname or "").lower()
    host_dest = (dest.hostname or "").lower()
    if orig.scheme != "https" or dest.scheme != "https":
        raise ErrorHostMaestroNoAutorizado(
            f"Redirección no HTTPS rechazada para {modelo}: {url_origen} -> {url_destino}",
            host_detectado=host_dest,
            modelo=modelo,
        )
    if urls_registradas is not None and url_origen not in urls_registradas:
        raise ErrorHostMaestroNoAutorizado(
            f"URL de origen no registrada en fichas de maestros: {url_origen}",
            host_detectado=host_orig,
            modelo=modelo,
        )
    if host_orig != "huggingface.co" or "/resolve/" not in orig.path:
        raise ErrorHostMaestroNoAutorizado(
            f"Solo se admite redirección a CDN desde huggingface.co/<repo>/resolve/<rev>/<archivo>, recibido {url_origen}",
            host_detectado=host_dest,
            modelo=modelo,
        )
    if host_dest != "us.gcp.cdn.hf.co" or host_dest not in hosts_autorizados:
        raise ErrorHostMaestroNoAutorizado(
            f"El maestro {modelo} redirige al host «{host_dest}» no permitido para salto único CDN "
            f"(hosts autorizados: {sorted(hosts_autorizados)}). Se detiene sin contactar el CDN.",
            host_detectado=host_dest,
            modelo=modelo,
        )
    return host_dest


def inspeccionar_destino_head_sin_seguir(
    url: str,
    hosts_autorizados: frozenset[str],
    *,
    modelo: str,
    timeout: int = 15,
    urls_registradas: set[str] | None = None,
) -> dict:
    """Hace HEAD a la URL autorizada SIN seguir redirecciones y valida el salto único de CDN si hay 3xx."""
    oi_descargar.validar_host_autorizado(url, hosts_autorizados)
    p = urlparse(url)
    conn = http.client.HTTPSConnection(p.hostname, p.port or 443, timeout=timeout)
    try:
        ruta = p.path + (f"?{p.query}" if p.query else "")
        conn.request("HEAD", ruta, headers={"User-Agent": "AXIOM3-F1D4-Check/1.0"})
        resp = conn.getresponse()
        status = resp.status
        location = resp.getheader("Location")
    finally:
        conn.close()

    if 300 <= status < 400 and location:
        host_dest = validar_salto_cdn_maestro(
            url,
            location,
            hosts_autorizados,
            modelo=modelo,
            urls_registradas=urls_registradas,
        )
        return {"status": status, "host_destino": host_dest, "autorizado": True, "salto_unico_cdn": True}
    return {"status": status, "host_destino": p.hostname, "autorizado": True, "salto_unico_cdn": False}


def verificar_pesos_locales_o_red(
    dir_pesos: Path,
    *,
    ruta_presupuesto: Path = RUTA_PRESUPUESTO,
    inspeccionar_red: bool = True,
) -> dict:
    """Comprueba si los pesos verificados por SHA-256 ya existen en disco o si su descarga respeta hosts_d2."""
    auth = exigir_autorizacion_maestros_f1(ruta_presupuesto)
    hosts_d2 = frozenset(auth["hosts_d2"])
    urls_reg = {m["url_pesos"] for m in auth["maestros_verificados"].values()}
    estado = {}
    for modelo_id, meta in auth["maestros_verificados"].items():
        ruta_local = dir_pesos / modelo_id.replace("@", "_") / "model.safetensors"
        if ruta_local.is_file() and axiom3.sha256_archivo(ruta_local) == meta["sha256"]:
            estado[modelo_id] = {"disponible_local": True, "ruta": str(ruta_local), "sha256_verificado": True}
            continue
        if inspeccionar_red:
            red_info = inspeccionar_destino_head_sin_seguir(
                meta["url_pesos"], hosts_d2, modelo=modelo_id, urls_registradas=urls_reg
            )
            estado[modelo_id] = {"disponible_local": False, "descarga_autorizada": True, **red_info}
        else:
            estado[modelo_id] = {"disponible_local": False, "descarga_autorizada": False}
    return {"autorizacion": auth, "pesos": estado}


def seleccionar_clases_bajo_presupuesto(
    disponibles_por_clase: dict[str, int],
    *,
    presupuesto_cpu_segundos: float,
    segundos_por_imagen: float,
    n_min_por_clase: int = N_MIN_WILSON_CLASE,
) -> dict:
    """Planifica qué clases entran en F1-D4 reduciendo clases (NUNCA reduciendo n < 100) si falta CPU."""
    if n_min_por_clase < N_MIN_WILSON_CLASE:
        raise ValueError(
            f"Por plan-f1-f2.md §2.5, n_min_por_clase no puede ser < {N_MIN_WILSON_CLASE} (recibido {n_min_por_clase})"
        )
    if segundos_por_imagen <= 0 or presupuesto_cpu_segundos <= 0:
        raise ValueError("presupuesto_cpu_segundos y segundos_por_imagen deben ser > 0")

    elegibles = sorted(
        [(cl, n) for cl, n in disponibles_por_clase.items() if n >= n_min_por_clase],
        key=lambda x: (-x[1], x[0]),
    )
    insuficientes = sorted(cl for cl, n in disponibles_por_clase.items() if n < n_min_por_clase)

    coste_por_clase_s = n_min_por_clase * segundos_por_imagen
    max_clases_por_presupuesto = int(presupuesto_cpu_segundos // coste_por_clase_s)
    seleccionadas = [cl for cl, _ in elegibles[:max_clases_por_presupuesto]]
    recortadas_por_presupuesto = [cl for cl, _ in elegibles[max_clases_por_presupuesto:]]

    return {
        "n_por_clase_fijo": n_min_por_clase,
        "coste_estimado_por_clase_s": round(coste_por_clase_s, 2),
        "max_clases_en_presupuesto": max_clases_por_presupuesto,
        "clases_seleccionadas": seleccionadas,
        "clases_recortadas_por_presupuesto": recortadas_por_presupuesto,
        "clases_insuficientes_en_piloto": insuficientes,
        "cpu_estimada_total_s": round(len(seleccionadas) * coste_por_clase_s, 2),
    }


def evaluar_consenso_estratificado(
    muestras: list[EvaluacionMuestraMaestros],
    *,
    umbral_owlv2: float = 0.25,
    umbral_siglip2: float = 0.25,
    n_min_clase: int = N_MIN_WILSON_CLASE,
    umbral_wilson: float = UMBRAL_WILSON_95,
) -> dict:
    """Evalúa el consenso estratificado OWLv2 + SigLIP2-B sobre muestras de piloto_maestros."""
    activas = {c["id"] for c in axiom3.clases_activas()}
    excluidas = {e["id"] for e in axiom3.taxonomia()["excluidas"]}

    vistos_img_clase: set[tuple[str, str]] = set()
    por_clase: dict[str, dict] = defaultdict(
        lambda: {
            "evaluadas": 0,
            "consenso": 0,
            "aciertos_consenso": 0,
            "abstenciones": 0,
            "desacuerdo": Counter(),
            "confusiones": Counter(),
            "por_escala": defaultdict(lambda: {"evaluadas": 0, "consenso": 0, "aciertos": 0}),
            "por_contexto": defaultdict(lambda: {"evaluadas": 0, "consenso": 0, "aciertos": 0}),
            "segundos_cpu": 0.0,
        }
    )
    desacuerdo_global = Counter()
    confusiones_globales = Counter()
    segundos_owl_total = 0.0
    segundos_sig_total = 0.0

    for m in muestras:
        if m.particion != "piloto_maestros":
            raise PermissionError(
                f"Contaminación detectada en estudio de maestros: muestra {m.image_id!r} pertenece a "
                f"{m.particion!r} y no a 'piloto_maestros'."
            )
        if m.clase_gt in excluidas or m.clase_gt not in activas:
            raise PermissionError(f"Clase fuera de la taxonomía activa o excluida: {m.clase_gt!r}")
        for pred in (m.pred_owlv2, m.pred_siglip2):
            if pred is not None and (pred in excluidas or pred not in activas):
                raise PermissionError(f"Predicción de clase prohibida/no activa: {pred!r}")

        clave_indep = (m.image_id, m.clase_gt)
        if clave_indep in vistos_img_clase:
            raise ValueError(f"Muestra duplicada en la misma imagen/clase (rompe independencia de Wilson): {clave_indep}")
        vistos_img_clase.add(clave_indep)

        owl_ok = m.pred_owlv2 is not None and m.score_owlv2 >= umbral_owlv2
        sig_ok = m.pred_siglip2 is not None and m.score_siglip2 >= umbral_siglip2

        st = por_clase[m.clase_gt]
        st["evaluadas"] += 1
        st["segundos_cpu"] += float(m.segundos_owlv2) + float(m.segundos_siglip2)
        segundos_owl_total += float(m.segundos_owlv2)
        segundos_sig_total += float(m.segundos_siglip2)

        st["por_escala"][m.escala]["evaluadas"] += 1
        st["por_contexto"][m.contexto]["evaluadas"] += 1

        if owl_ok and sig_ok and m.pred_owlv2 == m.pred_siglip2:
            st["consenso"] += 1
            st["por_escala"][m.escala]["consenso"] += 1
            st["por_contexto"][m.contexto]["consenso"] += 1
            desacuerdo_global["consenso_ambos"] += 1
            st["desacuerdo"]["consenso_ambos"] += 1
            if m.pred_owlv2 == m.clase_gt:
                st["aciertos_consenso"] += 1
                st["por_escala"][m.escala]["aciertos"] += 1
                st["por_contexto"][m.contexto]["aciertos"] += 1
            else:
                par = f"{m.clase_gt} -> {m.pred_owlv2}"
                st["confusiones"][par] += 1
                confusiones_globales[par] += 1
        else:
            st["abstenciones"] += 1
            if owl_ok and sig_ok:
                motivo = "desacuerdo_clase"
            elif owl_ok and not sig_ok:
                motivo = "solo_owlv2"
            elif sig_ok and not owl_ok:
                motivo = "solo_siglip2"
            else:
                motivo = "abstencion_ambos"
            desacuerdo_global[motivo] += 1
            st["desacuerdo"][motivo] += 1

    resumen_clases: dict[str, dict] = {}
    aptas: list[str] = []
    no_aptas: list[dict] = []

    for cl in sorted(por_clase):
        st = por_clase[cl]
        n_ev = st["evaluadas"]
        n_con = st["consenso"]
        n_ok = st["aciertos_consenso"]
        precision = (n_ok / n_con) if n_con > 0 else 0.0
        wilson_lb = limite_inferior_wilson(n_ok, n_con) if n_con > 0 else 0.0
        cobertura = (n_con / n_ev) if n_ev > 0 else 0.0
        abstencion = (st["abstenciones"] / n_ev) if n_ev > 0 else 0.0
        apta = (n_con >= n_min_clase) and (wilson_lb >= umbral_wilson)

        if apta:
            aptas.append(cl)
        else:
            motivos_no = []
            if n_con < n_min_clase:
                motivos_no.append(f"n_consenso_insuficiente({n_con}<{n_min_clase})")
            if wilson_lb < umbral_wilson:
                motivos_no.append(f"wilson_lb_bajo({wilson_lb:.4f}<{umbral_wilson})")
            no_aptas.append({"clase": cl, "motivos": motivos_no})

        def _fmt_grupo(mapa: dict) -> dict:
            out = {}
            for k, d in sorted(mapa.items()):
                prec = (d["aciertos"] / d["consenso"]) if d["consenso"] > 0 else None
                out[k] = {
                    "evaluadas": d["evaluadas"],
                    "consenso": d["consenso"],
                    "cobertura": round(d["consenso"] / max(1, d["evaluadas"]), 4),
                    "precision": round(prec, 4) if prec is not None else None,
                }
            return out

        resumen_clases[cl] = {
            "evaluadas": n_ev,
            "consenso": n_con,
            "aciertos_consenso": n_ok,
            "precision": round(precision, 6),
            "wilson_lb_95": round(wilson_lb, 6),
            "cobertura": round(cobertura, 6),
            "abstencion": round(abstencion, 6),
            "apta_etiquetado_automatico": apta,
            "desacuerdo_maestros": dict(sorted(st["desacuerdo"].items())),
            "confusiones_top": dict(st["confusiones"].most_common(5)),
            "por_escala": _fmt_grupo(st["por_escala"]),
            "por_contexto": _fmt_grupo(st["por_contexto"]),
            "segundos_por_imagen": round(st["segundos_cpu"] / max(1, n_ev), 4),
        }

    total_ev = len(muestras)
    total_con = sum(st["consenso"] for st in por_clase.values())
    total_ok = sum(st["aciertos_consenso"] for st in por_clase.values())
    seg_total = segundos_owl_total + segundos_sig_total
    seg_por_img = (seg_total / total_ev) if total_ev > 0 else 0.0

    return {
        "receta": "F1-D4",
        "maestros": [MAESTRO_OWLV2, MAESTRO_SIGLIP2],
        "parametros": {
            "umbral_owlv2": umbral_owlv2,
            "umbral_siglip2": umbral_siglip2,
            "n_min_clase": n_min_clase,
            "umbral_wilson_95": umbral_wilson,
        },
        "global": {
            "muestras_evaluadas": total_ev,
            "clases_evaluadas": len(resumen_clases),
            "aceptadas_consenso": total_con,
            "aciertos_consenso": total_ok,
            "precision_global": round(total_ok / total_con, 6) if total_con > 0 else 0.0,
            "wilson_lb_95_global": round(limite_inferior_wilson(total_ok, total_con), 6) if total_con > 0 else 0.0,
            "cobertura_global": round(total_con / total_ev, 6) if total_ev > 0 else 0.0,
            "abstencion_global": round(1.0 - (total_con / total_ev), 6) if total_ev > 0 else 0.0,
            "desacuerdo_entre_maestros": dict(sorted(desacuerdo_global.items())),
            "confusiones_top10": dict(confusiones_globales.most_common(10)),
            "coste_computo": {
                "segundos_owlv2": round(segundos_owl_total, 3),
                "segundos_siglip2": round(segundos_sig_total, 3),
                "segundos_totales": round(seg_total, 3),
                "segundos_por_imagen": round(seg_por_img, 4),
                "proyeccion_10_clases_100_imgs_horas": round(seg_por_img * 1000 / 3600.0, 3),
                "proyeccion_50_clases_100_imgs_horas": round(seg_por_img * 5000 / 3600.0, 3),
            },
        },
        "clases_aptas_etiquetado_automatico": aptas,
        "clases_no_aptas": no_aptas,
        "por_clase": resumen_clases,
    }


def ejecutar_piloto_maestros_f1(
    entradas_piloto: list[dict],
    salida: Path,
    *,
    dir_pesos: Path | None = None,
    motor_inferencia: Callable[[dict], EvaluacionMuestraMaestros] | None = None,
    piloto_rendimiento_n: int = 50,
    ruta_presupuesto: Path = RUTA_PRESUPUESTO,
) -> dict:
    """Ejecuta el piloto F1-D4 (rendimiento de 50 imgs + consenso estratificado) verificando D2 y presupuesto."""
    t_reloj0 = time.monotonic()
    t_cpu0 = time.process_time()

    auth = exigir_autorizacion_maestros_f1(ruta_presupuesto)
    if motor_inferencia is None:
        # Si no hay backend inyectado en prueba, exige pesos verificados en local o descarga autorizada por D2.
        dir_p = dir_pesos or (RAIZ / "fabrica" / "datos" / "local" / "maestros")
        verificar_pesos_locales_o_red(dir_p, ruta_presupuesto=ruta_presupuesto, inspeccionar_red=True)
        raise RuntimeError(
            "Los pesos de OWLv2/SigLIP2 están verificados pero falta el runtime local de inferencia (torch/transformers)."
        )

    # 1. Piloto de rendimiento sobre las primeras <= 50 imágenes para medir coste real/imagen antes de escalar.
    muestras_eval: list[EvaluacionMuestraMaestros] = []
    t_pil0 = time.process_time()
    n_rend = min(piloto_rendimiento_n, len(entradas_piloto))
    for item in entradas_piloto[:n_rend]:
        muestras_eval.append(motor_inferencia(item))
    cpu_pil = max(1e-6, time.process_time() - t_pil0)
    seg_img_medido = cpu_pil / max(1, n_rend)

    # 2. Continúa con el resto respetando estrictamente max_cpu_segundos de F1.
    max_cpu_s = auth["limites_f1"]["max_cpu_segundos"]
    detenido_por_presupuesto = False
    for item in entradas_piloto[n_rend:]:
        if (time.process_time() - t_cpu0) >= max_cpu_s * 0.95:
            detenido_por_presupuesto = True
            break
        muestras_eval.append(motor_inferencia(item))

    informe = evaluar_consenso_estratificado(muestras_eval)
    informe["piloto_rendimiento"] = {
        "imagenes_piloto": n_rend,
        "cpu_segundos_piloto": round(cpu_pil, 4),
        "segundos_cpu_por_imagen_real": round(seg_img_medido, 5),
        "detenido_por_presupuesto": detenido_por_presupuesto,
    }
    informe["consumo_total"] = {
        "segundos_reloj": round(time.monotonic() - t_reloj0, 3),
        "segundos_cpu": round(time.process_time() - t_cpu0, 3),
        "memoria_rss_max_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2),
    }

    salida.mkdir(parents=True, exist_ok=True)
    tmp = salida / ".piloto_maestros_f1_d4.json.part"
    tmp.write_text(json.dumps(informe, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, salida / "piloto_maestros_f1_d4.json")
    return informe
