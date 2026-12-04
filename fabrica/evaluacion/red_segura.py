"""Transporte HTTP del evaluador para F1 (K1 y K4): lista de hosts, sin redirecciones y con topes.

- **Hosts:** solo los de `presupuesto.json → fases.F1.autorizacion_condicionada.hosts_d2.claude`, y solo por HTTPS.
  Un CDN o destino que no esté en la lista no se usa (condición 8 de la autorización).
- **Redirecciones:** cualquier 3xx aborta. No se sigue ninguna, ni siquiera al mismo host.
- **Topes:** por respuesta y total por trabajo. El tope efectivo es el mínimo entre el pedido y el de la fase
  (`max_datos_gb`): un parámetro nunca amplía lo autorizado. El cuerpo se cuenta al leer, en bloques de 64 KB; el
  exceso posible antes de abortar es < 64 KB por respuesta. No se cuentan cabeceras ni TLS.
- **Fase:** sin `autorizada = true` en la fase pedida, no se abre ninguna conexión.

El proxy del entorno se respeta (urllib lo toma de HTTPS_PROXY); el proxy aplica además su propia lista.
"""
from __future__ import annotations

import json
import threading
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
BLOQUE = 64 * 1024


class RedNoAutorizada(Exception):
    pass


class _SinRedirecciones(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise RedNoAutorizada(f'redirección {code} de {req.full_url} a {newurl}: no se siguen redirecciones')


def limites_fase(fase: str, presupuesto: dict | None = None, carril: str = 'claude') -> tuple[set[str], int]:
    """(hosts permitidos, bytes máximos por trabajo) de la fase. Falla si la fase no está autorizada."""
    p = presupuesto or json.loads((RAIZ / 'coordinacion' / 'presupuesto.json').read_text(encoding='utf-8'))
    f = p['fases'][fase]
    if not f.get('autorizada'):
        raise RedNoAutorizada(f'la fase {fase} no está autorizada: no se abre ninguna conexión')
    hosts = set((f.get('autorizacion_condicionada') or {}).get('hosts_d2', {}).get(carril, []))
    return hosts, int(f['max_datos_gb'] * 1024 ** 3)


class Cliente:
    def __init__(self, hosts: set[str], max_total: int, max_respuesta: int, tope_fase: int | None = None,
                 tiempo: float = 60.0, proxies: dict | None = None, esquemas: tuple[str, ...] = ('https',)):
        if not hosts:
            raise RedNoAutorizada('lista de hosts vacía')
        tope = tope_fase if tope_fase is not None else max_total
        self.hosts, self.esquemas, self.tiempo = set(hosts), esquemas, tiempo
        self.max_total = min(max_total, tope)
        self.max_respuesta = min(max_respuesta, self.max_total)
        self.total = 0
        self._cerrojo = threading.Lock()
        manejadores = [_SinRedirecciones()]
        if proxies is not None:
            manejadores.append(urllib.request.ProxyHandler(proxies))
        self._abridor = urllib.request.build_opener(*manejadores)

    @classmethod
    def de_fase(cls, fase: str, max_total: int, max_respuesta: int, **kw) -> 'Cliente':
        hosts, tope = limites_fase(fase)
        return cls(hosts, max_total, max_respuesta, tope_fase=tope, **kw)

    def comprobar_url(self, url: str) -> None:
        u = urllib.parse.urlsplit(url)
        if u.scheme not in self.esquemas:
            raise RedNoAutorizada(f'esquema {u.scheme!r} no permitido en {url}')
        if (u.hostname or '') not in self.hosts or u.username or u.password:
            raise RedNoAutorizada(f'host no autorizado: {u.hostname!r}')

    def _registrar(self, n: int) -> None:
        with self._cerrojo:
            if self.total + n > self.max_total:
                raise RedNoAutorizada(f'se superaría el tope total de {self.max_total} bytes')
            self.total += n

    def obtener(self, url: str, rango: tuple[int, int] | None = None) -> bytes:
        """GET completo o del rango [inicio, fin] (ambos incluidos). Con rango exige 206 y la longitud exacta."""
        self.comprobar_url(url)
        cab = {'User-Agent': 'axiom3-evaluador/1.0'}
        if rango is not None:
            a, b = rango
            if a < 0 or b < a:
                raise ValueError(f'rango inválido {rango}')
            if b - a + 1 > self.max_respuesta:
                raise RedNoAutorizada(f'el rango pide {b - a + 1} bytes; el tope por respuesta es {self.max_respuesta}')
            cab['Range'] = f'bytes={a}-{b}'
        try:
            r = self._abridor.open(urllib.request.Request(url, headers=cab), timeout=self.tiempo)
        except urllib.error.HTTPError as e:
            raise RedNoAutorizada(f'HTTP {e.code} en {url}') from None
        with r:
            if rango is not None and r.status != 206:
                raise RedNoAutorizada(f'se pidió un rango y la respuesta es {r.status}')
            longitud = r.headers.get('Content-Length')
            if longitud is not None and int(longitud) > self.max_respuesta:
                raise RedNoAutorizada(f'la respuesta anuncia {longitud} bytes; el tope es {self.max_respuesta}')
            partes, n = [], 0
            while True:
                bloque = r.read(BLOQUE)
                if not bloque:
                    break
                n += len(bloque)
                if n > self.max_respuesta:
                    raise RedNoAutorizada(f'la respuesta supera {self.max_respuesta} bytes')
                self._registrar(len(bloque))
                partes.append(bloque)
        datos = b''.join(partes)
        if rango is not None and len(datos) != rango[1] - rango[0] + 1:
            raise RedNoAutorizada(f'el rango devolvió {len(datos)} bytes en vez de {rango[1] - rango[0] + 1}')
        return datos

    def longitud(self, url: str) -> int:
        """Tamaño total del recurso con una petición de 1 byte (Content-Range)."""
        self.comprobar_url(url)
        req = urllib.request.Request(url, headers={'Range': 'bytes=0-0', 'User-Agent': 'axiom3-evaluador/1.0'})
        try:
            r = self._abridor.open(req, timeout=self.tiempo)
        except urllib.error.HTTPError as e:
            raise RedNoAutorizada(f'HTTP {e.code} en {url}') from None
        with r:
            cr = r.headers.get('Content-Range', '')
            r.read(BLOQUE)
            self._registrar(1)
        if r.status != 206 or '/' not in cr:
            raise RedNoAutorizada(f'el servidor no admite rangos ({r.status}, {cr!r})')
        return int(cr.rsplit('/', 1)[1])


class ArchivoRemoto:
    """Archivo de solo lectura sobre HTTP por rangos, con caché de bloques; sirve a zipfile.ZipFile."""

    def __init__(self, cliente: Cliente, url: str, bloque: int = 1024 * 1024):
        self.c, self.url, self.bloque = cliente, url, bloque
        self.tam = cliente.longitud(url)
        self.pos = 0
        self._cache: dict[int, bytes] = {}

    def seekable(self): return True
    def readable(self): return True
    def tell(self): return self.pos

    def seek(self, off, whence=0):
        self.pos = {0: off, 1: self.pos + off, 2: self.tam + off}[whence]
        if self.pos < 0:
            raise ValueError('posición negativa')
        return self.pos

    def _bloque(self, k: int) -> bytes:
        if k not in self._cache:
            a = k * self.bloque
            self._cache[k] = self.c.obtener(self.url, (a, min(a + self.bloque, self.tam) - 1))
            if len(self._cache) > 64:
                self._cache.pop(next(iter(self._cache)))
        return self._cache[k]

    def read(self, n=-1):
        if n is None or n < 0:
            n = self.tam - self.pos
        n = max(0, min(n, self.tam - self.pos))
        out = bytearray()
        while len(out) < n:
            k, desp = divmod(self.pos + len(out), self.bloque)
            out += self._bloque(k)[desp:desp + n - len(out)]
        self.pos += n
        return bytes(out)

    def close(self): pass
