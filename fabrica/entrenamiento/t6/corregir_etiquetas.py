"""T6 · Reconstruye las etiquetas de local/t6/conjunto.json con la lectura correcta de la confianza.

Hasta el 2026-12-10, datos.py trataba como negativas las etiquetas con confianza «1.0» (solo aceptaba «1»). Este
script relee los CSV de Open Images para las MISMAS imágenes ya descargadas (sin cambiar la selección), separa
positivas (≥ 0,5) y negativas, y vuelve a aplicar el veto de privacidad: se retira toda imagen con una etiqueta
positiva de persona, parte del cuerpo, arma, documento o matrícula, y se borra su copia local.

Uso: python3 -I fabrica/entrenamiento/t6/corregir_etiquetas.py
"""
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from datos import ARCHIVOS, IMG, META, SALIDA, sensibles  # noqa: E402


def main():
    conjunto = json.load(open(SALIDA))
    prohibidas = sensibles()
    informe = {}
    for particion, datos in conjunto["particiones"].items():
        imgs = datos["imagenes"]
        pos = {i: set() for i in imgs}
        neg = {i: set() for i in imgs}
        with open(META / ARCHIVOS[particion][0], newline="") as f:
            r = csv.reader(f)
            next(r)
            for img, _src, lab, conf in r:
                if img in pos:
                    (pos if float(conf) >= 0.5 else neg)[img].add(lab)
        veto = {i for i in imgs if pos[i] & prohibidas}
        antes = sum(len(v["pos"]) for v in imgs.values())
        for i in list(imgs):
            if i in veto:
                del imgs[i]
                (IMG / particion / f"{i}.jpg").unlink(missing_ok=True)
                continue
            imgs[i]["pos"] = sorted(pos[i])
            imgs[i]["neg"] = sorted(neg[i] - pos[i])
        informe[particion] = {"imagenes": len(imgs), "vetadas_ahora": len(veto), "positivas_antes": antes,
                              "positivas_ahora": sum(len(v["pos"]) for v in imgs.values()),
                              "negativas_ahora": sum(len(v["neg"]) for v in imgs.values())}
    conjunto["correccion_2026_12_10"] = informe
    json.dump(conjunto, open(SALIDA, "w"))
    print(json.dumps(informe, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
