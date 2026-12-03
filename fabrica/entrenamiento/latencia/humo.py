"""Reproduce el banco con una cabeza sintética en el entorno de la auditoría."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[3]
BASE = RAIZ / "fabrica/entrenamiento"
sys.path.insert(0, str(BASE / "plantilla"))
from receta import escribir_json, leer_json


def ejecutar():
    cromio = os.environ.get("CHROMIUM_AXIOM") or shutil.which("chromium")
    if not cromio:
        raise RuntimeError("Instala Chromium o indica su ejecutable con CHROMIUM_AXIOM")
    if not (RAIZ / "node_modules/onnxruntime-web/package.json").is_file():
        env = dict(os.environ)
        env.setdefault("npm_config_cache", str(BASE / "local/npm-cache"))
        subprocess.run(["npm", "ci", "--no-audit", "--no-fund"], cwd=RAIZ, env=env, check=True)

    destino = BASE / "salida/receta-latencia"
    subprocess.run([sys.executable, str(BASE / "t1/humo.py"), str(destino)], cwd=RAIZ, check=True)
    medido = subprocess.check_output([
        "node", str(BASE / "latencia/medir.mjs"), "--chromium", cromio,
        "--cabeza", str(destino / "cabeza.onnx"), "--politica", str(destino / "politica.json"),
        "--repeticiones", "8", "--calentamientos", "1",
    ], cwd=RAIZ, text=True)
    informe = json.loads(medido)
    politica = leer_json(destino / "politica.json")
    referencia, cabeza = informe["variantes"]
    informe["metricas_auditoria"] = {
        "bytes_referencia": referencia["artefacto"]["bytes"],
        "cabeza_coincide_sha256": int(politica["artefacto_onnx_sha256"] == cabeza["artefacto"]["sha256"]),
        "coseno_cls_minimo": informe["metricas"]["referencia-con-cabeza"]["coseno_minimo"],
    }
    escribir_json(destino / "latencia.json", informe)
    escribir_json(destino / "auditoria.json", {"metricas": informe["metricas_auditoria"]})


if __name__ == "__main__":
    ejecutar()
