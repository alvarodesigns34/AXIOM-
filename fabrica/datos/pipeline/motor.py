"""Motor modular, incremental y reanudable de procesamiento de imágenes (carril antigravity, B2 + B3).

Correcciones operativas F1 aplicadas:
- Cero originales potencialmente sensibles persistidos en disco (tampoco tras una interrupción): la
  descarga, verificación (OriginalMD5/OriginalSize, sha256_original, dhash LANCZOS), privacidad A5
  (+ segunda opinión si se suministra) y recorte transaccional se ejecutan en memoria; en disco solo
  se escriben recortes que ya superaron el filtro de privacidad.
- Solo HTTPS por defecto y hosts autorizados leídos de coordinacion/presupuesto.json.
- Vectorización real por defecto con dinov2s-q8@1.0.0 en lote 1 (salvo permitir_sin_vectorizar=True).
- Honestidad estricta: nunca marca un paquete como apto definitivo para entrenamiento si falta la
  segunda opinión de privacidad o la comprobación de exclusiones F1-K5 del evaluador.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import sys
import time
import urllib.request
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np
from jsonschema import Draft202012Validator
from PIL import Image

CARPETA = Path(__file__).resolve().parent
RAIZ = CARPETA.parents[2]
sys.path.insert(0, str(RAIZ / "fabrica" / "comun"))
sys.path.insert(0, str(RAIZ / "fabrica" / "datos"))
sys.path.insert(0, str(RAIZ / "fabrica" / "datos" / "deduplicacion"))
sys.path.insert(0, str(RAIZ / "fabrica" / "datos" / "openimages-v7"))
sys.path.insert(0, str(RAIZ / "fabrica" / "datos" / "planificador"))
sys.path.insert(0, str(RAIZ / "fabrica" / "datos" / "vectorizacion"))
sys.path.insert(0, str(RAIZ / "fabrica" / "evaluacion"))
import axiom3  # noqa: E402
import conjuntos  # noqa: E402
import deduplicar  # noqa: E402
import descargar as oi_descargar  # noqa: E402
import huellas  # noqa: E402
import privacidad  # noqa: E402

RUTA_PRESUPUESTO = RAIZ / "coordinacion" / "presupuesto.json"
ESQUEMA_ETIQUETA = RAIZ / "coordinacion" / "contratos" / "etiqueta.schema.json"
ESQUEMA_VECTORES = RAIZ / "coordinacion" / "contratos" / "vectores.schema.json"

ETAPAS_ORDEN = (
    "metadatos",
    "licencias",
    "seleccion",
    "descarga_privacidad_recorte",
    "deduplicacion",
    "normalizacion",
    "manifiesto",
    "vectorizacion",
)


class ErrorPresupuestoPipeline(RuntimeError):
    """Se excedió el presupuesto de bytes o CPU autorizado para la fase."""


class ErrorFaseNoAutorizada(PermissionError):
    """Se intentó ejecutar una fase sin autorización expresa en coordinacion/presupuesto.json."""


class ErrorIntegridadPipeline(ValueError):
    """Artefacto, manifiesto o caché corrupta o incompleta."""


def id_determinista(conjunto: str, particion: str, image_id: str, idx: int) -> str:
    """Genera un identificador estable y determinista para cada recorte/vista."""
    return f"{conjunto}:{particion}:{image_id}:{idx:02d}"


def _escribir_json_atomico(ruta: Path, datos: dict) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_suffix(ruta.suffix + ".part")
    tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, ruta)


def _escribir_jsonl_atomico(ruta: Path, filas: list[dict]) -> str:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_suffix(ruta.suffix + ".part")
    texto = "".join(json.dumps(f, ensure_ascii=False) + "\n" for f in filas)
    tmp.write_text(texto, encoding="utf-8")
    os.replace(tmp, ruta)
    return axiom3.sha256_archivo(ruta)


def leer_jsonl_verificado(ruta: Path) -> list[dict]:
    """Lee un JSONL detectando líneas truncadas o JSON corrupto."""
    if not ruta.is_file():
        raise ErrorIntegridadPipeline(f"No existe el archivo JSONL esperado: {ruta}")
    filas: list[dict] = []
    texto = ruta.read_text(encoding="utf-8")
    if texto and not texto.endswith("\n"):
        raise ErrorIntegridadPipeline(f"Archivo JSONL truncado (sin salto de línea final): {ruta}")
    for num, linea in enumerate(texto.splitlines(), start=1):
        if not linea.strip():
            continue
        try:
            obj = json.loads(linea)
        except json.JSONDecodeError as exc:
            raise ErrorIntegridadPipeline(f"Línea {num} corrupta en {ruta}: {exc}") from exc
        if not isinstance(obj, dict):
            raise ErrorIntegridadPipeline(f"Línea {num} no es un objeto JSON en {ruta}")
        filas.append(obj)
    return filas


def exigir_fase_autorizada(
    fase_requerida: str | None = None,
    *,
    ruta_presupuesto: Path = RUTA_PRESUPUESTO,
) -> dict:
    """Lee coordinacion/presupuesto.json y bloquea cualquier ejecución en fase no autorizada."""
    datos = json.loads(ruta_presupuesto.read_text(encoding="utf-8"))
    fase_actual = datos["fase_actual"]
    fase = fase_requerida or fase_actual
    if fase not in datos["fases"]:
        raise ErrorFaseNoAutorizada(f"Fase desconocida: {fase!r}")
    info = datos["fases"][fase]
    if not info.get("autorizada"):
        raise ErrorFaseNoAutorizada(
            f"La fase «{fase}» NO está autorizada en {ruta_presupuesto} (fase_actual={fase_actual})."
        )
    if fase != "F0" and not info.get("autorizacion_propietario"):
        raise ErrorFaseNoAutorizada(
            f"La fase «{fase}» requiere el campo 'autorizacion_propietario' en {ruta_presupuesto}."
        )
    max_gb = float(info.get("max_datos_gb") or 0)
    max_cpu_h = float(info.get("max_cpu_horas_por_trabajo") or 0)
    if max_gb <= 0 or max_cpu_h <= 0:
        raise ErrorFaseNoAutorizada(f"Límites inválidos para la fase «{fase}» en {ruta_presupuesto}.")
    return {
        "fase": fase,
        "fase_actual": fase_actual,
        "max_datos_bytes": int(max_gb * 1024 * 1024 * 1024),
        "max_cpu_segundos": max_cpu_h * 3600.0,
    }


@dataclass
class ControladorPresupuesto:
    """Controlador persistente del presupuesto acumulado de bytes y tiempo de CPU."""

    max_bytes: int
    max_cpu_segundos: float
    bytes_consumidos: int = 0
    cpu_segundos_consumidos: float = 0.0
    _t_cpu_inicio: float = field(default_factory=time.process_time, repr=False)

    @classmethod
    def desde_presupuesto(
        cls,
        *,
        fase: str | None = None,
        max_bytes_override: int | None = None,
        max_cpu_override: float | None = None,
        ruta_presupuesto: Path = RUTA_PRESUPUESTO,
    ) -> "ControladorPresupuesto":
        lim = exigir_fase_autorizada(fase, ruta_presupuesto=ruta_presupuesto)
        mb = lim["max_datos_bytes"] if max_bytes_override is None else min(int(max_bytes_override), lim["max_datos_bytes"])
        mc = lim["max_cpu_segundos"] if max_cpu_override is None else min(float(max_cpu_override), lim["max_cpu_segundos"])
        if mb <= 0 or mc <= 0:
            raise ValueError("Los límites de presupuesto deben ser positivos")
        return cls(max_bytes=mb, max_cpu_segundos=mc)

    def registrar_bytes(self, cantidad: int) -> None:
        if cantidad < 0:
            raise ValueError(f"Cantidad de bytes negativa: {cantidad}")
        if self.bytes_consumidos + cantidad > self.max_bytes:
            raise ErrorPresupuestoPipeline(
                f"Presupuesto de transferencia superado: {self.bytes_consumidos + cantidad} > {self.max_bytes} bytes"
            )
        self.bytes_consumidos += cantidad

    def comprobar_cpu(self) -> float:
        delta = max(0.0, time.process_time() - self._t_cpu_inicio)
        total = self.cpu_segundos_consumidos + delta
        if total > self.max_cpu_segundos:
            raise ErrorPresupuestoPipeline(
                f"Presupuesto de CPU superado: {total:.2f}s > {self.max_cpu_segundos:.2f}s"
            )
        return total

    def sincronizar_cpu(self) -> float:
        ahora = time.process_time()
        delta = max(0.0, ahora - self._t_cpu_inicio)
        self.cpu_segundos_consumidos += delta
        self._t_cpu_inicio = ahora
        if self.cpu_segundos_consumidos > self.max_cpu_segundos:
            raise ErrorPresupuestoPipeline(
                f"Presupuesto de CPU superado: {self.cpu_segundos_consumidos:.2f}s > {self.max_cpu_segundos:.2f}s"
            )
        return self.cpu_segundos_consumidos

    def a_dict(self) -> dict:
        return {
            "max_bytes": self.max_bytes,
            "bytes_consumidos": self.bytes_consumidos,
            "max_cpu_segundos": round(self.max_cpu_segundos, 2),
            "cpu_segundos_consumidos": round(self.cpu_segundos_consumidos, 4),
        }


class EstadoPipeline:
    """Gestiona checkpoints atómicos por etapa, caché SHA-256 de recortes aprobados y bitácoras."""

    def __init__(self, dir_trabajo: Path, controlador: ControladorPresupuesto) -> None:
        self.dir_trabajo = dir_trabajo
        self.dir_trabajo.mkdir(parents=True, exist_ok=True)
        self.ruta_estado = dir_trabajo / "estado_pipeline.json"
        self.ruta_descartes = dir_trabajo / "descartes.jsonl"
        self.ruta_errores = dir_trabajo / "errores.jsonl"
        self.controlador = controlador
        self.etapas_completadas: dict[str, dict] = {}
        self.cache_recortes: dict[str, dict] = {}  # Solo recortes que ya superaron privacidad.
        self.ejecuciones: int = 0
        self._cargar_si_existe()

    def _cargar_si_existe(self) -> None:
        if not self.ruta_estado.is_file():
            return
        try:
            doc = json.loads(self.ruta_estado.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ErrorIntegridadPipeline(f"estado_pipeline.json corrupto: {exc}") from exc
        self.etapas_completadas = dict(doc.get("etapas_completadas", {}))
        self.cache_recortes = dict(doc.get("cache_recortes", {}))
        self.ejecuciones = int(doc.get("ejecuciones", 0))
        pres = doc.get("presupuesto", {})
        self.controlador.bytes_consumidos = max(
            self.controlador.bytes_consumidos, int(pres.get("bytes_consumidos", 0))
        )
        self.controlador.cpu_segundos_consumidos = max(
            self.controlador.cpu_segundos_consumidos, float(pres.get("cpu_segundos_consumidos", 0.0))
        )

    def guardar(self) -> None:
        self.controlador.sincronizar_cpu()
        doc = {
            "version": 2,
            "ejecuciones": self.ejecuciones,
            "etapas_completadas": self.etapas_completadas,
            "cache_recortes": self.cache_recortes,
            "presupuesto": self.controlador.a_dict(),
        }
        _escribir_json_atomico(self.ruta_estado, doc)

    def etapa_valida(self, nombre: str) -> bool:
        info = self.etapas_completadas.get(nombre)
        if not info:
            return False
        artefacto = self.dir_trabajo / info["archivo"]
        if not artefacto.is_file():
            return False
        return axiom3.sha256_archivo(artefacto) == info["sha256"]

    def registrar_etapa(self, nombre: str, archivo_rel: str, resumen: dict) -> None:
        ruta = self.dir_trabajo / archivo_rel
        sha = axiom3.sha256_archivo(ruta)
        self.etapas_completadas[nombre] = {
            "archivo": archivo_rel,
            "sha256": sha,
            "resumen": resumen,
        }
        self.guardar()

    def registrar_descarte(self, etapa: str, ident: str, motivo: str, detalle: dict | None = None) -> None:
        evento = {"etapa": etapa, "id": ident, "motivo": motivo, **(detalle or {})}
        with self.ruta_descartes.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(evento, ensure_ascii=False) + "\n")

    def registrar_error(self, etapa: str, ident: str, error: str) -> None:
        evento = {"etapa": etapa, "id": ident, "error": error}
        with self.ruta_errores.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(evento, ensure_ascii=False) + "\n")

    def recortes_cache_validos(self, clave_img: str) -> list[dict] | None:
        """Devuelve las vistas en caché de una imagen solo si TODOS sus recortes conservan su SHA-256."""
        reg = self.cache_recortes.get(clave_img)
        if not reg:
            return None
        vistas = reg.get("vistas")
        if not isinstance(vistas, list):
            return None
        for v in vistas:
            ruta = self.dir_trabajo / v["ruta_recorte"]
            if not ruta.is_file() or axiom3.sha256_archivo(ruta) != v["sha256_recorte"]:
                return None
        return vistas

    def registrar_recortes_cache(self, clave_img: str, vistas: list[dict]) -> None:
        self.cache_recortes[clave_img] = {"vistas": vistas}
        self.guardar()


class PipelineDatos:
    """Pipeline modular reanudable: cero originales persistentes, privacidad A5+segunda opinión, 3 capas A6 y vectorización real."""

    def __init__(
        self,
        dir_trabajo: Path,
        *,
        fase: str | None = None,
        hosts_autorizados: frozenset[str] | None = None,
        esquemas_permitidos: tuple[str, ...] = oi_descargar.ESQUEMAS_SOLO_HTTPS,
        max_bytes: int | None = None,
        max_cpu_segundos: float | None = None,
        ruta_presupuesto: Path = RUTA_PRESUPUESTO,
        detector_segunda_opinion: Callable[[Image.Image, dict], list[privacidad.DeteccionMaestro]] | None = None,
        vectorizador: Callable[[list[Path]], tuple[np.ndarray, str, str]] | None = None,
        permitir_sin_vectorizar: bool = False,
        huellas_phash_selladas: list[tuple[str, int]] | None = None,
        vectores_sellados: tuple[list[str], np.ndarray, str] | None = None,
        exclusiones_evaluador: set[str] | None = None,
        exclusiones_evaluador_aplicadas: bool = False,
    ) -> None:
        self.dir_trabajo = dir_trabajo
        self.dir_recortes = dir_trabajo / "recortes"
        self.dir_norm = dir_trabajo / "normalizados"
        self.dir_salida = dir_trabajo / "salida"
        self.ruta_presupuesto = ruta_presupuesto
        self.esquemas_permitidos = esquemas_permitidos
        self.controlador = ControladorPresupuesto.desde_presupuesto(
            fase=fase,
            max_bytes_override=max_bytes,
            max_cpu_override=max_cpu_segundos,
            ruta_presupuesto=ruta_presupuesto,
        )
        self.hosts_autorizados = (
            hosts_autorizados
            if hosts_autorizados is not None
            else oi_descargar.hosts_autorizados_presupuesto(ruta_presupuesto)
        )
        self.estado = EstadoPipeline(dir_trabajo, self.controlador)
        self.detector_segunda_opinion = detector_segunda_opinion
        self.vectorizador = vectorizador
        self.permitir_sin_vectorizar = permitir_sin_vectorizar
        self.huellas_phash_selladas = huellas_phash_selladas or []
        self.vectores_sellados = vectores_sellados
        self.exclusiones_evaluador = set(exclusiones_evaluador or ())
        self.exclusiones_evaluador_aplicadas = bool(exclusiones_evaluador_aplicadas)
        self._validador_etiqueta = Draft202012Validator(
            json.loads(ESQUEMA_ETIQUETA.read_text(encoding="utf-8"))
        )
        self._validador_vectores = Draft202012Validator(
            json.loads(ESQUEMA_VECTORES.read_text(encoding="utf-8"))
        )

    def _descargar_bytes_en_memoria(self, url: str, max_bytes_img: int) -> bytes:
        oi_descargar.validar_host_autorizado(
            url, self.hosts_autorizados, esquemas_permitidos=self.esquemas_permitidos
        )
        req = urllib.request.Request(url, headers={"User-Agent": "AXIOM3-Pipeline/2.0"})
        with oi_descargar._abrir_http_seguro(
            req,
            hosts_autorizados=self.hosts_autorizados,
            esquemas_permitidos=self.esquemas_permitidos,
            timeout=30,
        ) as resp:
            ct = (resp.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
            if not ct.startswith("image/"):
                raise ValueError(f"content_type_invalido:{ct}")
            cl = oi_descargar._parsear_content_length(resp.headers, obligatorio=False)
            if cl is not None and cl > max_bytes_img:
                raise ValueError(f"tamano_imagen_excedido:{cl}")
            buf = io.BytesIO()
            leidos = 0
            while True:
                bloque = resp.read(65536)
                if not bloque:
                    break
                leidos += len(bloque)
                if leidos > max_bytes_img:
                    raise ValueError("tamano_imagen_excedido")
                self.controlador.registrar_bytes(len(bloque))
                buf.write(bloque)
            datos = buf.getvalue()
            if cl is not None and len(datos) < cl:
                raise ValueError(f"transferencia_parcial:{len(datos)}<{cl}")
            return datos

    def _vectorizador_produccion(self, rutas: list[Path]) -> tuple[np.ndarray, str, str]:
        """Vectorizador real por defecto conectado a dinov2s-q8@1.0.0 en lote 1 (B5)."""
        import vectorizar_lote

        entradas = [(f"v_{i:06d}", r) for i, r in enumerate(rutas)]
        dir_tmp = self.dir_trabajo / "vec_tmp"
        vectorizar_lote.vectorizar_reanudable(
            entradas,
            dir_tmp,
            conjuntos=["pipeline"],
            tam_fragmento=min(256, max(1, len(entradas))),
            hilos=1,
            ruta_presupuesto=self.ruta_presupuesto,
        )
        vecs, _, cab = axiom3.leer_vectores(dir_tmp / "vectores.json", vectorizar_lote.ESPACIO_DEFECTO)
        return vecs, cab["espacio"], cab["modelo"]

    def ejecutar(
        self,
        entradas_crudas: list[dict],
        *,
        etapas: tuple[str, ...] = ETAPAS_ORDEN,
        fallar_en_etapa: str | None = None,
        espacio_esperado: str = "dinov2s-q8-cls-v1",
        max_bytes_imagen: int = oi_descargar.MAX_BYTES_POR_IMAGEN,
    ) -> dict:
        """Ejecuta las etapas solicitadas de forma incremental, saltando etapas válidas ya completadas."""
        self.estado.ejecuciones += 1
        self.estado.guardar()
        etapas_ejecutadas: list[str] = []
        etapas_reutilizadas: list[str] = []

        for etapa in etapas:
            if etapa not in ETAPAS_ORDEN:
                raise ValueError(f"Etapa desconocida: {etapa!r}")
            self.controlador.comprobar_cpu()

            if self.estado.etapa_valida(etapa):
                etapas_reutilizadas.append(etapa)
                continue

            if fallar_en_etapa == etapa:
                raise RuntimeError(f"Interrupción simulada en etapa '{etapa}' para prueba de reanudación")

            metodo = getattr(self, f"_etapa_{etapa}")
            if etapa == "metadatos":
                metodo(entradas_crudas)
            elif etapa == "descarga_privacidad_recorte":
                metodo(max_bytes_imagen=max_bytes_imagen)
            elif etapa == "deduplicacion":
                metodo(espacio_esperado=espacio_esperado)
            elif etapa == "vectorizacion":
                metodo(espacio_esperado=espacio_esperado)
            else:
                metodo()
            etapas_ejecutadas.append(etapa)

        segunda_opinion_ok = self.detector_segunda_opinion is not None
        dedup_k5_ok = self.exclusiones_evaluador_aplicadas
        apto_definitivo = bool(
            segunda_opinion_ok and dedup_k5_ok and "manifiesto" in self.estado.etapas_completadas
        )
        return {
            "ejecuciones": self.estado.ejecuciones,
            "etapas_ejecutadas": etapas_ejecutadas,
            "etapas_reutilizadas": etapas_reutilizadas,
            "presupuesto": self.controlador.a_dict(),
            "privacidad_segunda_opinion_ejecutada": segunda_opinion_ok,
            "deduplicado_frente_a_sellados_k5": dedup_k5_ok,
            "apto_entrenamiento_definitivo": apto_definitivo,
            "etapas": {k: v["resumen"] for k, v in self.estado.etapas_completadas.items()},
        }

    # --- Etapa 1: metadatos ---
    def _etapa_metadatos(self, entradas_crudas: list[dict]) -> None:
        validas = []
        for idx, fila in enumerate(entradas_crudas):
            if not isinstance(fila, dict) or not fila.get("id") or not fila.get("conjunto"):
                self.estado.registrar_descarte("metadatos", str(idx), "entrada_invalida")
                continue
            if fila.get("particion") == "test":
                raise PermissionError("Partición 'test' prohibida en el pipeline (reservada a S2).")
            if fila.get("particion") not in conjuntos.PARTICIONES_VALIDAS:
                self.estado.registrar_descarte("metadatos", fila["id"], "particion_invalida")
                continue
            if not oi_descargar.rotacion_verificada_cero(fila.get("rotacion", "0.0")):
                self.estado.registrar_descarte("metadatos", fila["id"], "rotacion_no_verificada")
                continue
            validas.append(fila)
        rel = "etapa_01_metadatos.jsonl"
        _escribir_jsonl_atomico(self.dir_trabajo / rel, validas)
        self.estado.registrar_etapa("metadatos", rel, {"entrada": len(entradas_crudas), "validas": len(validas)})

    # --- Etapa 2: licencias ---
    def _etapa_licencias(self) -> None:
        filas = leer_jsonl_verificado(self.dir_trabajo / "etapa_01_metadatos.jsonl")
        aceptadas = []
        for f in filas:
            lic = (f.get("licencia") or "").strip()
            autor = (f.get("autor") or "").strip()
            if lic not in conjuntos.LICENCIAS_PERMITIDAS:
                self.estado.registrar_descarte("licencias", f["id"], f"licencia_no_permitida:{lic}")
                continue
            if not autor:
                self.estado.registrar_descarte("licencias", f["id"], "autor_ausente")
                continue
            aceptadas.append(f)
        rel = "etapa_02_licencias.jsonl"
        _escribir_jsonl_atomico(self.dir_trabajo / rel, aceptadas)
        self.estado.registrar_etapa("licencias", rel, {"aceptadas": len(aceptadas)})

    # --- Etapa 3: seleccion ---
    def _etapa_seleccion(self) -> None:
        filas = leer_jsonl_verificado(self.dir_trabajo / "etapa_02_licencias.jsonl")
        limpias, descartadas, conteo = deduplicar.filtrar_exactos(filas)
        for d in descartadas:
            self.estado.registrar_descarte("seleccion", d["id"], d["motivo"])
        limpias.sort(key=lambda r: (r["particion"], r["conjunto"], r["id"]))
        rel = "etapa_03_seleccion.jsonl"
        _escribir_jsonl_atomico(self.dir_trabajo / rel, limpias)
        self.estado.registrar_etapa(
            "seleccion", rel, {"seleccionadas": len(limpias), "descartes_exactos": dict(conteo)}
        )

    # --- Etapa 4: descarga en memoria -> verificación -> privacidad A5+segunda opinión -> recorte transaccional ---
    # Garantiza que NINGÚN original potencialmente sensible quede almacenado en disco (tampoco tras una interrupción).
    def _etapa_descarga_privacidad_recorte(self, *, max_bytes_imagen: int) -> None:
        filas = leer_jsonl_verificado(self.dir_trabajo / "etapa_03_seleccion.jsonl")
        self.dir_recortes.mkdir(parents=True, exist_ok=True)
        vistas_totales: list[dict] = []
        reg_priv = privacidad.RegistroDescartes()
        cache_hits = 0
        cache_recuperadas = 0

        for f in filas:
            clave_img = f"{f['conjunto']}:{f['particion']}:{f['id']}"
            en_cache = self.estado.recortes_cache_validos(clave_img)
            if en_cache is not None:
                cache_hits += 1
                vistas_totales.extend(en_cache)
                continue
            if clave_img in self.estado.cache_recortes:
                cache_recuperadas += 1
                self.estado.registrar_error("descarga_privacidad_recorte", f["id"], "cache_recorte_corrupto_recalculado")

            # 1. Validación previa de anotaciones sensibles antes incluso de descargar bytes.
            cajas_sensibles: list[privacidad.CajaSensible] = []
            sens_invalida = False
            for raw in f.get("cajas_sensibles", []):
                try:
                    cajas_sensibles.append(
                        privacidad.CajaSensible(
                            tuple(float(v) for v in raw["caja"]),
                            tipo=raw.get("tipo", "persona"),
                            origen=raw.get("origen", "humana_conjunto"),
                        )
                    )
                except (KeyError, TypeError, ValueError):
                    sens_invalida = True
                    break
            if sens_invalida:
                self.estado.registrar_descarte("privacidad", f["id"], "caja_sensible_invalida")
                continue

            # Filtro geométrico A5 previo sobre las anotaciones humanas.
            recortes_pre: list[dict] = []
            for rec in f.get("recortes", []):
                caja = rec.get("caja")
                if not isinstance(caja, (list, tuple)) or not privacidad.caja_valida(caja):
                    self.estado.registrar_descarte("privacidad", f["id"], "caja_objeto_invalida")
                    continue
                res1 = privacidad.evaluar_recorte(caja, cajas_sensibles, clase=rec.get("clase"), registro=reg_priv)
                if res1["descartada"]:
                    self.estado.registrar_descarte("privacidad", f["id"], res1.get("motivo", "privacidad"))
                    continue
                recortes_pre.append({**rec, "privacidad": res1})

            if not recortes_pre:
                continue

            # 2. Descarga estrictamente en memoria (jamás se escribe el original en disco).
            url = f.get("url_descarga")
            if not url:
                self.estado.registrar_error("descarga", f["id"], "sin_url_descarga")
                continue
            try:
                cuerpo = self._descargar_bytes_en_memoria(url, max_bytes_imagen)
            except (PermissionError, ErrorPresupuestoPipeline):
                raise
            except Exception as exc:
                self.estado.registrar_error("descarga", f["id"], str(exc))
                continue

            # 3. Verificación en memoria: SHA-256 original, OriginalMD5/OriginalSize y sellados.
            sha_orig = hashlib.sha256(cuerpo).hexdigest()
            md5_ok, md5_aplicable, md5_verif = oi_descargar.verificar_original_md5(
                cuerpo, f.get("original_md5"), f.get("original_size")
            )
            if not md5_ok:
                self.estado.registrar_descarte("verificacion", f["id"], "md5_original_invalido")
                continue
            if axiom3.esta_sellado(f["conjunto"], f["id"], sha_orig):
                self.estado.registrar_descarte("verificacion", f["id"], "sellado_sha256")
                continue

            try:
                im = Image.open(io.BytesIO(cuerpo))
                im.load()
            except Exception:
                self.estado.registrar_descarte("verificacion", f["id"], "imagen_corrupta")
                continue

            # 4. Segunda opinión de privacidad en memoria (si se proporcionó detector).
            with im:
                w_im, h_im = im.size
                dhash_orig_hex = huellas.a_hex(huellas.dhash(im))
                detecciones_segunda: list[privacidad.DeteccionMaestro] = []
                if self.detector_segunda_opinion is not None:
                    detecciones_segunda = self.detector_segunda_opinion(im, f)

                recortes_ok = []
                for rec in recortes_pre:
                    if detecciones_segunda:
                        res2 = privacidad.evaluar_segunda_opinion(rec["caja"], detecciones_segunda, registro=reg_priv)
                        if res2["descartada"]:
                            self.estado.registrar_descarte("privacidad", f["id"], res2.get("motivo", "segunda_opinion"))
                            continue
                    recortes_ok.append(rec)

                if not recortes_ok:
                    continue

                # 5. Guardado transaccional SOLO de recortes que superaron privacidad.
                dir_tmp = self.dir_recortes / f".tmp_{f['id']}_{os.getpid()}"
                dir_tmp.mkdir(parents=True, exist_ok=True)
                pendientes: list[tuple[Path, Path]] = []
                movidos: list[Path] = []
                vistas_img: list[dict] = []
                try:
                    for idx, rec in enumerate(recortes_ok):
                        x, y, w, h = rec["caja"]
                        x0 = max(0, int(round(x * w_im)))
                        y0 = max(0, int(round(y * h_im)))
                        x1 = min(w_im, max(x0 + 1, int(round((x + w) * w_im))))
                        y1 = min(h_im, max(y0 + 1, int(round((y + h) * h_im))))
                        rec_im = im.crop((x0, y0, x1, y1)).convert("RGB")
                        vid = id_determinista(f["conjunto"], f["particion"], f["id"], idx)
                        nombre = f"{f['particion']}_{f['id']}_{idx:02d}.jpg"
                        p_tmp = dir_tmp / nombre
                        p_dest = self.dir_recortes / nombre
                        rec_im.save(p_tmp, format="JPEG", quality=92)
                        pendientes.append((p_tmp, p_dest))
                        h_rec = huellas.dhash(rec_im)
                        vistas_img.append(
                            {
                                "vista_id": vid,
                                "conjunto": f["conjunto"],
                                "id": f["id"],
                                "particion": f["particion"],
                                "clase": rec["clase"],
                                "caja": [round(float(v), 6) for v in rec["caja"]],
                                "privacidad": rec["privacidad"],
                                "licencia": f["licencia"],
                                "autor": f["autor"],
                                "autor_perfil": f.get("autor_perfil", ""),
                                "objeto": f.get("objeto"),
                                "sha256": sha_orig,
                                "sha256_original": sha_orig,
                                "md5_aplicable": md5_aplicable,
                                "md5_original_verificado": md5_verif,
                                "sha256_recorte": axiom3.sha256_archivo(p_tmp),
                                "dhash": h_rec,
                                "dhash64": huellas.a_hex(h_rec),
                                "dhash_original": dhash_orig_hex,
                                "ruta_recorte": f"recortes/{nombre}",
                                "ancho": rec_im.width,
                                "alto": rec_im.height,
                            }
                        )
                    for src, dst in pendientes:
                        os.replace(src, dst)
                        movidos.append(dst)
                    self.estado.registrar_recortes_cache(clave_img, vistas_img)
                    vistas_totales.extend(vistas_img)
                except Exception as exc:
                    for p in movidos:
                        p.unlink(missing_ok=True)
                    self.estado.registrar_error("recorte", f["id"], f"error_guardado_recorte:{exc}")
                finally:
                    shutil.rmtree(dir_tmp, ignore_errors=True)

        rel = "etapa_04_recortes_aprobados.jsonl"
        _escribir_jsonl_atomico(self.dir_trabajo / rel, vistas_totales)
        self.estado.registrar_etapa(
            "descarga_privacidad_recorte",
            rel,
            {
                "vistas_recortadas": len(vistas_totales),
                "cache_hits": cache_hits,
                "cache_corruptas_recuperadas": cache_recuperadas,
                "originales_persistidos_en_disco": 0,
                "segunda_opinion_ejecutada": self.detector_segunda_opinion is not None,
                "privacidad": reg_priv.resumen(),
            },
        )

    # --- Etapa 5: deduplicación separada en 3 capas + exclusiones F1-K5 ---
    def _etapa_deduplicacion(self, *, espacio_esperado: str) -> None:
        vistas = leer_jsonl_verificado(self.dir_trabajo / "etapa_04_recortes_aprobados.jsonl")

        excluidos_k5 = 0
        if self.exclusiones_evaluador:
            filtradas_ev = []
            for v in vistas:
                if v["id"] in self.exclusiones_evaluador or v["vista_id"] in self.exclusiones_evaluador:
                    excluidos_k5 += 1
                    self.estado.registrar_descarte("deduplicacion_evaluador_k5", v["vista_id"], "excluido_por_evaluador")
                else:
                    filtradas_ev.append(v)
            vistas = filtradas_ev

        candidatos_c1 = [
            {"conjunto": v["conjunto"], "id": v["vista_id"], "sha256": v["sha256_recorte"], "_v": v}
            for v in vistas
        ]
        c1_ok, c1_desc, c1_cont = deduplicar.filtrar_exactos(candidatos_c1)
        for d in c1_desc:
            self.estado.registrar_descarte("deduplicacion_exacta", d["id"], d["motivo"])
        vistas_c1 = [x["_v"] for x in c1_ok]

        candidatos_c2 = [{"id": v["vista_id"], "dhash": v["dhash"], "_v": v} for v in vistas_c1]
        c2_ok, c2_desc, c2_cont = deduplicar.filtrar_phash(
            candidatos_c2, self.huellas_phash_selladas, deduplicar_internos=True
        )
        for d in c2_desc:
            self.estado.registrar_descarte("deduplicacion_perceptual", d["id"], d["motivo"])
        vistas_c2 = [x["_v"] for x in c2_ok]

        c3_cont: Counter = Counter()
        if self.vectores_sellados is not None and vistas_c2 and all("vector_previo" in v for v in vistas_c2):
            ids_sel, vecs_sel, esp_sel = self.vectores_sellados
            esp_cand = vistas_c2[0].get("espacio_vectorial", espacio_esperado)
            mat_cand = np.asarray([v["vector_previo"] for v in vistas_c2], dtype=np.float32)
            idxs_ok, c3_desc, c3_cont = deduplicar.filtrar_vectores(
                [v["vista_id"] for v in vistas_c2],
                mat_cand,
                ids_sel,
                vecs_sel,
                espacio_candidatos=esp_cand,
                espacio_sellados=esp_sel,
            )
            for d in c3_desc:
                self.estado.registrar_descarte("deduplicacion_vectorial", d["id"], d["motivo"])
            vistas_c2 = [vistas_c2[i] for i in idxs_ok]

        rel = "etapa_05_deduplicadas.jsonl"
        _escribir_jsonl_atomico(self.dir_trabajo / rel, vistas_c2)
        self.estado.registrar_etapa(
            "deduplicacion",
            rel,
            {
                "aceptadas": len(vistas_c2),
                "excluidos_evaluador_k5": excluidos_k5,
                "descartes_capa1_exacta": dict(c1_cont),
                "descartes_capa2_perceptual": dict(c2_cont),
                "descartes_capa3_vectorial": dict(c3_cont),
            },
        )

    # --- Etapa 6: normalización (224x224 RGB bicúbica canónica) ---
    def _etapa_normalizacion(self) -> None:
        vistas = leer_jsonl_verificado(self.dir_trabajo / "etapa_05_deduplicadas.jsonl")
        self.dir_norm.mkdir(parents=True, exist_ok=True)
        normalizadas = []
        for v in vistas:
            origen = self.dir_trabajo / v["ruta_recorte"]
            nombre = f"{v['particion']}_{v['id']}_{v['vista_id'].rsplit(':', 1)[-1]}_224.png"
            dest = self.dir_norm / nombre
            tmp = dest.with_suffix(".png.part")
            with Image.open(origen) as im:
                im_224 = im.convert("RGB").resize((224, 224), Image.Resampling.BICUBIC)
                im_224.save(tmp, format="PNG")
            os.replace(tmp, dest)
            normalizadas.append(
                {
                    **v,
                    "ruta_normalizada": f"normalizados/{nombre}",
                    "sha256_normalizada": axiom3.sha256_archivo(dest),
                }
            )
        rel = "etapa_06_normalizadas.jsonl"
        _escribir_jsonl_atomico(self.dir_trabajo / rel, normalizadas)
        self.estado.registrar_etapa("normalizacion", rel, {"normalizadas": len(normalizadas)})

    # --- Etapa 7: manifiesto + validación de contratos y no-solapes ---
    def _etapa_manifiesto(self) -> None:
        vistas = leer_jsonl_verificado(self.dir_trabajo / "etapa_06_normalizadas.jsonl")
        for v in vistas:
            doc_etiqueta = {
                "imagen": {
                    "conjunto": v["conjunto"],
                    "id": v["id"],
                    "sha256": v["sha256_original"],
                    "ancho": int(v["ancho"]),
                    "alto": int(v["alto"]),
                },
                "caja": v["caja"],
                "clase": v["clase"],
                "fuente": "humana_conjunto",
                "procedencia": {"receta": "fabrica/datos/pipeline/receta.json"},
                "verificacion": "auditada_humana_conjunto",
                "privacidad": v["privacidad"],
            }
            if v.get("objeto"):
                doc_etiqueta["instancia"] = str(v["objeto"])
            self._validador_etiqueta.validate(doc_etiqueta)

        por_img: dict[tuple[str, str], dict] = {}
        for v in vistas:
            clave = (v["particion"], v["id"])
            if clave not in por_img:
                grupo = str(v.get("objeto") or v.get("autor_perfil") or v.get("autor") or v["id"])
                por_img[clave] = {
                    "conjunto": v["conjunto"],
                    "id": v["id"],
                    "particion": v["particion"],
                    "grupo": grupo,
                    "fuente": "humana_conjunto",
                    "licencia": v["licencia"],
                    "autor": v["autor"],
                    "objeto": v.get("objeto"),
                    "sha256": v["sha256_original"],
                    "sha256_original": v["sha256_original"],
                    "dhash": v.get("dhash_original") or v["dhash64"],
                    "recortes": [],
                }
            por_img[clave]["recortes"].append(
                {
                    "vista_id": v["vista_id"],
                    "clase": v["clase"],
                    "caja": v["caja"],
                    "ruta": v["ruta_recorte"],
                    "ruta_normalizada": v["ruta_normalizada"],
                    "sha256": v["sha256_recorte"],
                    "dhash": v["dhash64"],
                    "dhash64": v["dhash64"],
                    "privacidad": v["privacidad"],
                }
            )
        res_conj = conjuntos.generar_conjuntos_y_informes(list(por_img.values()), self.dir_salida)
        rel = "etapa_07_manifiesto.jsonl"
        _escribir_jsonl_atomico(self.dir_trabajo / rel, vistas)
        self.estado.registrar_etapa("manifiesto", rel, {"vistas": len(vistas), "conjuntos": res_conj})

    # --- Etapa 8: vectorización real por defecto (dinov2s-q8 lote 1) + coherencia post-deduplicación ---
    def _etapa_vectorizacion(self, *, espacio_esperado: str) -> None:
        vistas = leer_jsonl_verificado(self.dir_trabajo / "etapa_07_manifiesto.jsonl")
        if not vistas:
            rel = "etapa_08_vectorizacion.json"
            _escribir_json_atomico(self.dir_trabajo / rel, {"vectorizadas": 0, "vectorizado": False})
            self.estado.registrar_etapa("vectorizacion", rel, {"vectorizadas": 0, "vectorizado": False})
            return

        if self.vectorizador is None and self.permitir_sin_vectorizar:
            rel = "etapa_08_vectorizacion.json"
            _escribir_json_atomico(
                self.dir_trabajo / rel,
                {"vectorizadas": 0, "vectorizado": False, "omitida_explicitamente": True},
            )
            self.estado.registrar_etapa("vectorizacion", rel, {"vectorizadas": 0, "vectorizado": False})
            return

        fn_vec = self.vectorizador if self.vectorizador is not None else self._vectorizador_produccion
        rutas = [self.dir_trabajo / v["ruta_normalizada"] for v in vistas]
        ids = [v["vista_id"] for v in vistas]
        vectores, espacio, modelo = fn_vec(rutas)
        if espacio != espacio_esperado:
            raise ValueError(
                f"Espacio vectorial incompatible en el pipeline: obtenido {espacio!r}, esperado {espacio_esperado!r}"
            )

        # Si capa 3 vectorial descarta vistas, actualiza también el manifiesto para garantizar coherencia 1-a-1.
        if self.vectores_sellados is not None:
            ids_sel, vecs_sel, esp_sel = self.vectores_sellados
            idxs_ok, desc_v, _ = deduplicar.filtrar_vectores(
                ids,
                vectores,
                ids_sel,
                vecs_sel,
                espacio_candidatos=espacio,
                espacio_sellados=esp_sel,
            )
            for d in desc_v:
                self.estado.registrar_descarte("vectorizacion_capa3", d["id"], d["motivo"])
            if len(idxs_ok) != len(ids):
                vectores = np.ascontiguousarray(vectores[idxs_ok], dtype="<f4")
                ids = [ids[i] for i in idxs_ok]
                vistas = [vistas[i] for i in idxs_ok]
                _escribir_jsonl_atomico(self.dir_trabajo / "etapa_07_manifiesto.jsonl", vistas)

        cabecera = axiom3.escribir_vectores(
            self.dir_salida / "vectores",
            np.ascontiguousarray(vectores, dtype="<f4"),
            ids,
            espacio=espacio,
            modelo=modelo,
            normalizada_l2=False,
            conjuntos=sorted({v["conjunto"] for v in vistas}),
            aumento="ninguno",
        )
        self._validador_vectores.validate(cabecera)
        rel = "etapa_08_vectorizacion.json"
        _escribir_json_atomico(
            self.dir_trabajo / rel,
            {
                "vectorizadas": len(ids),
                "vectorizado": True,
                "espacio": espacio,
                "modelo": modelo,
                "cabecera_sha256": axiom3.sha256_archivo(self.dir_salida / "vectores.json"),
            },
        )
        self.estado.registrar_etapa(
            "vectorizacion", rel, {"vectorizadas": len(ids), "vectorizado": True, "espacio": espacio}
        )
