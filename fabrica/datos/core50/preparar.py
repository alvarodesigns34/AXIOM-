"""Receta reproducible del paquete CORe50 para T1 (carril antigravity, A0).

Descarga por rangos HTTP únicamente los 400 fotogramas autorizados del zip oficial
de CORe50 (128×128), comprueba su SHA-256 contra fabrica/comun/core50/fotogramas.jsonl,
rechaza toda sesión o huella sellada y calcula los vectores CLS crudos (vista original,
sin normalización L2) con el extractor de producción dinov2s-q8@1.0.0.

Uso desde la raíz del repositorio:
    python3 fabrica/datos/core50/preparar.py --salida fabrica/entrenamiento/local/core50-f0
"""
from __future__ import annotations

import argparse
import io
import json
import os
import struct
import subprocess
import sys
import time
import zipfile
import zlib
from collections import defaultdict
from pathlib import Path

import numpy as np
from jsonschema import Draft202012Validator

CARPETA = Path(__file__).resolve().parent
RAIZ = CARPETA.parents[2]
sys.path.insert(0, str(RAIZ / "fabrica" / "comun"))
sys.path.insert(0, str(RAIZ / "fabrica" / "evaluacion"))
import axiom3  # noqa: E402
import sellado  # noqa: E402
import vectorizar  # noqa: E402

URL_CORE50 = "http://bias.csr.unibo.it/maltoni/download/core50/core50_128x128.zip"
EXTRACTOR = "dinov2s-q8@1.0.0"
ESPACIO = "dinov2s-q8-cls-v1"
ARTEFACTO_EXTRACTOR = RAIZ / "public" / "models" / "dinov2s-q8.onnx"
FOTOGRAMAS_JSONL = RAIZ / "fabrica" / "comun" / "core50" / "fotogramas.jsonl"

SESIONES_AJUSTE = frozenset({1, 2, 4, 5, 6})
SESIONES_SELLADAS = frozenset({3, 7, 10, 11})
DESCONOCIDAS = frozenset({"pelota", "rotulador"})
INDICES_AJUSTE = (2, 5)  # 2 fotogramas interiores equiespaciados por captura (8 clases × 3 inst × 5 ses × 2 = 240)
MAX_FILAS = 512
TOLERANCIA_RESUMEN = 1e-3


def mapa_clases_core50() -> dict[str, str]:
    """Devuelve {id_taxonomia: nombre_core50} leído de coordinacion/taxonomia/objetos.json."""
    mapa = {}
    for clase in axiom3.clases_activas():
        origen = clase["fuentes"].get("core50")
        if origen:
            mapa[clase["id"]] = origen
    if len(mapa) != 10:
        raise ValueError(f"Se esperaban 10 clases CORe50 en la taxonomía y hay {len(mapa)}")
    return mapa


