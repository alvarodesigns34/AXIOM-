"""Entrada de vectores autorizados, con separación de instancias y procedencia fijada."""
from __future__ import annotations

import json
import re
import sys
import subprocess
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from jsonschema import Draft202012Validator

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plantilla"))
from receta import RAIZ, LOCAL, axiom3, exigir_ruta, leer_json

sys.path.insert(0, str(RAIZ / "fabrica/evaluacion"))
import auditar_f1
import particiones_f1

DESCONOCIDO = "desconocido"
PARTES = ("entrenamiento", "calibracion", "desarrollo")
ESPACIO = "dinov2s-q8-cls-v1"
MODELO = "dinov2s-q8@1.0.0"
HEX = re.compile(r"[0-9a-f]{64}")


@dataclass(frozen=True)
class Paquete:
    vectores: np.ndarray
    filas: tuple[dict, ...]
    identidad: dict

    def indices(self, parte):
        return np.flatnonzero([fila["particion"] == parte for fila in self.filas])


def exigir_fase(fase, objetivo):
    presupuesto = leer_json(RAIZ / "coordinacion/presupuesto.json")
    actual = presupuesto["fases"][fase]
    if presupuesto["fase_actual"] != fase or not actual["autorizada"] or not actual.get("autorizacion_propietario"):
        raise PermissionError(f"{objetivo} real requiere {fase} autorizada en el presupuesto publicado")
    return actual


def _comprobar_fixture(filas, conocidas):
    grupos, hashes = {}, {}
    for f in filas:
        if f["conjunto"] != "fixture" or f["origen"] != "generador":
            raise ValueError("Identidad de fixture incorrecta")
        if f["clase"] not in conocidas | {DESCONOCIDO}:
            raise ValueError("Clase de fixture fuera del vocabulario")
        if f["particion"] == "entrenamiento" and f["clase"] == DESCONOCIDO:
            raise ValueError("Desconocido en ajuste")
        if f["privacidad"].get("apta") is not True or not 0 <= f["privacidad"].get("solape_persona", 1) < .1:
            raise ValueError("Fixture sin control de privacidad")
        if grupos.setdefault(f["grupo"], f["particion"]) != f["particion"]:
            raise ValueError("El grupo sintético cruza particiones")
        if hashes.setdefault(f["sha256"], f["grupo"]) != f["grupo"]:
            raise ValueError("Hash sintético repetido en distintos grupos")
    if len({f["id"] for f in filas}) != len(filas):
        raise ValueError("ID sintético repetido")


def comprobar_filas(filas, conocidas=None, *, fixture=False, clases_maestro=()):
    if {f.get("particion") for f in filas} != set(PARTES):
        raise ValueError("Se requieren entrenamiento, calibración y desarrollo exclusivamente")
    if fixture:
        _comprobar_fixture(filas, conocidas)
        return
    esquema = Draft202012Validator(auditar_f1.CONTRATO)
    hashes, instancias = {}, {}
    activas = {c["id"] for c in axiom3.clases_activas()}
    for f in filas:
        esquema.validate(f)
        if f["clase"] not in activas | {DESCONOCIDO}:
            raise ValueError("La clase no está activa")
        if hashes.setdefault(f["sha256"], f["instancia_fisica"]) != f["instancia_fisica"]:
            raise ValueError("Una huella identifica varias instancias físicas")
        clave = f["instancia_fisica"]
        if instancias.setdefault(clave, f["grupo"]) != f["grupo"]:
            raise ValueError("La instancia física identifica varios grupos de independencia")
        if f["conjunto"] == "core50":
            if (f["particion"] != "entrenamiento" or f["origen_etiqueta"] != "humana-core50"
                    or not f["id"].startswith(f"s{f.get('sesion')}/o{f.get('objeto')}/")):
                raise ValueError("El selector solo admite fotogramas del ajuste autorizado de CORe50")
        else:
            imagen = f.get("imagen", "")
            if not re.fullmatch(r"[a-f0-9]{16}", imagen) or not re.fullmatch(
                re.escape(imagen) + r"#[0-9]+", f["id"]
            ):
                raise ValueError("ImageID e ID de recorte de Open Images incoherentes")
            if f["clase"] == DESCONOCIDO and f["particion"] == "entrenamiento":
                raise ValueError("Desconocido en ajuste")
            if f["particion"] == "entrenamiento":
                origen = f["origen_etiqueta"]
                if not (origen in {"humana-xclick", "humana-activemil"}
                        or (origen == "maestro" and f["clase"] in clases_maestro)):
                    raise ValueError("Etiqueta de ajuste sin evidencia admisible previa")
    auditoria = auditar_f1.auditar(list(filas), con_huellas=False)
    if not auditoria["ok"]:
        raise ValueError(f"El auditor común K3 rechazó las filas: {auditoria['errores']}")


