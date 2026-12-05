"""Regenera solo los recortes del registro F2-T1 certificado, sin originales persistentes."""
import argparse
from collections import Counter, defaultdict, deque
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import hashlib
from http.client import IncompleteRead
from itertools import islice
import json
import resource
import time
from urllib.error import URLError
import zipfile

from PIL import Image

from ejecutar import PLAN, presupuesto_cpu
from paquetes import exigir_fase, recepcion_integrada, registro, validar_uso
from receta import LOCAL, axiom3, entorno, escribir_json, exigir_ruta, leer_json
from regenerar import ruta_recorte
from reproducir_f1 import S3, caja_px, subconjunto
import huellas
from huellas_k5 import URL_CORE50, leer_entrada
from red_segura import ArchivoRemoto, Cliente, RedNoAutorizada, limites_fase


def firma(datos):
    return hashlib.sha256(datos).hexdigest()


def comprobar(datos, esperado, nombre):
    if firma(datos) != esperado:
        raise ValueError(f"{nombre}: SHA-256 distinto del registro")


def huella(imagen):
    return huellas.a_hex(huellas.dhash(imagen))


def ya_verificado(destino, fila):
    if not destino.is_file():
        return False
    if axiom3.sha256_archivo(destino) != fila["sha256"]:
        raise ValueError(f"El recorte local {fila['id']} difiere del registro")
    return True


def guardar(destino, datos, fila):
    comprobar(datos, fila["sha256"], fila["id"])
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporal = destino.with_suffix(".png.tmp")
    temporal.write_bytes(datos)
    temporal.replace(destino)


def reintentar(cargar):
    for intento in range(5):
        try:
            return cargar()
        except (URLError, TimeoutError, ConnectionError, IncompleteRead) as e:
            # La denegación del entorno requiere autorización y no es un fallo transitorio.
            if "403" in str(e) or intento == 4:
                raise
            time.sleep(2**intento)
        except RedNoAutorizada as e:
            # Cliente conserva el código HTTP en este mensaje. Redirecciones, límites y permisos
            # tienen otros mensajes y siguen deteniendo la descarga de inmediato.
            estado = str(e).split(maxsplit=2)[:2]
            if (len(estado) != 2 or estado[0] != "HTTP"
                    or estado[1] not in {"500", "502", "503", "504"} or intento == 4):
                raise
            time.sleep(5 * 2**intento)


def core50(base, filas, cliente):
    pendientes = []
    fuentes = Counter()
    for f in filas:
        destino = ruta_recorte(base, f)
        if ya_verificado(destino, f):
            fuentes["recorte_reutilizado"] += 1
            continue
        anterior = exigir_ruta(LOCAL / "core50-imagenes" / f["id"], LOCAL)
        if anterior.is_file() and axiom3.sha256_archivo(anterior) == f["sha256"]:
            datos = anterior.read_bytes()
            fuentes["fotograma_local_certificado"] += 1
            guardar(destino, datos, f)
            continue
        pendientes.append((f, destino))
    if pendientes:
        remoto = ArchivoRemoto(cliente, URL_CORE50, bloque=1024**2)
        with zipfile.ZipFile(remoto) as zf:
            ids = {f["id"] for f, _ in pendientes}
            entradas = {i.filename.split("core50_128x128/", 1)[-1]: i for i in zf.infolist()
                        if i.filename.split("core50_128x128/", 1)[-1] in ids}

        def obtener(tarea):
            f, destino = tarea
            datos = reintentar(lambda: leer_entrada(cliente, URL_CORE50, entradas[f["id"]], remoto.tam))
            with Image.open(BytesIO(datos)) as im:
                if huella(im) != f["dhash"]:
                    raise ValueError(f"{f['id']}: dHash distinto del registro")
            guardar(destino, datos, f)

        with ThreadPoolExecutor(8) as hilos:
            for _ in hilos.map(obtener, pendientes):
                fuentes["fotograma_remoto_certificado"] += 1
                n = fuentes["fotograma_remoto_certificado"]
                if n % 100 == 0:
                    print(f"CORe50: {n}/{len(pendientes)} fotogramas remotos verificados", flush=True)
    return dict(fuentes)


def reconstruir_imagen(datos, imagen, tareas):
    """Verifica el original y todos los PNG de esta imagen antes de persistirlos."""
    f0 = tareas[0][0]
    comprobar(datos, f0["sha256_original"], imagen)
    with Image.open(BytesIO(datos)) as im:
        # El registro T1b incluye huellas calculadas tras decodificar a RGB.
        # En ambos caminos el SHA-256 del original y de cada PNG debe coincidir.
        if huella(im) != f0["dhash"] and huella(im.convert("RGB")) != f0["dhash"]:
            raise ValueError(f"{imagen}: dHash del original distinto del registro")
        recortes = []
        for f, destino in tareas:
            if (f["sha256_original"], f["dhash"], f["fuente"]) != (f0["sha256_original"], f0["dhash"], f0["fuente"]):
                raise ValueError(f"{imagen}: procedencia inconsistente")
            with BytesIO() as salida:
                im.crop(caja_px(*im.size, f)).convert("RGB").save(salida, format="PNG", icc_profile=None, optimize=False)
                png = salida.getvalue()
                comprobar(png, f["sha256"], f["id"])
            recortes.append((destino, png, f))
        return recortes