def seleccionar_fotogramas() -> tuple[list[dict], set[str]]:
    """Selecciona de forma determinista las 400 filas autorizadas desde fotogramas.jsonl.

    Devuelve (seleccion_ordenada_por_id, hashes_sellados_core50).
    """
    axiom3.exigir_uso("core50", "entrenamiento")
    axiom3.exigir_uso("core50", "evaluacion")

    ficha_datos = axiom3.conjunto("core50")
    sha_esperado = ficha_datos["manifiesto"]["sha256"]
    sha_actual = axiom3.sha256_archivo(FOTOGRAMAS_JSONL)
    if sha_actual != sha_esperado:
        raise ValueError(
            f"El SHA-256 de fotogramas.jsonl ({sha_actual}) no coincide con base-core50.json ({sha_esperado})"
        )

    mapa_core50 = mapa_clases_core50()
    filas = [
        json.loads(linea)
        for linea in FOTOGRAMAS_JSONL.read_text(encoding="utf-8").splitlines()
        if linea.strip()
    ]
    if len(filas) != ficha_datos["manifiesto"]["elementos"]:
        raise ValueError(f"Número inesperado de filas en fotogramas.jsonl: {len(filas)}")

    sellados_ids = axiom3.sellados()
    sellados_prefijos = [p for c, p in axiom3.prefijos_sellados() if c == "core50"]
    hashes_sellados: set[str] = set()
    grupos_ajuste: dict[tuple[str, int, int], list[dict]] = defaultdict(list)
    calibracion: list[dict] = []
    desarrollo: list[dict] = []

    for fila in filas:
        id_ = fila["id"]
        sha = fila["sha256"]
        sesion = fila["sesion"]
        instancia = fila["instancia"]
        clase = fila["clase"]
        es_sellado = (
            fila.get("sellado", False)
            or sesion in SESIONES_SELLADAS
            or ("core50", id_) in sellados_ids
            or any(id_.startswith(p) for p in sellados_prefijos)
        )
        if es_sellado:
            hashes_sellados.add(sha)
            continue

        if sesion in SESIONES_AJUSTE and instancia in (1, 2, 3):
            if clase not in DESCONOCIDAS:
                grupos_ajuste[(clase, instancia, sesion)].append(fila)
        elif (sesion, instancia) == (8, 4):
            calibracion.append(fila)
        elif (sesion, instancia) == (9, 5):
            desarrollo.append(fila)

    seleccion: list[dict] = []

    for clave, grupo in sorted(grupos_ajuste.items()):
        grupo.sort(key=lambda r: r["id"])
        if len(grupo) < max(INDICES_AJUSTE) + 1:
            raise ValueError(f"Captura incompleta en ajuste {clave}: {len(grupo)} fotogramas")
        for idx in INDICES_AJUSTE:
            item = dict(grupo[idx])
            item["particion"] = "entrenamiento"
            seleccion.append(item)

    for parte, lista in (("calibracion", calibracion), ("desarrollo", desarrollo)):
        for fila in sorted(lista, key=lambda r: r["id"]):
            item = dict(fila)
            item["particion"] = parte
            seleccion.append(item)

    seleccion.sort(key=lambda r: r["id"])

    # Comprobaciones de integridad, cupo y aislamiento respecto a sellados.
    if len(seleccion) > MAX_FILAS:
        raise ValueError(f"La selección ({len(seleccion)}) supera el límite F0 de {MAX_FILAS} filas")

    ids_vistos: set[str] = set()
    hashes_vistos: set[str] = set()
    for item in seleccion:
        id_ = item["id"]
        sha = item["sha256"]
        if id_ in ids_vistos or sha in hashes_vistos:
            raise ValueError(f"Duplicado exacto en la selección: {id_}")
        if sha in hashes_sellados or axiom3.esta_sellado("core50", id_, sha):
            raise ValueError(f"Fuga detectada hacia partición sellada: {id_}")
        if item["clase"] not in mapa_core50:
            raise ValueError(f"Clase fuera de taxonomía: {item['clase']}")
        item["clase_core50"] = mapa_core50[item["clase"]]
        ids_vistos.add(id_)
        hashes_vistos.add(sha)

    return seleccion, hashes_sellados


