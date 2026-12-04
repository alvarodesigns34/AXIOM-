"""Estudio estratificado de consenso entre maestros locales para F1-D4 (carril antigravity, B6).

Prepara la evaluación rigurosa del consenso entre:
- owlv2-base-patch16-ensemble@1.0.0 (detector de vocabulario abierto local)
- siglip2-base-patch16-224@1.0.0 (clasificador cero-disparo local)

Garantías:
1. En F0 NO se descarga ni se ejecuta ningún peso de maestros: la ejecución local exige autorización
   expresa de F1 ('autorizada: true' y 'autorizacion_propietario') en coordinacion/presupuesto.json.
2. Aislamiento estricto: solo acepta muestras de la partición 'piloto_maestros' (rechaza 'calibracion',
   'desarrollo', 'entrenamiento' y 'test' para evitar contaminación).
3. Veto biométrico y taxonomía cerrada: solo evalúa clases activas de coordinacion/taxonomia/objetos.json.
4. Criterio estadístico A-F1-5 (plan-f1-f2.md §2.5): una clase solo es apta para etiquetado automático si
   alcanza n_consenso >= 100 imágenes independientes Y límite inferior de Wilson 95 % >= 0,90.
5. Parada temprana presupuestaria: si el presupuesto de CPU de F1 (4 h) no alcanza para todas las clases,
   reduce el número de clases evaluadas, pero NUNCA reduce n < 100 por clase.
"""
from __future__ import annotations

import json
import math
import os
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

CARPETA = Path(__file__).resolve().parent
RAIZ = CARPETA.parents[2]
sys.path.insert(0, str(RAIZ / "fabrica" / "comun"))
sys.path.insert(0, str(RAIZ / "fabrica" / "datos" / "pipeline"))
import axiom3  # noqa: E402
import motor  # noqa: E402

MAESTRO_OWLV2 = "owlv2-base-patch16-ensemble@1.0.0"
MAESTRO_SIGLIP2 = "siglip2-base-patch16-224@1.0.0"
RUTA_PRESUPUESTO = RAIZ / "coordinacion" / "presupuesto.json"

N_MIN_WILSON_CLASE = 100
UMBRAL_WILSON_95 = 0.90
Z_95 = 1.959963984540054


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
    """Puerta obligatoria antes de descargar o ejecutar pesos de OWLv2 o SigLIP2-B."""
    lim = motor.exigir_fase_autorizada("F1", ruta_presupuesto=ruta_presupuesto)
    reg_dir = RAIZ / "coordinacion" / "registro" / "modelos"
    fichas = {}
    for nombre_archivo, id_esp in (
        ("antigravity-owlv2-base-patch16-ensemble.json", MAESTRO_OWLV2),
        ("antigravity-siglip2-base-patch16-224.json", MAESTRO_SIGLIP2),
    ):
        ruta = reg_dir / nombre_archivo
        if not ruta.is_file():
            raise FileNotFoundError(f"Falta la ficha de modelo maestro: {ruta}")
        ficha = json.loads(ruta.read_text(encoding="utf-8"))
        if ficha.get("id") != id_esp or not ficha.get("licencia", {}).get("verificada"):
            raise PermissionError(f"Ficha de maestro inválida o licencia no verificada: {nombre_archivo}")
        fichas[id_esp] = ficha
    return {"limites_f1": lim, "maestros_verificados": sorted(fichas)}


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
    """Evalúa el consenso estratificado OWLv2 + SigLIP2-B sobre muestras de piloto_maestros.

    Valida:
    - Todas las muestras pertenecen exclusivamente a 'piloto_maestros' (sin contaminar cal/dev/test).
    - Sin duplicados de image_id dentro de una misma clase (independencia estadística para Wilson).
    - Solo clases activas de coordinacion/taxonomia/objetos.json.
    """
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
    salida: Path,
    *,
    ruta_presupuesto: Path = RUTA_PRESUPUESTO,
) -> dict:
    """Puerta de ejecución real de F1-D4: bloqueada en F0 hasta autorización de F1 en presupuesto.json."""
    auth = exigir_autorizacion_maestros_f1(ruta_presupuesto)
    salida.mkdir(parents=True, exist_ok=True)
    tmp = salida / ".autorizacion_f1_d4.json.part"
    tmp.write_text(json.dumps(auth, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, salida / "autorizacion_f1_d4.json")
    return auth
