"""Pruebas de las herramientas F1-K1 a K5 sin red externa: servidor HTTP local con rangos y zip ZipCrypto sintético."""
import hashlib
import io
import json
import struct
import sys
import tempfile
import threading
import unittest
import zipfile
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI)); sys.path.insert(0, str(AQUI.parent / 'comun'))
import huellas  # noqa: E402
import objectnet_rangos as on  # noqa: E402
import red_segura as red  # noqa: E402
import s2_preparar as s2p  # noqa: E402
import huellas_k5  # noqa: E402

RECURSOS: dict[str, bytes] = {}


class Servidor(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def do_GET(self):
        if self.path.startswith('/redir'):
            self.send_response(302); self.send_header('Location', 'http://otro.ejemplo/x'); self.end_headers(); return
        datos = RECURSOS.get(self.path)
        if datos is None:
            self.send_response(404); self.end_headers(); return
        rango = self.headers.get('Range')
        if rango:
            a, b = (int(x) for x in rango.split('=')[1].split('-'))
            b = min(b, len(datos) - 1)
            self.send_response(206); self.send_header('Content-Range', f'bytes {a}-{b}/{len(datos)}')
            cuerpo = datos[a:b + 1]
        else:
            self.send_response(200); cuerpo = datos
        self.send_header('Content-Length', str(len(cuerpo))); self.end_headers(); self.wfile.write(cuerpo)


def zip_zipcrypto(entradas: dict[str, bytes], pwd: bytes) -> bytes:
    """Zip almacenado (sin compresión) con cifrado PKWARE tradicional, como el de ObjectNet."""
    tabla = [0] * 256
    for i in range(256):
        c = i
        for _ in range(8):
            c = (c >> 1) ^ 0xEDB88320 if c & 1 else c >> 1
        tabla[i] = c
    crc1 = lambda ch, crc: (crc >> 8) ^ tabla[(crc ^ ch) & 0xFF]

    def cifrar(datos: bytes, crc: int) -> bytes:
        k = [0x12345678, 0x23456789, 0x34567890]

        def act(c):
            k[0] = crc1(c, k[0]); k[1] = ((k[1] + (k[0] & 0xFF)) * 134775813 + 1) & 0xFFFFFFFF; k[2] = crc1(k[1] >> 24, k[2])
        for c in pwd:
            act(c)
        out = bytearray()
        for p in bytes(11) + bytes([crc >> 24]) + datos:
            t = (k[2] | 2) & 0xFFFF
            out.append(p ^ (((t * (t ^ 1)) >> 8) & 0xFF)); act(p)
        return bytes(out)

    cuerpo, central = bytearray(), bytearray()
    for nombre, datos in entradas.items():
        n = nombre.encode(); crc = zlib.crc32(datos); cif = cifrar(datos, crc); off = len(cuerpo)
        cuerpo += struct.pack('<IHHHHHIIIHH', 0x04034B50, 20, 1, 0, 0, 0x21, crc, len(cif), len(datos), len(n), 0) + n + cif
        central += struct.pack('<IHHHHHHIIIHHHHHII', 0x02014B50, 20, 20, 1, 0, 0, 0x21, crc, len(cif), len(datos), len(n),
                               0, 0, 0, 0, 0, off) + n
    fin = struct.pack('<IHHHHIIH', 0x06054B50, 0, 0, len(entradas), len(entradas), len(central), len(cuerpo), 0)
    return bytes(cuerpo + central + fin)


def png(color, tam=(64, 48), patron=False) -> bytes:
    from PIL import Image
    a = np.zeros((tam[1], tam[0], 3), np.uint8); a[:] = color
    if patron:
        a[:, : tam[0] // 2] = 255 - np.array(color, np.uint8)
    b = io.BytesIO(); Image.fromarray(a).save(b, 'PNG'); return b.getvalue()


class ConServidor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(('127.0.0.1', 0), Servidor)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = f'http://127.0.0.1:{cls.srv.server_port}'

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def cliente(self, total=10 ** 7, respuesta=10 ** 6, tope=None):
        return red.Cliente({'127.0.0.1'}, total, respuesta, tope_fase=tope, proxies={}, esquemas=('http',))


class RedSegura(ConServidor):
    def test_fase_sin_autorizar_no_abre_conexiones(self):
        p = json.loads((AQUI.parents[1] / 'coordinacion' / 'presupuesto.json').read_text())
        self.assertFalse(p['fases']['F2']['autorizada'])
        with self.assertRaises(red.RedNoAutorizada):
            red.Cliente.de_fase('F2', 10, 10)

    def test_hosts_de_la_autorizacion_condicionada(self):
        p = json.loads((AQUI.parents[1] / 'coordinacion' / 'presupuesto.json').read_text())
        p['fases']['F1']['autorizada'] = True
        hosts, tope = red.limites_fase('F1', p)
        self.assertIn('open-images-dataset.s3.amazonaws.com', hosts); self.assertIn('objectnet.dev', hosts)
        self.assertEqual(tope, 20 * 1024 ** 3)
        c = red.Cliente(hosts, max_total=10 * 1024 ** 4, max_respuesta=10 ** 6, tope_fase=tope)
        self.assertEqual(c.max_total, tope)   # pedir 10 TB da el tope de la fase
        for url in ('http://objectnet.dev/x', 'https://cdn.ejemplo/x', 'https://u:p@objectnet.dev/x'):
            with self.assertRaises(red.RedNoAutorizada):
                c.comprobar_url(url)

    def test_redireccion_aborta(self):
        with self.assertRaisesRegex(red.RedNoAutorizada, 'redirección 302'):
            self.cliente().obtener(self.base + '/redir')

    def test_topes_por_respuesta_y_total(self):
        RECURSOS['/grande'] = b'x' * 300_000
        with self.assertRaisesRegex(red.RedNoAutorizada, 'anuncia|supera'):
            self.cliente(respuesta=100_000).obtener(self.base + '/grande')
        c = self.cliente(total=500_000, respuesta=400_000)
        c.obtener(self.base + '/grande')
        with self.assertRaisesRegex(red.RedNoAutorizada, 'tope total'):
            c.obtener(self.base + '/grande')
        self.assertLessEqual(c.total, 500_000)

    def test_rangos_exactos(self):
        RECURSOS['/r'] = bytes(range(256)) * 10
        c = self.cliente()
        self.assertEqual(c.obtener(self.base + '/r', (10, 19)), bytes(range(10, 20)))
        self.assertEqual(c.longitud(self.base + '/r'), 2560)


class ObjectNet(ConServidor):
    def montar(self):
        self.pwd = b'clave-de-prueba'
        self.imgs = {f'objectnet-1.0/images/{c}/{i}.png': png((i * 40, 10, 200), patron=c == 'mug')
                     for c in ('mug', 'scissors', 'banana') for i in range(4)}
        RECURSOS['/on.zip'] = zip_zipcrypto({'objectnet-1.0/LICENSE': b'licencia', **self.imgs}, self.pwd)
        c = red.Cliente({'127.0.0.1'}, 10 ** 7, 10 ** 6, proxies={}, esquemas=('http',))
        return zipfile.ZipFile(red.ArchivoRemoto(c, self.base + '/on.zip', bloque=4096)), c

    def test_listar_seleccionar_y_extraer_por_rangos(self):
        zf, c = self.montar()
        l = on.listar(zf)
        self.assertEqual(l['clases'], {'banana': 4, 'mug': 4, 'scissors': 4})
        self.assertEqual(l['cifradas'], 13)
        corr = {'mug': 'taza', 'scissors': 'tijeras'}      # banana no está en la taxonomía
        sel = on.seleccionar([i.filename for i in zf.infolist()], corr, 2, semilla=7)
        self.assertEqual(sel, on.seleccionar(sorted(self.imgs, reverse=True), corr, 2, semilla=7))  # reproducible
        self.assertEqual({k: len(v) for k, v in sel.items()}, {'taza': 2, 'tijeras': 2})
        with tempfile.TemporaryDirectory() as t:
            filas = on.extraer(zf, sel, Path(t) / 'local' / 's3', self.pwd)
            for f in filas:
                self.assertEqual(f['sha256'], hashlib.sha256(self.imgs[f['id']]).hexdigest())
            with self.assertRaises(ValueError):
                on.extraer(zf, sel, Path(t) / 'publico', self.pwd)
        self.assertLess(c.total, len(RECURSOS['/on.zip']) + 4096 * 4)

    def test_extraer_reanuda_y_reconstruir_sin_red(self):
        zf, c = self.montar()
        corr = {'mug': 'taza', 'scissors': 'tijeras'}
        sel = on.seleccionar([i.filename for i in zf.infolist()], corr, 2, semilla=7)
        with tempfile.TemporaryDirectory() as t:
            salida = Path(t) / 'local' / 's3'
            completo = on.extraer(zf, sel, salida, self.pwd)
            # Corte simulado: queda una sola fila en el manifiesto; la reanudación solo descarga las que faltan.
            man = salida / 'manifiesto.jsonl'
            man.write_text(man.read_text().splitlines()[0] + '\n')
            antes = c.total
            self.assertEqual(on.extraer(zf, sel, salida, self.pwd), completo)
            self.assertLess(c.total - antes, sum(f['bytes'] for f in completo) + 4096 * 8)
            # Sin manifiesto: se rehace emparejando CRC-32 y tamaño, sin descargar datos de imágenes.
            man.unlink()
            antes = c.total
            self.assertEqual(sorted(map(json.dumps, on.reconstruir(zf, sel, salida))), sorted(map(json.dumps, completo)))
            self.assertEqual(c.total, antes)
            with self.assertRaises(ValueError):
                on.reconstruir(zf, sel, Path(t) / 'publico')

    def test_contrasena_incorrecta(self):
        zf, _ = self.montar()
        with self.assertRaises(RuntimeError):
            zf.read(next(iter(self.imgs)), pwd=b'mala')

    def test_quitar_borde_solo_en_memoria(self):
        from PIL import Image
        self.assertEqual(on.quitar_borde(Image.new('RGB', (10, 8))).size, (8, 6))


class Huellas(unittest.TestCase):
    def test_dhash_estable_ante_reescalado_y_distinto_entre_imagenes(self):
        from PIL import Image
        rng = np.random.default_rng(0)
        a = Image.fromarray((rng.random((90, 120, 3)) * 255).astype(np.uint8)).resize((240, 180))
        b = Image.fromarray((rng.random((90, 120, 3)) * 255).astype(np.uint8)).resize((240, 180))
        ha, hb, ha2 = huellas.dhash(a), huellas.dhash(b), huellas.dhash(a.resize((160, 120)))
        self.assertTrue(huellas.cercanos_dhash([ha2], [ha])[0])
        self.assertFalse(huellas.cercanos_dhash([hb], [ha])[0])

    def test_exclusiones_solo_devuelven_ids_del_carril(self):
        sellada = 0x0F0F_0F0F_0F0F_0F0F
        man = [{'conjunto': 'openimages', 'id': 'tr1', 'dhash': huellas.a_hex(sellada ^ 0b111)},      # 3 bits: excluir
               {'conjunto': 'openimages', 'id': 'tr2', 'dhash': huellas.a_hex(sellada ^ 0xFF)},       # 8 bits: no
               {'conjunto': 'openimages', 'id': 'tr3', 'sha256': 'ab' * 32},                          # exacto
               {'conjunto': 'openimages', 'id': 'tr4'}]
        v = np.eye(3)
        r = huellas.exclusiones(man, [sellada], vectores_candidatos=v, ids_vectores=['tr2', 'tr4', 'x'],
                                vectores_sellados=np.array([[0, 1, 0.01]]),
                                sellados_exactos=[{'conjunto': 'openimages', 'id': 'otro', 'sha256': 'ab' * 32}])
        self.assertEqual(r['excluir'], ['tr1', 'tr3', 'tr4'])
        self.assertEqual(r['coincidencias_por_capa'], {'exacto': 1, 'dhash': 1, 'vector': 1})
        self.assertEqual(r['sin_dhash'], 2)
        texto = json.dumps(r)
        self.assertNotIn('otro', texto); self.assertNotIn(huellas.a_hex(sellada), texto)

    def test_compromiso_y_guardado_privado(self):
        c1 = huellas.compromiso([3, 1, 2]); c2 = huellas.compromiso([1, 2, 3])
        self.assertEqual(c1, c2); self.assertEqual(c1['n'], 3)
        with tempfile.TemporaryDirectory() as t:
            with self.assertRaises(ValueError):
                huellas.guardar_privadas({'a': 1}, Path(t) / 'publico' / 'h.json')
            self.assertEqual(huellas.guardar_privadas({'a': 1}, Path(t) / 'local' / 'h.json')['n'], 1)


class PrepararS2(ConServidor):
    def test_recortes_registro_privado_y_sin_huerfanos(self):
        RECURSOS['/test/img1.jpg'] = png((10, 200, 30), (100, 80), patron=True)
        RECURSOS['/test/img2.jpg'] = png((200, 10, 30), (100, 80))
        RECURSOS['/test/img4.jpg'] = png((1, 2, 3), (100, 80))
        lic = 'https://creativecommons.org/licenses/by/2.0/'
        md5 = s2p.md5_b64(RECURSOS['/test/img1.jpg'])
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            (d / 'rec.jsonl').write_text(''.join(json.dumps(r) + '\n' for r in [
                {'imagen': 'img1', 'clase': 'taza', 'oi': 'x', 'caja': [0.1, 0.5, 0.2, 0.9]},
                {'imagen': 'img1', 'clase': 'desconocido', 'oi': 'y', 'caja': [0.5, 1.0, 0.0, 1.0]},
                {'imagen': 'img2', 'clase': 'lata', 'oi': 'z', 'caja': [0.0, 0.3, 0.0, 0.3]},
                {'imagen': 'img3', 'clase': 'lata', 'oi': 'z', 'caja': [0.0, 0.3, 0.0, 0.3]},
                {'imagen': 'img4', 'clase': 'lata', 'oi': 'z', 'caja': [0.0, 0.3, 0.0, 0.3]},
                {'imagen': 'img4', 'clase': 'lata', 'oi': 'z', 'caja': [0.5, 0.4, 0.0, 0.3]}]))   # caja inválida
            t1 = len(RECURSOS['/test/img1.jpg'])
            (d / 'img.csv').write_text('ImageID,License,OriginalMD5,OriginalSize,Rotation\n'
                                       f'img2,{lic},AAAA,999999,90.0\nimg1,{lic},{md5},{t1},0.0\n'
                                       'img3,https://flickr.com/todos-los-derechos,,,\n'
                                       f'img4,{lic},,,\n'
                                       f'img5,{lic},AAAA,{len(RECURSOS["/test/img2.jpg"])},0.0\n')
            antes = s2p.URL; s2p.URL = self.base + '/test/{}.jpg'
            try:
                salida = d / 'local' / 's2'
                with self.assertRaises(ValueError):          # img4 tiene una caja inválida: falla al recortar
                    s2p.preparar(d / 'rec.jsonl', d / 'img.csv', salida, self.cliente())
                self.assertFalse((salida / 'recortes' / 's2-00004.png').exists())   # ni un recorte huérfano de img4
                filas = d / 'rec.jsonl'
                filas.write_text(''.join(l + '\n' for l in filas.read_text().splitlines()[:5]))
                r = s2p.preparar(filas, d / 'img.csv', salida, self.cliente())
            finally:
                s2p.URL = antes
            self.assertEqual(r['recuento']['licencia_no_cc_by'], 1)
            self.assertEqual(r['recuento']['ya_preparada'], 2)           # img1 e img2, de la ejecución anterior
            self.assertEqual(r['recortes'], 4)
            priv = {json.loads(l)['imagen']: json.loads(l) for l in (salida / 'imagenes.jsonl').read_text().splitlines()}
            self.assertTrue(priv['img1']['md5_coincide'])
            self.assertFalse(priv['img2']['md5_aplicable']); self.assertIsNone(priv['img2']['md5_coincide'])  # copia reescalada
            self.assertEqual(priv['img2']['rotation_csv'], '90.0')
            self.assertEqual(priv['img1']['sha256_original'], hashlib.sha256(RECURSOS['/test/img1.jpg']).hexdigest())
            self.assertEqual(set(json.loads((salida / 'huellas.json').read_text())), {'img1', 'img2', 'img4'})
            self.assertEqual(json.loads((salida / 'recortes' / 'manifest.json').read_text()),
                             ['s2-00000.png', 's2-00001.png', 's2-00002.png', 's2-00004.png'])

    def test_recortes_sin_perfil_icc(self):
        from PIL import Image
        b = io.BytesIO()
        Image.new('RGB', (40, 30), (9, 99, 199)).save(b, 'PNG', icc_profile=b'perfil' * 1000)
        RECURSOS['/test/img6.jpg'] = b.getvalue()
        lic = 'https://creativecommons.org/licenses/by/2.0/'
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            (d / 'rec.jsonl').write_text(json.dumps({'imagen': 'img6', 'clase': 'taza', 'oi': 'x',
                                                     'caja': [0.0, 1.0, 0.0, 1.0]}) + '\n')
            (d / 'img.csv').write_text(f'ImageID,License,OriginalMD5,OriginalSize,Rotation\nimg6,{lic},,,0.0\n')
            antes = s2p.URL; s2p.URL = self.base + '/test/{}.jpg'
            try:
                s2p.preparar(d / 'rec.jsonl', d / 'img.csv', d / 'local' / 's2', self.cliente())
            finally:
                s2p.URL = antes
            datos = (d / 'local' / 's2' / 'recortes' / 's2-00000.png').read_bytes()
            self.assertNotIn(b'iCCP', datos)
            self.assertEqual(Image.open(io.BytesIO(datos)).getpixel((5, 5)), (9, 99, 199))

    def test_md5_aplicable_que_no_coincide_se_descarta(self):
        RECURSOS['/test/img5.jpg'] = png((5, 5, 5), (40, 30))
        lic = 'https://creativecommons.org/licenses/by/2.0/'
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            (d / 'rec.jsonl').write_text(json.dumps({'imagen': 'img5', 'clase': 'x', 'oi': 'x', 'caja': [0, 1, 0, 1]}) + '\n')
            (d / 'img.csv').write_text(f'ImageID,License,OriginalMD5,OriginalSize,Rotation\nimg5,{lic},AAAA,'
                                       f'{len(RECURSOS["/test/img5.jpg"])},0.0\n')
            antes = s2p.URL; s2p.URL = self.base + '/test/{}.jpg'
            try:
                r = s2p.preparar(d / 'rec.jsonl', d / 'img.csv', d / 'local' / 's2', self.cliente())
            finally:
                s2p.URL = antes
            self.assertEqual(r['recuento'], {'md5_no_coincide': 1}); self.assertEqual(r['recortes'], 0)

    def test_caja_px(self):
        self.assertEqual(s2p.caja_px([0.1, 0.5, 0.2, 0.9], 100, 80), (10, 16, 50, 72))
        with self.assertRaises(ValueError):
            s2p.caja_px([0.5, 0.4, 0, 1], 10, 10)


class HuellasK5(ConServidor):
    def test_leer_entrada_con_rango_exacto(self):
        b = io.BytesIO()
        datos = {'core50_128x128/s1/o1/a.png': png((1, 2, 3)), 'core50_128x128/s3/o1/b.png': png((9, 9, 9), patron=True)}
        with zipfile.ZipFile(b, 'w') as z:
            for k, (n, d) in enumerate(datos.items()):
                z.writestr(zipfile.ZipInfo(n), d, compress_type=zipfile.ZIP_DEFLATED if k else zipfile.ZIP_STORED)
        RECURSOS['/c50.zip'] = b.getvalue()
        c = red.Cliente({'127.0.0.1'}, 10 ** 7, 10 ** 6, proxies={}, esquemas=('http',))
        zf = zipfile.ZipFile(red.ArchivoRemoto(c, self.base + '/c50.zip', bloque=1024))
        for i in zf.infolist():
            antes = c.total
            self.assertEqual(huellas_k5.leer_entrada(c, self.base + '/c50.zip', i, len(RECURSOS['/c50.zip'])), datos[i.filename])
            self.assertLessEqual(c.total - antes, 30 + len(i.filename) + 256 + i.compress_size)   # solo su rango

    def test_excluir_solo_con_lo_sellado(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t) / 'local' / 'huellas'
            sellada, permitida = 0x0F0F0F0F0F0F0F0F, 0xF0F0F0F0F0F0F0F0
            huellas.guardar_privadas({'core50:s3/o1/x.png': sellada}, d / 's1-sellado.json')
            huellas.guardar_privadas({'core50:s1/o1/y.png': permitida}, d / 's1-permitido.json')
            huellas.guardar_privadas({}, d / 's2.json'); huellas.guardar_privadas({}, d / 's3.json')
            man = [{'id': 'a', 'conjunto': 'core50', 'sha256': '0' * 64, 'dhash': huellas.a_hex(permitida)},
                   {'id': 'b', 'conjunto': 'openimages', 'sha256': '1' * 64, 'dhash': huellas.a_hex(sellada ^ 0b111)}]
            r = huellas_k5.excluir(man, d)
            self.assertEqual(r['excluir'], ['b'])          # el permitido no excluye; el casi duplicado sellado sí
            self.assertEqual(r['coincidencias_por_capa']['dhash'], 1)


if __name__ == '__main__':
    unittest.main()
