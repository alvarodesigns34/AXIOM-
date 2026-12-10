"""Genera casos de movimiento de cámara con fotos reales (Open Images validation v1) y su verdad conocida."""
from pathlib import Path as _P; RAIZ = _P(__file__).resolve().parents[2]
import json, random, glob
import numpy as np
from PIL import Image
rnd = random.Random(int(__import__('sys').argv[1]) if len(__import__('sys').argv) > 1 else 42)
fotos = sorted(glob.glob(str(RAIZ) + '/local/t6/img/validation/*.jpg'))
rnd.shuffle(fotos); fotos = fotos[1500:] if len(__import__('sys').argv) > 1 else fotos
def luma(im, w, h):
    a = np.asarray(im.convert('L').resize((w, h), Image.Resampling.BILINEAR), dtype=np.float32)
    return [round(float(v), 2) for v in a.ravel()]
def ventana(im, ox, oy, W=360, H=270):
    return im.crop((ox, oy, ox + W, oy + H))
casos = []
i = 0
for tipo in ['paneo'] * 160 + ['luz'] * 40 + ['objeto'] * 40 + ['corte'] * 40 + ['quieto'] * 40:
    while True:
        im = Image.open(fotos[i % len(fotos)]).convert('RGB'); i += 1
        if im.width >= 500 and im.height >= 380: break
    ox, oy = 70, 55
    a = ventana(im, ox, oy)
    verdad = [0.0, 0.0]
    if tipo == 'paneo':
        s = rnd.uniform(4, 54); ang = rnd.uniform(0, 6.283)
        dx, dy = round(s * np.cos(ang)), round(s * np.sin(ang))
        b = ventana(im, ox + dx, oy + dy)
        verdad = [-dx / 360, -dy / 270]
    elif tipo == 'luz':
        b = Image.fromarray(np.clip(np.asarray(a, np.float32) + rnd.choice([-1, 1]) * rnd.uniform(15, 40), 0, 255).astype(np.uint8))
    elif tipo == 'objeto':
        otro = Image.open(fotos[(i + 500) % len(fotos)]).convert('RGB').resize((70, 70))
        a = a.copy(); b = ventana(im, ox, oy).copy()
        x0, y0 = rnd.randint(20, 150), rnd.randint(20, 150)
        a.paste(otro, (x0, y0)); b.paste(otro, (x0 + rnd.randint(30, 80), y0 + rnd.randint(-30, 30)))
    elif tipo == 'corte':
        otra = Image.open(fotos[(i + 1000) % len(fotos)]).convert('RGB')
        b = ventana(otra.resize((max(500, otra.width), max(380, otra.height))), ox, oy)
    else:
        b = a
    # ruido de sensor
    def ruido(x): return Image.fromarray(np.clip(np.asarray(x, np.float32) + np.random.default_rng(i).normal(0, 3, (270, 360, 3)), 0, 255).astype(np.uint8))
    a, b = ruido(a), ruido(b)
    casos.append({'tipo': tipo, 'verdad': verdad, 'a48': luma(a, 48, 36), 'b48': luma(b, 48, 36), 'a16': luma(a, 16, 12), 'b16': luma(b, 16, 12)})
json.dump(casos, open(str(RAIZ) + '/local/movimiento/casos_ego' + ('_val' if len(__import__('sys').argv) > 1 else '') + '.json', 'w'))
print(len(casos))
