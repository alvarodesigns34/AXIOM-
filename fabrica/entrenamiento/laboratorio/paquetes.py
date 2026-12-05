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
FICHA = "base-dinov2s-q8.json"
# Plan 0.6.0: la cabeza T1 puede leer la media de parches del mismo extractor (espacio propio). La memoria del
# usuario sigue en el CLS. Se elige una sola vez por proceso, antes de cargar o regenerar vectores.
REPRESENTACIONES = {
    "cls": ("dinov2s-q8-cls-v1", "dinov2s-q8@1.0.0", "base-dinov2s-q8.json"),
    "media": ("dinov2s-q8-media-v1", "dinov2s-q8-media@1.0.0", "base-dinov2s-q8-media.json"),
    "dinov2b-cls": ("dinov2b-q8-cls-v1", "dinov2b-q8-cls@1.0.0", "codex-dinov2b-q8-cls-1.0.0.json"),
    "dinov2b-media": ("dinov2b-q8-media-v1", "dinov2b-q8-media@1.0.0", "codex-dinov2b-q8-media-1.0.0.json"),
}


def usar_representacion(nombre):
    global ESPACIO, MODELO, FICHA
    if nombre not in REPRESENTACIONES:
        raise ValueError(f"Representación desconocida: {nombre}")
    ESPACIO, MODELO, FICHA = REPRESENTACIONES[nombre]
HEX = re.compile(r"[0-9a-f]{64}")


def ficha_extractor():
    return leer_json(RAIZ / "coordinacion/registro/modelos" / FICHA)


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
            # Desde el plan 0.7.0, un desconocido de entrenamiento solo sirve como negativo del lineal
            # (ejecutar.py lo aparta del vocabulario). Debe venir de una caja humana, como el resto del ajuste.
            if f["particion"] == "entrenamiento":
                origen = f["origen_etiqueta"]
                if not (origen in {"humana-xclick", "humana-activemil"}
                        or (origen == "maestro" and f["clase"] in clases_maestro)):
                    raise ValueError("Etiqueta de ajuste sin evidencia admisible previa")
    auditoria = auditar_f1.auditar(list(filas), con_huellas=False)
    if not auditoria["ok"]:
        raise ValueError(f"El auditor común K3 rechazó las filas: {auditoria['errores']}")


def recepcion_integrada(ruta, objetivo, firmado=None):
    """Exige la misma recepción en el árbol integrado y en esta revisión del carril."""
    if not re.fullmatch(r"coordinacion/solicitudes/claude-[a-z0-9-]+[.]json", ruta):
        raise ValueError("Ruta de recepción del integrador inválida")
    resultado = subprocess.run(["git", "show", f"origin/axiom3/integracion:{ruta}"],
                               cwd=RAIZ, capture_output=True)
    local = RAIZ / ruta
    if resultado.returncode or not local.is_file() or resultado.stdout != local.read_bytes():
        raise PermissionError("La recepción de Claude debe estar integrada y fusionada en el carril")
    evidencia = json.loads(resultado.stdout)
    if evidencia.get("objetivo") != objetivo or (firmado is not None and evidencia.get("digests") != firmado):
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


def cargar(carpeta, *, pliegues, recepcion=None, recortes=None):
    fase = exigir_fase("F2", "Entrenamiento T1")
    carpeta = exigir_ruta(carpeta, LOCAL)
    if recepcion is None:
        raise PermissionError("Indica la recepción integrada del registro regenerable de T1")
    evidencia = recepcion_integrada(recepcion, "F2-T1")
    filas, digest = registro(carpeta, evidencia, pliegues)
    validar_uso(evidencia)

    limite = int(fase["max_datos_gb"] * 10**9)
    from regenerar import SUBCARPETA, regenerar

    if recortes is not None:
        regenerar(carpeta, exigir_ruta(recortes, LOCAL), filas, digest, limite)

    vectorial = exigir_ruta(carpeta / SUBCARPETA, carpeta)
    v_rutas = {n: exigir_ruta(vectorial / n, vectorial) for n in (
        "vectores.json", "vectores.npy", "vectores.jsonl", "regeneracion.json"
    )}
    if sum(r.stat().st_size for r in v_rutas.values()) > limite:
        raise ValueError("Los vectores locales superan el presupuesto de datos")
    v = leer_json(v_rutas["vectores.json"])
    Draft202012Validator(leer_json(RAIZ / "coordinacion/contratos/vectores.schema.json")).validate(v)
    ficha = ficha_extractor()
    if (v["espacio"] != ESPACIO or v["modelo"] != MODELO or v["dimension"] != ficha["interfaz"]["salida"]["dimension"]
            or v["normalizada_l2"] or v.get("aumento") != "ninguno"
            or sorted(v.get("conjuntos", [])) != sorted({f["conjunto"] for f in filas})):
        raise ValueError("El paquete debe contener vectores crudos del extractor registrado en lote 1")
    regeneracion = leer_json(v_rutas["regeneracion.json"])
    digest_cabecera = axiom3.sha256_archivo(v_rutas["vectores.json"])
    comprobar_regeneracion(regeneracion, digest, digest_cabecera, ficha["artefactos"][0]["sha256"], len(filas))
    if type(regeneracion.get("bytes_red")) is not int or not 0 <= regeneracion["bytes_red"] <= limite:
        raise ValueError("La regeneración debe registrar los bytes de red dentro del presupuesto")
    x, _ = cargar_matriz(v, v_rutas, [f["id"] for f in filas])
    return Paquete(x, tuple(filas), {
        "espacio": v["espacio"], "modelo": v["modelo"], "recepcion": recepcion,
        "version": evidencia["version"], "vocabulario": evidencia["vocabulario"],
        "registro_sha256": digest, "cabecera_local_sha256": digest_cabecera,
        "vectores_sha256": v["npy"]["sha256"], "regeneracion": regeneracion,
    })