def recepcion_integrada(ruta, objetivo, firmado):
    """Exige la misma recepción en el árbol integrado y en esta revisión del carril."""
    if not re.fullmatch(r"coordinacion/solicitudes/claude-[a-z0-9-]+[.]json", ruta):
        raise ValueError("Ruta de recepción del integrador inválida")
    resultado = subprocess.run(["git", "show", f"origin/axiom3/integracion:{ruta}"],
                               cwd=RAIZ, capture_output=True)
    local = RAIZ / ruta
    if resultado.returncode or not local.is_file() or resultado.stdout != local.read_bytes():
        raise PermissionError("La recepción de Claude debe estar integrada y fusionada en el carril")
    evidencia = json.loads(resultado.stdout)
    if evidencia.get("objetivo") != objetivo or evidencia.get("digests") != firmado:
        raise PermissionError("La recepción del integrador no cubre este objetivo y estos archivos")
    return evidencia


def comprobar_auditoria(informe, manifiesto_sha256, filas):
    exclusiones = informe.get("exclusiones") or {}
    if (informe.get("ok") is not True or informe.get("errores") != {}
            or exclusiones.get("excluir") != [] or exclusiones.get("sin_dhash") != 0
            or exclusiones.get("n_manifiesto") != len(filas)
            or any(exclusiones.get("coincidencias_por_capa", {}).get(c) != 0 for c in ("exacto", "dhash"))
            or informe.get("manifiesto_sha256") != manifiesto_sha256
            or informe.get("filas") != len(filas)
            or informe.get("por_rol") != dict(Counter(f["particion"] for f in filas))):
        raise ValueError("Se requiere informe K3 con huellas sobre el manifiesto y recuentos exactos")


def comprobar_soporte(filas, pliegues):
    for parte, minimo in (("calibracion", pliegues), ("desarrollo", 2)):
        grupos = {f["grupo"] for f in filas if f["particion"] == parte and f["clase"] == DESCONOCIDO}
        if len(grupos) < minimo:
            raise ValueError(f"{parte} requiere {minimo} grupos con desconocidos explícitos y autorizados")


def _jsonl(ruta):
    with ruta.open(encoding="utf-8") as archivo:
        return [json.loads(linea) for linea in archivo]


def cargar_matriz(v, rutas, ids_esperados):
    """Verifica el transporte y abre la matriz en solo lectura."""
    for campo, nombre in (("npy", "vectores.npy"), ("ids", "vectores.jsonl")):
        if v[campo] != {"ruta": nombre, "sha256": axiom3.sha256_archivo(rutas[nombre])}:
            raise ValueError(f"{nombre}: ruta o SHA-256 incorrecto")
    filas_ids = _jsonl(rutas["vectores.jsonl"])
    if any(not isinstance(f, dict) or set(f) != {"id"} or not isinstance(f["id"], str) for f in filas_ids):
        raise ValueError("Índice de vectores inválido")
    orden = [f["id"] for f in filas_ids]
    if orden != list(ids_esperados) or len(orden) != len(set(orden)) or v["filas"] != len(orden):
        raise ValueError("El índice de vectores debe coincidir con el orden exacto del manifiesto")
    x = np.load(rutas["vectores.npy"], mmap_mode="r", allow_pickle=False)
    if x.shape != (len(orden), v["dimension"]) or x.dtype.str != "<f4" or not x.flags.c_contiguous:
        raise ValueError("La matriz no es float32 LE contigua con las dimensiones declaradas")
    for inicio in range(0, len(x), 1024):
        bloque = x[inicio:inicio + 1024]
        normas = np.linalg.norm(bloque, axis=1)
        if not np.isfinite(bloque).all() or not np.isfinite(normas).all() or np.any(normas < 1e-8):
            raise ValueError("CLS nulo o no finito")
    return x, orden