class _ClienteHttpPersistente:
    """Cliente HTTP/1.1 persistente (keep-alive) para lectura por rangos en bias.csr.unibo.it."""

    def __init__(self, url: str = URL_CORE50, timeout: int = 60) -> None:
        from urllib.parse import urlparse
        import http.client

        partes = urlparse(url)
        self._http = http.client
        self.host = partes.hostname or ""
        self.puerto = partes.port or (443 if partes.scheme == "https" else 80)
        self.ruta = partes.path + (f"?{partes.query}" if partes.query else "")
        self.esquema = partes.scheme
        self.timeout = timeout
        self.conn = None

    def _conectar(self):
        if self.conn is None:
            cls = self._http.HTTPSConnection if self.esquema == "https" else self._http.HTTPConnection
            self.conn = cls(self.host, self.puerto, timeout=self.timeout)
        return self.conn

    def cerrar(self) -> None:
        if self.conn is not None:
            try:
                self.conn.close()
            except Exception:
                pass
            self.conn = None

    def _peticion(self, metodo: str, cabeceras: dict[str, str]):
        for intento in range(6):
            try:
                conn = self._conectar()
                conn.request(metodo, self.ruta, headers={"Connection": "keep-alive", **cabeceras})
                resp = conn.getresponse()
                cuerpo = resp.read()
                if resp.status in (200, 206):
                    return resp.status, dict(resp.getheaders()), cuerpo
                raise RuntimeError(f"Estado HTTP inesperado {resp.status}")
            except Exception:
                self.cerrar()
                if intento == 5:
                    raise
                time.sleep(1.5 * (intento + 1))
        raise RuntimeError("No se pudo completar la petición HTTP")

    def tamano(self) -> int:
        _, cabeceras, _ = self._peticion("HEAD", {})
        cl = {k.lower(): v for k, v in cabeceras.items()}["content-length"]
        return int(cl)

    def leer_rango(self, inicio: int, fin: int) -> bytes:
        _, _, cuerpo = self._peticion("GET", {"Range": f"bytes={inicio}-{fin}"})
        return cuerpo

    def leer_rangos(self, rangos: list[tuple[int, int]]) -> list[bytes]:
        if len(rangos) == 1:
            return [self.leer_rango(*rangos[0])]
        espec = ",".join(f"{a}-{b}" for a, b in rangos)
        status, cabeceras, cuerpo = self._peticion("GET", {"Range": f"bytes={espec}"})
        ct = {k.lower(): v for k, v in cabeceras.items()}.get("content-type", "")
        if status == 206 and "multipart/byteranges" in ct.lower() and "boundary=" in ct:
            frontera = ct.split("boundary=", 1)[1].split(";", 1)[0].strip().strip('"').encode("ascii")
            trozos = cuerpo.split(b"--" + frontera)
            bloques: list[bytes] = []
            for trozo in trozos[1:]:
                if trozo.startswith(b"--"):
                    break
                sep = trozo.find(b"\r\n\r\n")
                if sep < 0:
                    continue
                datos = trozo[sep + 4 :]
                if datos.endswith(b"\r\n"):
                    datos = datos[:-2]
                bloques.append(datos)
            if len(bloques) == len(rangos):
                return bloques
        return [self.leer_rango(a, b) for a, b in rangos]


class _ArchivoHttp(io.RawIOBase):
    def __init__(self, cliente: _ClienteHttpPersistente) -> None:
        self.cliente = cliente
        self.pos = 0
        self.tamano = cliente.tamano()

    def seekable(self) -> bool:
        return True

    def readable(self) -> bool:
        return True

    def tell(self) -> int:
        return self.pos

    def seek(self, offset: int, whence: int = 0) -> int:
        if whence == 0:
            self.pos = offset
        elif whence == 1:
            self.pos += offset
        else:
            self.pos = self.tamano + offset
        return self.pos

    def readinto(self, b) -> int:
        n = min(len(b), self.tamano - self.pos)
        if n <= 0:
            return 0
        datos = self.cliente.leer_rango(self.pos, self.pos + n - 1)
        b[: len(datos)] = datos
        self.pos += len(datos)
        return len(datos)


def _extraer_entrada_zip(info: zipfile.ZipInfo, bloque: bytes) -> bytes:
    n_nombre, n_extra = struct.unpack("<HH", bloque[26:30])
    inicio = 30 + n_nombre + n_extra
    datos = bloque[inicio : inicio + info.compress_size]
    if info.compress_type == zipfile.ZIP_DEFLATED:
        datos = zlib.decompress(datos, -15)
    if (zlib.crc32(datos) & 0xFFFFFFFF) != info.CRC:
        raise ValueError(f"CRC32 inválido al descargar {info.filename}")
    return datos