def map_con_limite(hilos, obtener, tareas):
    """Acota las peticiones pendientes también en Python 3.12."""
    cola = deque(hilos.submit(obtener, tarea) for tarea in islice(tareas, 16))
    while cola:
        yield cola.popleft().result()
        tarea = next(tareas, None)
        if tarea is not None:
            cola.append(hilos.submit(obtener, tarea))


def openimages(base, filas, cliente):
    por_imagen = defaultdict(list)
    reutilizados = 0
    for f in filas:
        destino = ruta_recorte(base, f)
        if ya_verificado(destino, f):
            reutilizados += 1
        else:
            por_imagen[f["imagen"]].append((f, destino))

    def obtener(tarea):
        imagen, filas_img = tarea
        subset = subconjunto(filas_img[0][0])
        if subset not in {"train", "validation"}:
            raise ValueError("Solo se admite train o validation de Open Images")
        datos = reintentar(lambda: cliente.obtener(f"{S3}/{subset}/{imagen}.jpg"))
        for destino, png, f in reconstruir_imagen(datos, imagen, filas_img):
            guardar(destino, png, f)
        return len(filas_img)

    # La primera petición comprueba la ruta e integridad antes de encolar el resto.
    tareas = iter(por_imagen.items())
    primera = next(tareas, None)
    if primera is None:
        return {"recorte_reutilizado": reutilizados, "recorte_regenerado": 0}
    nuevos = obtener(primera)
    with ThreadPoolExecutor(8) as hilos:
        for i, n in enumerate(map_con_limite(hilos, obtener, tareas), start=2):
            nuevos += n
            if i % 500 == 0:
                print(f"Open Images: {i}/{len(por_imagen)} originales verificados", flush=True)
    return {"recorte_reutilizado": reutilizados, "recorte_regenerado": nuevos}


def principal():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--registro", type=lambda r: exigir_ruta(r, LOCAL), required=True)
    p.add_argument("--recepcion", required=True)
    p.add_argument("--salida", type=lambda r: exigir_ruta(r, LOCAL), required=True)
    args = p.parse_args()
    inicio, reloj = time.process_time(), time.monotonic()
    fase = exigir_fase("F2", "Regeneración T1")
    e = recepcion_integrada(args.recepcion, "F2-T1")
    filas, digest = registro(args.registro, e, leer_json(PLAN)["pliegues"])
    validar_uso(e)
    hosts, tope = limites_fase("F2", carril="codex")
    if not {"bias.csr.unibo.it", "open-images-dataset.s3.amazonaws.com"} <= hosts:
        raise PermissionError("Los orígenes oficiales deben figurar en el presupuesto F2-T1")
    tope = min(tope, int(fase["max_datos_gb"] * 10**9))
    args.salida.mkdir(parents=True, exist_ok=True)
    ruta = args.salida / "descarga.json"
    corridas = []
    if ruta.is_file():
        anterior = leer_json(ruta)
        if anterior["registro_sha256"] != digest:
            raise ValueError("El destino aloja recortes de otro registro")
        corridas = anterior["corridas"]
    consumido = sum(c["bytes_red"] for c in corridas)
    cpu = sum(c["cpu_s"] for c in corridas)
    presupuesto_cpu(fase["max_cpu_horas_por_trabajo"] - cpu / 3600)
    if not consumido < tope:
        raise ValueError("Se agotó el presupuesto de descarga de este trabajo")
    cliente_core = Cliente({"bias.csr.unibo.it"}, min(tope - consumido, 120 * 1024**2),
                           2 * 1024**2, esquemas=("http",))
    cliente_oi = None
    etapa = "core50"
    corrida = {"resultados": {}, "completa": False, "entorno": entorno(("pillow",), ())}
    try:
        corrida["resultados"]["core50"] = core50(args.salida, [f for f in filas if f["conjunto"] == "core50"], cliente_core)
        print(json.dumps({"core50": corrida["resultados"]["core50"]}), flush=True)
        etapa = "openimages-v7"
        restante = tope - consumido - cliente_core.total
        if restante <= 0:
            raise ValueError("Se agotó el presupuesto de descarga de este trabajo")
        cliente_oi = Cliente({"open-images-dataset.s3.amazonaws.com"}, restante, 8 * 1024**2)
        corrida["resultados"][etapa] = openimages(args.salida, [f for f in filas if f["conjunto"] == etapa], cliente_oi)
        corrida["completa"] = True
    except Exception as e:
        corrida["interrupcion"] = {"etapa": etapa, "tipo": type(e).__name__}
        raise
    finally:
        corrida.update(cpu_s=time.process_time() - inicio, pared_s=time.monotonic() - reloj,
                       rss_max_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                       bytes_red=cliente_core.total + (cliente_oi.total if cliente_oi else 0))
        escribir_json(ruta, {"registro_sha256": digest, "corridas": [*corridas, corrida]})


if __name__ == "__main__":
    principal()