def registro(carpeta, evidencia, pliegues):
    """Verifica el registro certificado antes de abrir o regenerar vectores."""
    if (evidencia.get("formato") != "axiom-codex-registro-f2-v1"
            or not re.fullmatch(r"[0-9]+[.][0-9]+[.][0-9]+", evidencia.get("version", ""))
            or evidencia.get("particiones_version") != particiones_f1.VERSION
            or evidencia.get("taxonomia") != axiom3.taxonomia()["version"]):
        raise ValueError("Identidad del registro F2 incompatible")
    atribuciones = evidencia.get("archivo_atribuciones", "")
    if not re.fullmatch(r"atribuciones(?:-[a-z0-9-]+)?[.]jsonl", atribuciones):
        raise ValueError("Nombre de atribuciones incompatible")
    nombres = ("manifiesto.jsonl", "auditoria.json", atribuciones)
    digests = evidencia.get("digests", {})
    if set(digests) != set(nombres) or any(not HEX.fullmatch(v) for v in digests.values()):
        raise ValueError("La recepción integrada debe identificar manifiesto, K3 y atribuciones")
    rutas = {n: exigir_ruta(carpeta / n, carpeta) for n in nombres}
    limites = (96_000_000, 256_000, 24_000_000)
    for (nombre, ruta), limite in zip(rutas.items(), limites, strict=True):
        if ruta.stat().st_size > limite or axiom3.sha256_archivo(ruta) != digests[nombre]:
            raise ValueError(f"Tamaño o SHA-256 incorrectos en {nombre}")

    filas = _jsonl(rutas["manifiesto.jsonl"])
    comprobar_auditoria(leer_json(rutas["auditoria.json"]), digests["manifiesto.jsonl"], filas)
    comprobar_filas(filas)
    comprobar_atribuciones(filas, _jsonl(rutas[atribuciones]), atribuciones)
    if {f["conjunto"] for f in filas} != {"openimages-v7", "core50"}:
        raise ValueError("El registro T1 reúne Open Images y el ajuste CORe50")
    comprobar_vocabulario(filas, evidencia.get("vocabulario"))
    comprobar_soporte(filas, pliegues)
    return filas, digests


def comprobar_vocabulario(filas, vocabulario):
    """El vocabulario lo fija el integrador. CORe50 puede aportar ajuste dentro de él."""
    activas = {c["id"] for c in axiom3.clases_activas()}
    if (not isinstance(vocabulario, list) or not all(isinstance(c, str) for c in vocabulario)
            or len(vocabulario) < 2 or len(set(vocabulario)) != len(vocabulario)
            or not set(vocabulario) <= activas):
        raise ValueError("Vocabulario certificado inválido")
    ajuste = {f["clase"] for f in filas if f["particion"] == "entrenamiento"}
    if not set(vocabulario) <= ajuste:
        raise ValueError("Faltan clases certificadas en el ajuste")


def comprobar_atribuciones(filas, atribuciones, nombre):
    import fila_f1

    por_imagen = {}
    for a in atribuciones:
        imagen = a.get("imagen")
        if (not isinstance(imagen, str) or not re.fullmatch(r"[a-f0-9]{16}", imagen) or imagen in por_imagen
                or a.get("licencia") != fila_f1.LICENCIA_OI
                or any(not isinstance(a.get(k), str) or not a[k].strip()
                       for k in ("autor", "perfil", "pagina_original", "cambios"))
                or not isinstance(a.get("titulo"), str)):
            raise ValueError("Atribución Open Images incompleta o duplicada")
        por_imagen[imagen] = f'autor:{particiones_f1.resumen(particiones_f1.clave_autor(imagen, a["perfil"]))}'
    imagenes = set()
    for f in filas:
        if f["conjunto"] == "openimages-v7":
            imagen = f["imagen"]
            if f.get("atribucion") != nombre or por_imagen.get(imagen) != f["grupo"]:
                raise ValueError("Atribución ausente o incompatible con el grupo de autor")
            imagenes.add(imagen)
    if set(por_imagen) != imagenes:
        raise ValueError("Las atribuciones deben corresponder al registro certificado")


def validar_uso(evidencia):
    axiom3.exigir_uso("core50", "entrenamiento")
    axiom3.exigir_uso("openimages-v7", "evaluacion")
    try:
        axiom3.exigir_uso("openimages-v7", "entrenamiento")
    except PermissionError:
        ficha = axiom3.conjunto("openimages-v7")
        if (ficha["licencia"]["verificada"] is not True or ficha["usos"]["entrenamiento"] != "condicionado"
                or evidencia.get("openimages_entrenamiento_condicionado_verificado") is not True):
            raise


def comprobar_regeneracion(informe, registro_sha256, cabecera_sha256, extractor_sha256, n):
    if (informe.get("registro_sha256") != registro_sha256
            or informe.get("cabecera_local_sha256") != cabecera_sha256
            or informe.get("extractor_sha256") != extractor_sha256 or informe.get("lote") != 1
            or informe.get("hilos_ort") != 1 or informe.get("recortes_sha256_verificados") != n):
        raise ValueError("La evidencia local no enlaza los vectores, los recortes y el registro certificado")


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
