"""Motor de planificación y selección estratificada por diversidad (carril antigravity, B1).

Funcionalidades:
1. Particionamiento determinista de Open Images validation mediante sha256(ImageID) % 100:
   - 0..49  -> calibracion
   - 50..74 -> desarrollo
   - 75..99 -> piloto_maestros
   (train -> entrenamiento; test queda estrictamente prohibida porque pertenece a S2 sellado).
2. Análisis de disponibilidad real por categoría aplicando licencia CC BY 2.0, autor no vacío,
   Rotation == 0.0, privacidad conservadora A3.2/A5 (caja sensible inválida descarta la imagen entera)
   y exclusión de sellados.
3. Selección determinista y estratificada priorizando diversidad real (cubetas de escala, relación de
   aspecto, oclusión/truncado y variedad de autores/instancias), evitando concentración excesiva en
   una misma imagen, objeto físico o fotógrafo.
4. Identificación automática de clases subrepresentadas frente a los requisitos de F1 (A-F1-4 y A-F1-5).
5. Generación de planes de descarga auditables (plan_descarga.json) antes de transferir imágenes,
   con comprobación de presupuesto contra coordinacion/presupuesto.json.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

CARPETA = Path(__file__).resolve().parent
RAIZ = CARPETA.parents[2]
sys.path.insert(0, str(RAIZ / "fabrica" / "comun"))
sys.path.insert(0, str(RAIZ / "fabrica" / "datos"))
sys.path.insert(0, str(RAIZ / "fabrica" / "datos" / "deduplicacion"))
sys.path.insert(0, str(RAIZ / "fabrica" / "datos" / "openimages-v7"))
sys.path.insert(0, str(RAIZ / "fabrica" / "evaluacion"))
import axiom3  # noqa: E402
import deduplicar  # noqa: E402
import descargar as oi_descargar  # noqa: E402
import privacidad  # noqa: E402
import sellado  # noqa: E402

RUTA_PRESUPUESTO = RAIZ / "coordinacion" / "presupuesto.json"
MAPEO_OI_JSON = RAIZ / "fabrica" / "datos" / "openimages-v7" / "taxonomia.json"
SEMILLA_DEFECTO = 20261203

# Requisitos del plan F1 (docs/axiom3/plan-f1-f2.md §2.4 y §3).
MIN_CLASES_F1 = 50
MIN_ENTRENAMIENTO_POR_CLASE = 200
MIN_DESARROLLO_POR_CLASE = 30
MIN_CALIBRACION_POR_CLASE = 50
MIN_PILOTO_POR_CLASE = 100

BYTES_MEDIOS_IMAGEN_ESTIMADOS = 220 * 1024  # ~220 KB promedio JPEG Open Images


def asignar_particion_validation(image_id: str, author_profile_url: str | None = None) -> str:
    """Asigna de forma determinista una imagen de Open Images validation a cal/dev/piloto (plan §2.4 v2).

    Clave de reparto (precisión 2026-12-04): sha256(AuthorProfileURL), o sha256(ImageID) si falta autor.
      - 0..49  -> calibracion (50 %)
      - 50..74 -> desarrollo (25 %)
      - 75..99 -> piloto_maestros (25 %)
    """
    if not image_id or not isinstance(image_id, str):
        raise ValueError(f"ImageID inválido para particionamiento: {image_id!r}")
    clave = (author_profile_url or "").strip() or image_id
    cubeta = int(hashlib.sha256(clave.encode("utf-8")).hexdigest(), 16) % 100
    if cubeta < 50:
        return "calibracion"
    if cubeta < 75:
        return "desarrollo"
    return "piloto_maestros"


def asignar_particion(origen_particion: str, image_id: str, author_profile_url: str | None = None) -> str:
    """Mapea la partición de Open Images (train/validation) a su partición de fábrica; veta test."""
    if origen_particion == "test":
        raise PermissionError("La partición 'test' de Open Images está reservada para S2 sellado.")
    if origen_particion == "train":
        return "entrenamiento"
    if origen_particion == "validation":
        return asignar_particion_validation(image_id, author_profile_url)
    raise ValueError(f"Partición origen desconocida: {origen_particion!r}")


def numero_efectivo_autores(conteos_autor: Counter) -> float:
    """Número efectivo de autores (índice inverso de Simpson / Hill orden 2: (sum n)^2 / sum n^2)."""
    total = sum(conteos_autor.values())
    if total <= 0:
        return 0.0
    suma_cuad = sum(c * c for c in conteos_autor.values() if c > 0)
    return round((total * total) / suma_cuad, 4) if suma_cuad > 0 else 0.0


def cubeta_diversidad(caja: tuple[float, float, float, float], fila: dict | None = None) -> dict:
    """Clasifica un recorte por escala, relación de aspecto y contexto (oclusión/truncado)."""
    _, _, w, h = caja
    area = w * h
    if area < 0.05:
        escala = "pequeno"
    elif area < 0.20:
        escala = "medio"
    else:
        escala = "grande"

    relacion = w / max(h, 1e-6)
    if relacion < 0.8:
        aspecto = "vertical"
    elif relacion <= 1.25:
        aspecto = "cuadrado"
    else:
        aspecto = "horizontal"

    fila = fila or {}
    ocluido = "ocluido" if str(fila.get("IsOccluded", "0")) == "1" else "libre"
    truncado = "truncado" if str(fila.get("IsTruncated", "0")) == "1" else "completo"
    return {
        "escala": escala,
        "aspecto": aspecto,
        "oclusion": ocluido,
        "truncado": truncado,
        "clave": f"{escala}|{aspecto}|{ocluido}",
    }


def entropia_normalizada(conteos: Counter) -> float:
    """Entropía de Shannon normalizada en [0, 1] (0 = concentración total, 1 = distribución uniforme)."""
    total = sum(conteos.values())
    if total <= 0 or len(conteos) <= 1:
        return 0.0
    h = -sum((c / total) * math.log2(c / total) for c in conteos.values() if c > 0)
    return round(h / math.log2(len(conteos)), 6)


def cargar_metadatos_csv(ruta_csv: Path, *, particion_esperada: str | None = None) -> dict[str, dict]:
    """Lee un CSV oficial de imágenes de Open Images en streaming devolviendo metadatos por ImageID."""
    meta: dict[str, dict] = {}
    with ruta_csv.open(encoding="utf-8", errors="ignore", newline="") as fh:
        lector = csv.DictReader(fh)
        for fila in lector:
            img_id = (fila.get("ImageID") or "").strip()
            if not img_id:
                continue
            subset = (fila.get("Subset") or "").strip()
            if particion_esperada and subset and subset != particion_esperada:
                continue
            meta[img_id] = {
                "License": (fila.get("License") or "").strip(),
                "Author": (fila.get("Author") or "").strip(),
                "AuthorProfileURL": (fila.get("AuthorProfileURL") or "").strip(),
                "OriginalLandingURL": (fila.get("OriginalLandingURL") or "").strip(),
                "OriginalMD5": (fila.get("OriginalMD5") or "").strip(),
                "OriginalSize": (fila.get("OriginalSize") or "").strip(),
                "Rotation": (fila.get("Rotation") or "").strip(),
                "Subset": subset or (particion_esperada or ""),
            }
    return meta


def analizar_disponibilidad(
    cajas_por_imagen: dict[str, list[dict]],
    meta_imagenes: dict[str, dict],
    mapeo: dict,
    jerarquia: dict,
    *,
    origen_particion: str,
) -> tuple[dict[str, dict[str, list[dict]]], dict]:
    """Evalúa todas las imágenes candidatas aplicando filtros A3.2/A5 y calcula disponibilidad real.

    Devuelve (candidatos_por_particion_y_clase, informe_disponibilidad).
    """
    if origen_particion == "test":
        raise PermissionError("Partición 'test' prohibida en el planificador (reservada a S2 sellado).")

    mid_a_clase: dict[str, str] = {}
    for clase_tax, lista in mapeo["clases_detalle"].items():
        for elem in lista:
            mid_a_clase[elem["mid"]] = clase_tax

    mids_sens_map = mapeo["sensibles"]["mids"]
    mids_sensibles = oi_descargar.expandir_subarbol(jerarquia, set(mids_sens_map.values()))
    mids_rostro = oi_descargar.expandir_subarbol(jerarquia, {mids_sens_map["Human face"]}) if "Human face" in mids_sens_map else set()
    mids_cabeza = oi_descargar.expandir_subarbol(jerarquia, {mids_sens_map["Human head"]}) if "Human head" in mids_sens_map else set()
    mids_matricula = (
        oi_descargar.expandir_subarbol(jerarquia, {mids_sens_map["Vehicle registration plate"]})
        if "Vehicle registration plate" in mids_sens_map
        else set()
    )

    candidatos_ids = [{"conjunto": oi_descargar.CONJUNTO, "id": img_id} for img_id in sorted(cajas_por_imagen)]
    no_sellados, desc_sellados, _ = deduplicar.filtrar_exactos(candidatos_ids)
    ids_limpios = [c["id"] for c in no_sellados]

    descartes = Counter()
    descartes["imagenes_selladas_descartadas"] = len(desc_sellados)
    reg_priv = privacidad.RegistroDescartes()

    # Estructura: candidatos[particion][clase] -> lista de candidatos por imagen (max 1 lista de recortes/imagen/clase)
    candidatos: dict[str, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    autores_por_part_clase: dict[tuple[str, str], set[str]] = defaultdict(set)
    cubetas_por_part_clase: dict[tuple[str, str], Counter] = defaultdict(Counter)
    imagenes_aptas_por_particion: dict[str, set[str]] = defaultdict(set)

    for img_id in ids_limpios:
        meta = meta_imagenes.get(img_id)
        if not meta:
            descartes["imagenes_sin_metadatos"] += 1
            continue
        lic = (meta.get("License") or "").strip()
        autor = (meta.get("Author") or "").strip()
        if not lic:
            descartes["imagenes_sin_licencia_declarada"] += 1
            continue
        if not autor:
            descartes["imagenes_sin_autor"] += 1
            continue
        if lic != oi_descargar.LICENCIA_CC_BY_2:
            descartes["imagenes_sin_cc_by_2"] += 1
            continue
        if not oi_descargar.rotacion_verificada_cero(meta.get("Rotation")):
            descartes["imagenes_rotacion_no_verificada"] += 1
            continue

        filas = cajas_por_imagen[img_id]
        cajas_sensibles: list[privacidad.CajaSensible] = []
        sensible_invalida = False
        for f in filas:
            m = f.get("LabelName", "")
            if m in mids_sensibles:
                caja_s = oi_descargar._parsear_caja_openimages(f)
                if caja_s is None:
                    descartes["cajas_coordenadas_invalidas"] += 1
                    descartes["imagenes_caja_sensible_invalida"] += 1
                    sensible_invalida = True
                    break
                if m in mids_matricula:
                    tipo = "matricula"
                elif m in mids_rostro:
                    tipo = "rostro"
                elif m in mids_cabeza:
                    tipo = "cabeza"
                else:
                    tipo = "persona"
                cajas_sensibles.append(privacidad.CajaSensible(caja_s, tipo=tipo))
        if sensible_invalida:
            continue

        particion = asignar_particion(origen_particion, img_id, meta.get("AuthorProfileURL"))
        recortes_por_clase: dict[str, list[dict]] = defaultdict(list)

        for f in filas:
            m = f.get("LabelName", "")
            if m not in mid_a_clase:
                continue
            if f.get("Confidence") != "1" or f.get("IsGroupOf") == "1" or f.get("IsDepiction") == "1":
                descartes["recortes_grupo_o_dibujo"] += 1
                continue
            caja = oi_descargar._parsear_caja_openimages(f)
            if caja is None:
                descartes["cajas_coordenadas_invalidas"] += 1
                continue
            if min(caja[2], caja[3]) < oi_descargar.LADO_MIN or caja[2] * caja[3] < oi_descargar.AREA_MIN:
                descartes["recortes_pequenos"] += 1
                continue
            clase_tax = mid_a_clase[m]
            res_priv = privacidad.evaluar_recorte(caja, cajas_sensibles, clase=clase_tax, registro=reg_priv)
            if res_priv["descartada"]:
                continue
            div = cubeta_diversidad(caja, f)
            recortes_por_clase[clase_tax].append(
                {
                    "clase": clase_tax,
                    "mid_oi": m,
                    "caja": [round(v, 6) for v in caja],
                    "area": round(caja[2] * caja[3], 6),
                    "diversidad": div,
                    "privacidad": res_priv,
                }
            )

        if not recortes_por_clase:
            descartes["imagenes_sin_recortes_aptos"] += 1
            continue

        imagenes_aptas_por_particion[particion].add(img_id)
        tam_est = int(meta["OriginalSize"]) if str(meta.get("OriginalSize", "")).isdigit() else BYTES_MEDIOS_IMAGEN_ESTIMADOS
        clave_autor = (meta.get("AuthorProfileURL") or "").strip() or autor
        for clase_tax, lista_rec in sorted(recortes_por_clase.items()):
            lista_rec.sort(key=lambda r: (-r["area"], r["caja"]))
            principal = lista_rec[0]
            candidatos[particion][clase_tax].append(
                {
                    "conjunto": oi_descargar.CONJUNTO,
                    "id": img_id,
                    "particion": particion,
                    "particion_origen": origen_particion,
                    "clase": clase_tax,
                    "licencia": "CC-BY-2.0",
                    "licencia_url": lic,
                    "autor": autor,
                    "autor_perfil": clave_autor,
                    "url_origen": meta.get("OriginalLandingURL", ""),
                    "original_md5": meta.get("OriginalMD5", ""),
                    "bytes_estimados": tam_est,
                    "rotacion": 0.0,
                    "tiene_cajas_sensibles": len(cajas_sensibles) > 0,
                    "diversidad_principal": principal["diversidad"],
                    "recortes": lista_rec,
                }
            )
            autores_por_part_clase[(particion, clase_tax)].add(clave_autor)
            cubetas_por_part_clase[(particion, clase_tax)][principal["diversidad"]["clave"]] += 1

    resumen_por_particion: dict[str, dict] = {}
    for part in sorted(candidatos):
        por_clase_stats = {}
        for cl in sorted(candidatos[part]):
            items = candidatos[part][cl]
            n_imgs = len(items)
            n_cajas = sum(len(x["recortes"]) for x in items)
            cont_aut = Counter(x.get("autor_perfil") or x.get("autor", "") for x in items)
            n_autores = len(autores_por_part_clase[(part, cl)])
            cubs = cubetas_por_part_clase[(part, cl)]
            por_clase_stats[cl] = {
                "imagenes_independientes": n_imgs,
                "cajas_aptas": n_cajas,
                "autores_unicos": n_autores,
                "autores_efectivos": numero_efectivo_autores(cont_aut),
                "ratio_autores": round(n_autores / max(1, n_imgs), 4),
                "entropia_diversidad": entropia_normalizada(cubs),
                "cubetas_distintas": len(cubs),
            }
        resumen_por_particion[part] = {
            "imagenes_unicas": len(imagenes_aptas_por_particion[part]),
            "clases_con_ejemplos": len(por_clase_stats),
            "clases_con_30_o_mas": sum(1 for s in por_clase_stats.values() if s["imagenes_independientes"] >= MIN_DESARROLLO_POR_CLASE),
            "clases_con_50_o_mas": sum(1 for s in por_clase_stats.values() if s["imagenes_independientes"] >= MIN_CALIBRACION_POR_CLASE),
            "clases_con_100_o_mas": sum(1 for s in por_clase_stats.values() if s["imagenes_independientes"] >= MIN_PILOTO_POR_CLASE),
            "clases_con_200_o_mas": sum(1 for s in por_clase_stats.values() if s["imagenes_independientes"] >= MIN_ENTRENAMIENTO_POR_CLASE),
            "por_clase": por_clase_stats,
        }

    informe = {
        "conjunto": oi_descargar.CONJUNTO,
        "particion_origen": origen_particion,
        "imagenes_entrada": len(cajas_por_imagen),
        "descartes": dict(sorted(descartes.items())),
        "privacidad": reg_priv.resumen(),
        "por_particion": resumen_por_particion,
    }
    return candidatos, informe


def seleccionar_estratificado_clase(
    candidatos_clase: list[dict],
    objetivo_imagenes: int,
    *,
    semilla: int = SEMILLA_DEFECTO,
    max_por_autor: int = 3,
    max_por_instancia: int = 1,
    max_recortes_por_imagen: int = 1,
    ids_excluidos: set[str] | None = None,
) -> tuple[list[dict], dict]:
    """Selecciona ejemplos de una clase priorizando diversidad de cubetas y autores (<= 3/autor/clase, plan §2.5.5)."""
    if objetivo_imagenes <= 0:
        return [], {"disponibles": len(candidatos_clase), "seleccionadas": 0, "deficit": 0}

    excl = ids_excluidos or set()
    rng = np.random.default_rng(semilla)

    por_cubeta: dict[str, list[dict]] = defaultdict(list)
    for item in sorted(candidatos_clase, key=lambda x: x["id"]):
        if item["id"] in excl:
            continue
        clave = item["diversidad_principal"]["clave"]
        por_cubeta[clave].append(item)

    colas: dict[str, list[dict]] = {}
    for clave in sorted(por_cubeta):
        lista = por_cubeta[clave]
        perm = rng.permutation(len(lista)).tolist()
        colas[clave] = [lista[i] for i in perm]

    conteo_autor: Counter = Counter()
    conteo_instancia: Counter = Counter()
    elegidas: list[dict] = []
    descartadas_concentracion: Counter = Counter()
    claves_activas = sorted(colas)

    while len(elegidas) < objetivo_imagenes and claves_activas:
        siguientes = []
        for clave in claves_activas:
            if len(elegidas) >= objetivo_imagenes:
                break
            cola = colas[clave]
            tomado = False
            while cola:
                cand = cola.pop(0)
                autor = cand.get("autor_perfil") or cand.get("autor", "")
                inst = cand.get("objeto") or cand.get("instancia_fisica")
                if max_por_autor > 0 and autor and conteo_autor[autor] >= max_por_autor:
                    descartadas_concentracion["tope_autor"] += 1
                    continue
                if max_por_instancia > 0 and inst and conteo_instancia[str(inst)] >= max_por_instancia:
                    descartadas_concentracion["tope_instancia_fisica"] += 1
                    continue
                copia = dict(cand)
                copia["recortes"] = list(cand["recortes"][:max_recortes_por_imagen])
                elegidas.append(copia)
                if autor:
                    conteo_autor[autor] += 1
                if inst:
                    conteo_instancia[str(inst)] += 1
                tomado = True
                break
            if cola:
                siguientes.append(clave)
            elif not tomado:
                continue
        claves_activas = siguientes

    elegidas.sort(key=lambda x: x["id"])
    cubetas_sel = Counter(x["diversidad_principal"]["clave"] for x in elegidas)
    autores_sel = len(conteo_autor)
    stats = {
        "disponibles": len(candidatos_clase),
        "objetivo": objetivo_imagenes,
        "seleccionadas": len(elegidas),
        "deficit": max(0, objetivo_imagenes - len(elegidas)),
        "autores_unicos": autores_sel,
        "autores_efectivos": numero_efectivo_autores(conteo_autor),
        "ratio_autores": round(autores_sel / max(1, len(elegidas)), 4),
        "cubetas_cubiertas": len(cubetas_sel),
        "entropia_diversidad": entropia_normalizada(cubetas_sel),
        "descartadas_por_concentracion": dict(sorted(descartadas_concentracion.items())),
    }
    return elegidas, stats


def generar_plan_descarga(
    candidatos_por_particion: dict[str, dict[str, list[dict]]],
    objetivos_por_particion: dict[str, int],
    *,
    semilla: int = SEMILLA_DEFECTO,
    max_por_autor: int = 3,
    max_recortes_por_imagen_clase: int = 1,
    max_clases_por_imagen: int = 3,
    fase_objetivo: str = "F0",
    ruta_presupuesto: Path = RUTA_PRESUPUESTO,
) -> dict:
    """Construye un plan de descarga verificable ANTES de transferir imágenes, validando solapes y presupuesto."""
    pres_doc = json.loads(ruta_presupuesto.read_text(encoding="utf-8"))
    if fase_objetivo not in pres_doc["fases"]:
        raise ValueError(f"Fase desconocida en presupuesto.json: {fase_objetivo!r}")
    info_fase = pres_doc["fases"][fase_objetivo]
    max_datos_gb = float(info_fase.get("max_datos_gb") or 0)
    tope_fase_bytes = int(max_datos_gb * 1024 * 1024 * 1024)

    # Acumula imágenes únicas por partición para evitar solapes y contar bytes reales sin duplicar imágenes.
    imagenes_plan: dict[str, dict[str, dict]] = defaultdict(dict)
    cobertura: dict[str, dict] = {}
    subrepresentadas: dict[str, list[dict]] = {}
    ids_globales_por_particion: dict[str, set[str]] = defaultdict(set)

    for idx_p, part in enumerate(sorted(objetivos_por_particion)):
        objetivo = int(objetivos_por_particion[part])
        clases_disp = candidatos_por_particion.get(part, {})
        cobertura[part] = {}
        subrepresentadas[part] = []
        usos_imagen: Counter = Counter()

        for idx_c, clase in enumerate(sorted(clases_disp)):
            sem_local = semilla + idx_p * 10_000 + idx_c * 31
            ids_saturadas = {img_id for img_id, n in usos_imagen.items() if n >= max_clases_por_imagen}
            sel, st = seleccionar_estratificado_clase(
                clases_disp[clase],
                objetivo,
                semilla=sem_local,
                max_por_autor=max_por_autor,
                max_recortes_por_imagen=max_recortes_por_imagen_clase,
                ids_excluidos=ids_saturadas,
            )
            cobertura[part][clase] = st
            if st["deficit"] > 0:
                subrepresentadas[part].append(
                    {
                        "clase": clase,
                        "disponibles": st["disponibles"],
                        "seleccionadas": st["seleccionadas"],
                        "objetivo": objetivo,
                        "deficit": st["deficit"],
                    }
                )
            for item in sel:
                img_id = item["id"]
                usos_imagen[img_id] += 1
                ids_globales_por_particion[part].add(img_id)
                if img_id not in imagenes_plan[part]:
                    imagenes_plan[part][img_id] = {
                        "conjunto": item["conjunto"],
                        "id": img_id,
                        "particion": part,
                        "particion_origen": item["particion_origen"],
                        "licencia": item["licencia"],
                        "licencia_url": item["licencia_url"],
                        "autor": item["autor"],
                        "url_origen": item["url_origen"],
                        "original_md5": item["original_md5"],
                        "bytes_estimados": item["bytes_estimados"],
                        "rotacion": 0.0,
                        "tiene_cajas_sensibles": item["tiene_cajas_sensibles"],
                        "clases": [],
                        "recortes": [],
                    }
                reg_img = imagenes_plan[part][img_id]
                if clase not in reg_img["clases"]:
                    reg_img["clases"].append(clase)
                reg_img["recortes"].extend(item["recortes"])

    # Verifica ausencia estricta de solapes de ImageID entre particiones.
    solapes: list[dict] = []
    partes = sorted(ids_globales_por_particion)
    for i in range(len(partes)):
        for j in range(i + 1, len(partes)):
            cruce = sorted(ids_globales_por_particion[partes[i]] & ids_globales_por_particion[partes[j]])
            if cruce:
                solapes.append({"par": [partes[i], partes[j]], "total": len(cruce), "muestra": cruce[:5]})
    if solapes:
        raise ValueError(f"Solape de ImageID entre particiones detectado en el plan: {solapes}")

    entradas_plan: list[dict] = []
    licencias = Counter()
    autores_unicos: set[str] = set()
    bytes_imagenes_est = 0
    for part in sorted(imagenes_plan):
        for img_id in sorted(imagenes_plan[part]):
            reg = imagenes_plan[part][img_id]
            reg["clases"].sort()
            entradas_plan.append(reg)
            licencias[reg["licencia"]] += 1
            if reg["autor"]:
                autores_unicos.add(reg["autor"])
            bytes_imagenes_est += int(reg["bytes_estimados"])

    fugas = sellado.fugas(entradas_plan)
    if fugas:
        raise ValueError(f"Fugas selladas detectadas en el plan de descarga: {fugas[:5]}")

    cumple_presupuesto_fase = (tope_fase_bytes > 0) and (bytes_imagenes_est <= tope_fase_bytes)
    clases_cumplen_por_particion = {
        part: sum(1 for st in cobertura[part].values() if st["deficit"] == 0)
        for part in cobertura
    }

    return {
        "version": 1,
        "conjunto": oi_descargar.CONJUNTO,
        "fase_objetivo": fase_objetivo,
        "fase_autorizada_actualmente": bool(info_fase.get("autorizada")),
        "semilla": semilla,
        "parametros": {
            "objetivos_por_particion": objetivos_por_particion,
            "max_por_autor": max_por_autor,
            "max_recortes_por_imagen_clase": max_recortes_por_imagen_clase,
            "max_clases_por_imagen": max_clases_por_imagen,
        },
        "resumen": {
            "imagenes_unicas_totales": len(entradas_plan),
            "recortes_totales": sum(len(e["recortes"]) for e in entradas_plan),
            "imagenes_por_particion": {p: len(imagenes_plan[p]) for p in sorted(imagenes_plan)},
            "clases_que_alcanzan_objetivo": clases_cumplen_por_particion,
            "autores_unicos": len(autores_unicos),
            "licencias": dict(sorted(licencias.items())),
            "bytes_imagenes_estimados": bytes_imagenes_est,
            "tope_fase_bytes": tope_fase_bytes,
            "cabe_en_presupuesto_fase": cumple_presupuesto_fase,
            "solapes_entre_particiones": 0,
            "fugas_sellados": 0,
        },
        "cobertura_por_particion": cobertura,
        "clases_subrepresentadas": subrepresentadas,
        "entradas": entradas_plan,
    }


def escribir_json_atomico(ruta: Path, datos: dict) -> str:
    """Escribe un archivo JSON mediante fichero temporal y os.replace, devolviendo su SHA-256."""
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_suffix(ruta.suffix + ".part")
    tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, ruta)
    return axiom3.sha256_archivo(ruta)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cajas-csv", type=Path, required=True, help="CSV de cajas de Open Images")
    ap.add_argument("--imagenes-csv", type=Path, required=True, help="CSV de metadatos de imágenes de Open Images")
    ap.add_argument("--jerarquia-json", type=Path, required=True, help="JSON de jerarquía oficial de 600 clases")
    ap.add_argument("--particion-origen", default="validation", choices=("train", "validation"))
    ap.add_argument("--objetivo", type=int, default=30, help="Objetivo de imágenes independientes por clase")
    ap.add_argument("--fase-objetivo", default="F1", choices=("F0", "F1", "F2"))
    ap.add_argument("--semilla", type=int, default=SEMILLA_DEFECTO)
    ap.add_argument("--truncado", action="store_true", help="Marcar si el CSV de cajas es un prefijo truncado")
    ap.add_argument("--salida", type=Path, required=True, help="Directorio de salida del plan e informe")
    args = ap.parse_args()

    mapeo = json.loads(MAPEO_OI_JSON.read_text(encoding="utf-8"))
    jerarquia = json.loads(args.jerarquia_json.read_text(encoding="utf-8"))
    cajas = oi_descargar.leer_cajas_prefijo(args.cajas_csv, truncado=args.truncado)
    meta = cargar_metadatos_csv(args.imagenes_csv, particion_esperada=args.particion_origen)

    candidatos, informe_disp = analizar_disponibilidad(
        cajas, meta, mapeo, jerarquia, origen_particion=args.particion_origen
    )
    if args.particion_origen == "train":
        objetivos = {"entrenamiento": args.objetivo}
    else:
        objetivos = {
            "calibracion": max(args.objetivo, MIN_CALIBRACION_POR_CLASE),
            "desarrollo": args.objetivo,
            "piloto_maestros": MIN_PILOTO_POR_CLASE,
        }
    plan = generar_plan_descarga(
        candidatos, objetivos, semilla=args.semilla, fase_objetivo=args.fase_objetivo
    )
    escribir_json_atomico(args.salida / "disponibilidad.json", informe_disp)
    escribir_json_atomico(args.salida / "plan_descarga.json", plan)
    print(json.dumps({"disponibilidad": informe_disp["por_particion"], "plan": plan["resumen"]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