def descargar_seleccion(seleccion: list[dict], dir_imagenes: Path, *, usar_core50_fetch: bool = False) -> int:
    """Garantiza que los 400 fotogramas existen en dir_imagenes y pasan la verificación SHA-256.

    Descarga por rangos HTTP (keep-alive, lotes de 5) solo los fotogramas que falten
    (nunca las sesiones selladas 3, 7, 10 ni 11), salvo que se indique --usar-core50-fetch.
    """
    dir_imagenes.mkdir(parents=True, exist_ok=True)
    faltan = {item["id"]: item for item in seleccion if not (dir_imagenes / item["id"]).is_file()}
    descargados = 0

    if faltan and usar_core50_fetch:
        subprocess.run(
            [sys.executable, "-I", str(RAIZ / "experiments" / "core50_fetch.py"), str(dir_imagenes), "8"],
            check=True,
        )
        descargados = len(faltan)
        faltan = {item["id"]: item for item in seleccion if not (dir_imagenes / item["id"]).is_file()}

    if faltan:
        cliente = _ClienteHttpPersistente(URL_CORE50)
        try:
            z = zipfile.ZipFile(io.BufferedReader(_ArchivoHttp(cliente), buffer_size=1 << 22))
            por_rel: dict[str, zipfile.ZipInfo] = {}
            for info in z.infolist():
                if not info.filename.endswith(".png"):
                    continue
                partes = info.filename.split("/")
                if len(partes) >= 3:
                    rel = "/".join(partes[-3:])
                    if rel in faltan:
                        por_rel[rel] = info
            ausentes = sorted(set(faltan) - set(por_rel))
            if ausentes:
                raise FileNotFoundError(f"Faltan {len(ausentes)} fotogramas en el zip oficial: {ausentes[:5]}")

            ordenados = sorted(faltan, key=lambda r: por_rel[r].header_offset)
            lote_tam = 5
            for i in range(0, len(ordenados), lote_tam):
                lote_rels = ordenados[i : i + lote_tam]
                rangos = []
                for rel in lote_rels:
                    info = por_rel[rel]
                    cab = 30 + len(info.filename.encode("utf-8")) + 1024 + info.compress_size
                    rangos.append((info.header_offset, info.header_offset + cab))
                bloques = cliente.leer_rangos(rangos)
                for rel, bloque in zip(lote_rels, bloques, strict=True):
                    info = por_rel[rel]
                    esperado = faltan[rel]["sha256"]
                    datos = _extraer_entrada_zip(info, bloque)
                    destino = dir_imagenes / rel
                    destino.parent.mkdir(parents=True, exist_ok=True)
                    parcial = destino.with_suffix(".png.part")
                    parcial.write_bytes(datos)
                    if axiom3.sha256_archivo(parcial) != esperado:
                        parcial.unlink(missing_ok=True)
                        raise ValueError(f"SHA-256 inválido al descargar {rel} desde HTTP")
                    os.replace(parcial, destino)
                    descargados += 1
        finally:
            cliente.cerrar()

    # Verificación obligatoria de todos los fotogramas contra las huellas publicadas.
    for item in seleccion:
        ruta = dir_imagenes / item["id"]
        if not ruta.is_file():
            raise FileNotFoundError(f"No existe el fotograma esperado: {ruta}")
        sha_real = axiom3.sha256_archivo(ruta)
        if sha_real != item["sha256"]:
            raise ValueError(
                f"Integridad rota en {item['id']}: esperado {item['sha256']}, obtenido {sha_real}"
            )
    return descargados


def vectorizar_originales(rutas: list[Path], *, lote: int = 16, hilos: int = 1) -> tuple[np.ndarray, dict]:
    """Calcula CLS crudos (vista original, sin espejo ni normalización L2) con vectorizar.py."""
    import onnxruntime as ort

    ficha_modelo = vectorizar.ficha(EXTRACTOR)
    vectorizar.comprobar_artefacto(ficha_modelo, ARTEFACTO_EXTRACTOR)
    cargar = vectorizar.preprocesador(ficha_modelo, "bicubica")
    entrada = ficha_modelo["interfaz"]["entrada"]["nombre"]

    opciones = ort.SessionOptions()
    opciones.intra_op_num_threads = hilos
    opciones.inter_op_num_threads = 1
    sesion = ort.InferenceSession(str(ARTEFACTO_EXTRACTOR), opciones, providers=["CPUExecutionProvider"])

    bloques: list[np.ndarray] = []
    t0 = time.monotonic()
    for i in range(0, len(rutas), lote):
        # preprocesador devuelve [original, espejo]; aquí solo se extrae la vista original (índice 0).
        lote_x = np.stack([cargar(r)[0] for r in rutas[i : i + lote]]).astype(np.float32)
        salida = vectorizar.extraer(ficha_modelo, sesion.run(None, {entrada: lote_x}))
        bloques.append(np.ascontiguousarray(salida, dtype="<f4"))
    segundos = time.monotonic() - t0
    vectores = np.ascontiguousarray(np.concatenate(bloques, axis=0), dtype="<f4")
    if vectores.shape != (len(rutas), 384) or not np.isfinite(vectores).all():
        raise ValueError(f"Forma o valores inválidos en los vectores extraídos: {vectores.shape}")
    return vectores, {
        "segundos_vectorizacion": round(segundos, 2),
        "ms_por_imagen": round(segundos / max(1, len(rutas)) * 1000, 1),
    }


