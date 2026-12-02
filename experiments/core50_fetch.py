"""Descarga un subconjunto determinista de CORe50 (CC BY 4.0) leyendo el zip remoto por rangos HTTP.
Solo descarga el directorio central y los fotogramas elegidos (8 por objeto y sesión, equiespaciados).
Uso: python3 -I experiments/core50_fetch.py <destino> [frames_por_sesion]
"""
import io, os, sys, zipfile, zlib, struct, json, urllib.request
from concurrent.futures import ThreadPoolExecutor
URL = 'http://bias.csr.unibo.it/maltoni/download/core50/core50_128x128.zip'

def get(start, end):
    for attempt in range(6):
        try:
            req = urllib.request.Request(URL, headers={'Range': f'bytes={start}-{end}'})
            return urllib.request.urlopen(req, timeout=90).read()
        except Exception:
            if attempt == 5: raise

class HttpFile(io.RawIOBase):
    def __init__(self):
        self.pos = 0
        self.size = int(urllib.request.urlopen(urllib.request.Request(URL, method='HEAD')).headers['Content-Length'])
    def seekable(self): return True
    def readable(self): return True
    def tell(self): return self.pos
    def seek(self, off, whence=0):
        self.pos = off if whence == 0 else self.pos + off if whence == 1 else self.size + off
        return self.pos
    def readinto(self, b):
        n = min(len(b), self.size - self.pos)
        if n <= 0: return 0
        data = get(self.pos, self.pos + n - 1)
        b[:len(data)] = data
        self.pos += len(data)
        return len(data)

dest = sys.argv[1]; per = int(sys.argv[2]) if len(sys.argv) > 2 else 8
z = zipfile.ZipFile(io.BufferedReader(HttpFile(), buffer_size=1 << 22))
infos = [i for i in z.infolist() if i.filename.endswith('.png')]
groups = {}
for info in infos:
    parts = info.filename.split('/')
    groups.setdefault((parts[-3], parts[-2]), []).append(info)
chosen = []
for key, files in sorted(groups.items()):
    files.sort(key=lambda i: i.filename)
    step = len(files) / per
    chosen += [files[int(i * step + step / 2)] for i in range(per)]
print('grupos', len(groups), 'imagenes', len(chosen), flush=True)

def fetch(info):
    out = os.path.join(dest, *info.filename.split('/')[-3:])
    if os.path.exists(out): return
    blob = get(info.header_offset, info.header_offset + 30 + len(info.filename.encode()) + 1024 + info.compress_size)
    name_len, extra_len = struct.unpack('<HH', blob[26:30])
    data = blob[30 + name_len + extra_len: 30 + name_len + extra_len + info.compress_size]
    if info.compress_type == zipfile.ZIP_DEFLATED: data = zlib.decompress(data, -15)
    assert zlib.crc32(data) == info.CRC
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out + '.part', 'wb') as fh: fh.write(data)
    os.replace(out + '.part', out)

with ThreadPoolExecutor(16) as pool:
    for i, _ in enumerate(pool.map(fetch, chosen)):
        if i % 400 == 0: print(i, flush=True)
json.dump([c.filename for c in chosen], open(os.path.join(dest, 'manifest.json'), 'w'))
print('ok', flush=True)
