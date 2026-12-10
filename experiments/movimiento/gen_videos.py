"""Vídeos deterministas con verdad conocida (fotos reales de Open Images validation como mundo y como objeto)."""
from pathlib import Path as _P; RAIZ = _P(__file__).resolve().parents[2]
import os; os.makedirs(str(RAIZ) + '/local/movimiento/videos', exist_ok=True)
import glob, json, random, subprocess, sys
from pathlib import Path
import numpy as np
from PIL import Image
OUT = Path(str(RAIZ) + '/local/movimiento/videos')
fotos = sorted(glob.glob(str(RAIZ) + '/local/t6/img/validation/*.jpg'))
W, H, FPS, DUR = 480, 360, 15, 6.0
def cam(esc, t): return (t * 140 if t < 3 else 420) if esc == 'paneo_y_objeto' else 0 if esc == 'fija' else t * 80
def obj(esc, t):
    if esc == 'paneo_y_objeto': return (420 + 40 + (t - 3) * 120, 150) if t >= 3 else None
    if esc == 'fija': return (40 + t * 65, 150)
    return (300 + t * 60, 150)
verdad = {}
for esc in ('paneo_y_objeto', 'fija', 'paneo_con_objeto'):
    for semilla in range(8):
        rnd = random.Random(1000 * semilla + len(esc))
        while True:
            im = Image.open(rnd.choice(fotos)).convert('RGB')
            if im.width >= 400: break
        mundo = im.resize((1400, H), Image.Resampling.BICUBIC) if im.width / im.height < 2 else im.resize((1400, H))
        # La foto se estira a panorámica; para no repetir textura plana, se mezcla con una segunda foto en mosaico.
        segunda = Image.open(rnd.choice(fotos)).convert('RGB').resize((700, H))
        mundo.paste(segunda, (700, 0))
        pieza = Image.open(rnd.choice(fotos)).convert('RGB').resize((56, 56))
        nombre = f'{esc}-{semilla}'
        cmd = ['ffmpeg', '-y', '-loglevel', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}', '-r', str(FPS), '-i', '-',
               '-c:v', 'libvpx', '-b:v', '1500k', '-pix_fmt', 'yuv420p', str(OUT / f'{nombre}.webm')]
        pr = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        for k in range(int(DUR * FPS)):
            t = k / FPS
            ox = int(round(cam(esc, t)))
            fr = mundo.crop((ox, 0, ox + W, H)).copy()
            o = obj(esc, t)
            if o: fr.paste(pieza, (int(round(o[0] - ox)), int(o[1])))
            pr.stdin.write(fr.tobytes())
        pr.stdin.close(); pr.wait()
        verdad[nombre] = {'esc': esc}
json.dump(verdad, open(OUT / 'verdad.json', 'w'))
print(len(verdad), 'vídeos')