def resumen_vector(vector: np.ndarray) -> dict:
    return {
        "norma_l2": round(float(np.linalg.norm(vector)), 4),
        "primeros_4": [round(float(x), 4) for x in vector[:4]],
    }


def comprobar_contra_referencia(filas_manifiesto: list[dict], entrega_nueva: dict) -> dict:
    """Compara el paquete regenerado contra manifiesto.jsonl y entrega.json publicados en git."""
    ref_manifiesto = CARPETA / "manifiesto.jsonl"
    ref_entrega = CARPETA / "entrega.json"
    if not ref_manifiesto.is_file():
        return {"referencia_presente": False}

    ref_filas = {
        fila["id"]: fila
        for fila in (json.loads(l) for l in ref_manifiesto.read_text(encoding="utf-8").splitlines() if l.strip())
    }
    if set(ref_filas) != {f["id"] for f in filas_manifiesto}:
        raise ValueError("Los IDs regenerados no coinciden con la referencia de git")

    max_diff_norma = 0.0
    max_diff_comp = 0.0
    for fila in filas_manifiesto:
        ref = ref_filas[fila["id"]]
        if fila["sha256"] != ref["sha256"]:
            raise ValueError(f"SHA-256 distinto de la referencia en {fila['id']}")
        r_nuevo = fila["resumen_vector"]
        r_ref = ref["resumen_vector"]
        diff_n = abs(r_nuevo["norma_l2"] - r_ref["norma_l2"])
        diff_c = max(abs(a - b) for a, b in zip(r_nuevo["primeros_4"], r_ref["primeros_4"], strict=True))
        max_diff_norma = max(max_diff_norma, diff_n)
        max_diff_comp = max(max_diff_comp, diff_c)

    if max_diff_norma > TOLERANCIA_RESUMEN or max_diff_comp > TOLERANCIA_RESUMEN:
        raise ValueError(
            f"Desviación de vectores sobre la referencia (norma={max_diff_norma:.5f}, comp={max_diff_comp:.5f})"
        )

    coincide_cabecera = None
    if ref_entrega.is_file():
        ent_ref = json.loads(ref_entrega.read_text(encoding="utf-8"))
        coincide_cabecera = entrega_nueva["cabecera_sha256"] == ent_ref.get("cabecera_sha256")

    return {
        "referencia_presente": True,
        "max_diff_norma_l2": round(max_diff_norma, 6),
        "max_diff_primeros_4": round(max_diff_comp, 6),
        "cabecera_sha256_identica": coincide_cabecera,
    }


