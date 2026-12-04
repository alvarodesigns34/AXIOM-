"""Añade transporte HTTP mediante el proxy del entorno a la receta A0 intacta."""
import http.client
import sys
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import getproxies

raiz = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(raiz / "fabrica/datos/core50"))
import preparar

url_oficial = preparar.URL_CORE50
destino = urlsplit(url_oficial)
proxy = urlsplit(getproxies().get("http", ""))
if (
    destino.scheme != "http" or destino.hostname != "bias.csr.unibo.it"
    or proxy.scheme != "http" or not proxy.hostname or proxy.username or proxy.password
):
    raise RuntimeError("Se necesita el proxy HTTP del entorno para el origen oficial de A0")


class ConexionA0(http.client.HTTPConnection):
    """Mantiene el transporte y reintentos de A0, con enrutamiento y topes HTTP."""

    bytes_get = 0

    def request(self, method, url, body=None, headers=None, *, encode_chunked=False):
        if url != destino.path or method not in {"HEAD", "GET"} or body is not None:
            raise RuntimeError("Petición fuera de la descarga oficial de A0")
        if method == "GET" and not (headers or {}).get("Range", "").startswith("bytes="):
            raise RuntimeError("La descarga de A0 requiere un rango HTTP")
        self.metodo = method
        super().request(method, url_oficial, headers={**(headers or {}), "Host": destino.netloc})

    def getresponse(self):
        respuesta = super().getresponse()
        if self.metodo == "GET":
            longitud = respuesta.getheader("Content-Length")
            clase = type(self)
            if (
                respuesta.status != 206 or not longitud or not longitud.isdecimal()
                or int(longitud) > 16 * 1024**2
                or clase.bytes_get + int(longitud) > 128 * 1024**2
            ):
                respuesta.close()
                raise RuntimeError(f"Rango de A0 rechazado: HTTP {respuesta.status}, longitud {longitud}")
            clase.bytes_get += int(longitud)
        return respuesta


def conectar(cliente):
    if (cliente.esquema, cliente.host, cliente.ruta) != (destino.scheme, destino.hostname, destino.path):
        raise RuntimeError("La receta solicitó otro origen")
    if cliente.conn is None:
        cliente.conn = ConexionA0(proxy.hostname, proxy.port or 80, timeout=cliente.timeout)
    return cliente.conn


preparar._ClienteHttpPersistente._conectar = conectar
try:
    preparar.main()
finally:
    print(f"Transporte A0: {ConexionA0.bytes_get} bytes de respuestas HTTP con rango", file=sys.stderr)