def cargar(carpeta, *, pliegues):
    fase = exigir_fase("F2", "Entrenamiento T1")
    carpeta = exigir_ruta(carpeta, LOCAL)
    ident = exigir_ruta(carpeta / "entrega.json", carpeta)
    if ident.stat().st_size > 64_000:
        raise ValueError("Cabecera de entrega demasiado grande")
    entrega = leer_json(ident)
    if (
        entrega.get("formato") != "axiom-codex-paquete-f2-v2"
        or not re.fullmatch(r"\d+\.\d+\.\d+", entrega.get("version", ""))
        or entrega.get("carril") != "antigravity"
        or entrega.get("particiones_version") != particiones_f1.VERSION
        or not HEX.fullmatch(entrega.get("auditoria_sha256", ""))
    ):
        raise ValueError("Falta identificación o auditoría de la entrega")
    conjuntos = entrega["conjuntos"]
    if (not isinstance(conjuntos, list) or not conjuntos or len(conjuntos) != len(set(conjuntos))
            or set(conjuntos) - {"core50", "openimages-v7"}):
        raise ValueError("Lista de conjuntos inválida")
    rutas = {}
    for nombre in ("auditoria.json", "manifiesto.jsonl", "vectores.json", "vectores.npy", "vectores.jsonl"):
        rutas[nombre] = exigir_ruta(carpeta / nombre, carpeta)
    if "openimages-v7" in conjuntos:
        atribuciones = exigir_ruta(carpeta / "atribuciones.jsonl", carpeta)
        rutas["atribuciones.jsonl"] = atribuciones
        if axiom3.sha256_archivo(atribuciones) != entrega.get("atribuciones_sha256"):
            raise ValueError("El archivo de atribuciones debe estar vinculado a la entrega")
    limites = (int(fase["max_datos_gb"] * 10**9), 256_000_000)
    if sum(r.stat().st_size for r in rutas.values()) > min(limites):
        raise ValueError("El paquete vectorial supera el tope de esta receta")
    if (rutas["auditoria.json"].stat().st_size > 64_000
            or rutas["vectores.json"].stat().st_size > 64_000
            or rutas["manifiesto.jsonl"].stat().st_size > 96_000_000
            or rutas["vectores.jsonl"].stat().st_size > 8_000_000):
        raise ValueError("Metadatos vectoriales demasiado grandes")
    for nombre, campo in (("manifiesto.jsonl", "manifiesto_sha256"), ("vectores.json", "cabecera_sha256"),
                          ("auditoria.json", "auditoria_sha256")):
        if axiom3.sha256_archivo(rutas[nombre]) != entrega[campo]:
            raise ValueError(f"{nombre}: SHA-256 incorrecto")

    digest_entrega = axiom3.sha256_archivo(ident)
    evidencia = recepcion_integrada(entrega.get("recepcion", ""), "F2-T1", {"entrega_sha256": digest_entrega})
    for conjunto in conjuntos:
        axiom3.exigir_uso(conjunto, "entrenamiento")
        if conjunto == "openimages-v7":
            axiom3.exigir_uso(conjunto, "evaluacion")
    auditoria = leer_json(rutas["auditoria.json"])

    v = leer_json(rutas["vectores.json"])
    Draft202012Validator(leer_json(RAIZ / "coordinacion/contratos/vectores.schema.json")).validate(v)
    ficha = leer_json(RAIZ / "coordinacion/registro/modelos/base-dinov2s-q8.json")
    taxonomia = axiom3.taxonomia()
    if (v["espacio"] != ESPACIO or v["modelo"] != MODELO or v["dimension"] != 384
            or not 1 <= v["filas"] <= 100_000 or v["normalizada_l2"] or v.get("aumento") != "ninguno"
            or sorted(v.get("conjuntos", [])) != sorted(conjuntos) or entrega.get("lote") != 1
            or entrega.get("taxonomia") != taxonomia["version"]
            or entrega.get("extractor_sha256") != ficha["artefactos"][0]["sha256"]):
        raise ValueError("El contrato requiere CLS crudo de producción en lote 1 y taxonomía exacta")
    filas = _jsonl(rutas["manifiesto.jsonl"])
    if {f["conjunto"] for f in filas} != set(conjuntos):
        raise ValueError("La entrega y el manifiesto discrepan en los conjuntos usados")
    comprobar_auditoria(auditoria, entrega["manifiesto_sha256"], filas)
    piloto = auditoria.get("piloto") or {}
    clases_maestro = piloto.get("pasan", ()) if piloto.get("umbral_congelado") else ()
    comprobar_filas(filas, clases_maestro=clases_maestro)
    if "openimages-v7" in conjuntos and any(
        f.get("atribucion", "atribuciones.jsonl") != "atribuciones.jsonl"
        for f in filas if f["conjunto"] == "openimages-v7"
    ):
        raise ValueError("Referencia de atribución que no pertenece al paquete")
    comprobar_soporte(filas, pliegues)
    x, _ = cargar_matriz(v, rutas, [f["id"] for f in filas])
    return Paquete(x, tuple(filas), {
        **entrega, "espacio": v["espacio"], "modelo": v["modelo"],
        "entrega_sha256": digest_entrega, "vectores_sha256": v["npy"]["sha256"],
        "recepcion": evidencia,
    })


def distribucion(filas):
    resumen = {}
    for parte in PARTES:
        seleccion = [f for f in filas if f["particion"] == parte]
        resumen[parte] = {
            "filas": dict(sorted(Counter(f["clase"] for f in seleccion).items())),
            "grupos": len({(f["conjunto"], f["grupo"]) for f in seleccion}),
            "instancias_fisicas": len({(f["conjunto"], f.get("instancia_fisica", f["grupo"]))
                                      for f in seleccion}),
        }
    return resumen