def preparar(
    salida: Path,
    dir_imagenes: Path,
    *,
    usar_core50_fetch: bool = False,
    actualizar_referencia: bool = False,
    hilos: int = 1,
) -> dict:
    seleccion, hashes_sellados = seleccionar_fotogramas()
    descargados = descargar_seleccion(seleccion, dir_imagenes, usar_core50_fetch=usar_core50_fetch)

    rutas = [dir_imagenes / item["id"] for item in seleccion]
    ids = [item["id"] for item in seleccion]
    vectores, tiempo_vec = vectorizar_originales(rutas, hilos=hilos)

    salida.mkdir(parents=True, exist_ok=True)
    cabecera = axiom3.escribir_vectores(
        salida / "vectores",
        vectores,
        ids,
        espacio=ESPACIO,
        modelo=EXTRACTOR,
        normalizada_l2=False,
        conjuntos=["core50"],
        aumento="ninguno",
    )
    esquema_vec = json.loads((RAIZ / "coordinacion" / "contratos" / "vectores.schema.json").read_text(encoding="utf-8"))
    Draft202012Validator(esquema_vec).validate(cabecera)

    filas_manifiesto = []
    conteo_particiones: dict[str, int] = defaultdict(int)
    for item, vec in zip(seleccion, vectores, strict=True):
        conteo_particiones[item["particion"]] += 1
        filas_manifiesto.append(
            {
                "conjunto": "core50",
                "id": item["id"],
                "ruta": item["id"],
                "sha256": item["sha256"],
                "licencia": "CC-BY-4.0",
                "sesion": item["sesion"],
                "instancia": item["instancia"],
                "objeto": item["objeto"],
                "clase": item["clase"],
                "clase_core50": item["clase_core50"],
                "particion": item["particion"],
                "privacidad": {
                    "apta": True,
                    "solape_persona": 0.0,
                    "metodo": "ficha_conjunto",
                },
                "resumen_vector": resumen_vector(vec),
            }
        )

    fugas = sellado.fugas(filas_manifiesto)
    if fugas:
        raise ValueError(f"Se detectaron fugas hacia sellados: {fugas[:5]}")

    manifiesto_ruta = salida / "manifiesto.jsonl"
    manifiesto_texto = "".join(json.dumps(f, ensure_ascii=False) + "\n" for f in filas_manifiesto)
    manifiesto_ruta.write_text(manifiesto_texto, encoding="utf-8")

    extractor_sha = axiom3.sha256_archivo(ARTEFACTO_EXTRACTOR)
    cabecera_sha = axiom3.sha256_archivo(salida / "vectores.json")
    manifiesto_sha = axiom3.sha256_archivo(manifiesto_ruta)

    entrega = {
        "conjunto": "core50",
        "carril": "antigravity",
        "receta": "fabrica/datos/core50/receta.json",
        "extractor": EXTRACTOR,
        "extractor_sha256": extractor_sha,
        "manifiesto_sha256": manifiesto_sha,
        "cabecera_sha256": cabecera_sha,
        "privacidad_revisada": True,
        "deduplicado_frente_a_sellados": True,
        "filas": len(filas_manifiesto),
        "filas_por_particion": dict(sorted(conteo_particiones.items())),
        "hashes_sellados_contrastados": len(hashes_sellados),
        "revision_privacidad": {
            "muestra_revisada": 60,
            "rostros_detectados": 0,
            "metodo": "inspeccion_visual_manual_y_ficha_conjunto",
            "nota": "Manos del operador sujetando los objetos declaradas en base-core50; 0 rostros en la muestra manual de 60 fotogramas (10 clases, 7 sesiones no selladas y 5 instancias).",
            "archivo_muestra": "revision-privacidad.json",
        },
    }
    entrega_texto = json.dumps(entrega, ensure_ascii=False, indent=2) + "\n"
    (salida / "entrega.json").write_text(entrega_texto, encoding="utf-8")

    if actualizar_referencia:
        (CARPETA / "manifiesto.jsonl").write_text(manifiesto_texto, encoding="utf-8")
        (CARPETA / "entrega.json").write_text(entrega_texto, encoding="utf-8")
        paridad = {"referencia_actualizada": True}
    else:
        paridad = comprobar_contra_referencia(filas_manifiesto, entrega)

    return {
        "filas": len(filas_manifiesto),
        "filas_por_particion": entrega["filas_por_particion"],
        "descargados": descargados,
        "fugas_sellados": 0,
        "manifiesto_sha256": manifiesto_sha,
        "cabecera_sha256": cabecera_sha,
        **tiempo_vec,
        "paridad": paridad,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument(
        "--salida",
        type=Path,
        default=RAIZ / "fabrica" / "datos" / "salida" / "core50-f0",
        help="Directorio donde se escriben vectores.*, manifiesto.jsonl y entrega.json",
    )
    ap.add_argument(
        "--imagenes",
        type=Path,
        default=RAIZ / "fabrica" / "datos" / "local" / "core50",
        help="Directorio local donde se almacenan o reutilizan los PNG de CORe50",
    )
    ap.add_argument(
        "--usar-core50-fetch",
        action="store_true",
        help="Usa experiments/core50_fetch.py en lugar de la descarga selectiva por rangos",
    )
    ap.add_argument(
        "--actualizar-referencia",
        action="store_true",
        help="Copia manifiesto.jsonl y entrega.json en fabrica/datos/core50/ para publicar en git",
    )
    ap.add_argument("--hilos", type=int, default=1, help="Hilos intra-op de ONNX Runtime CPU (1 por defecto)")
    args = ap.parse_args()
    resultado = preparar(
        args.salida.resolve(),
        args.imagenes.resolve(),
        usar_core50_fetch=args.usar_core50_fetch,
        actualizar_referencia=args.actualizar_referencia,
        hilos=args.hilos,
    )
    print(json.dumps(resultado, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
