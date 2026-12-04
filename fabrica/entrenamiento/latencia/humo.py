"""Reproduce el banco con una cabeza sintética en el entorno de la auditoría."""
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[3]
BASE = RAIZ / "fabrica/entrenamiento"
sys.path.insert(0, str(BASE / "plantilla"))
import numpy as np
from receta import escribir_json, leer_json, sesion_cpu

sys.path.insert(0, str(BASE / "laboratorio"))
from robustez import Serie, comparar


def contrastar_cpu(captura, wasm):
    assert captura["formato"] == "base64-float32-le" and captura["lote"] == 1
    sesion = sesion_cpu(RAIZ / "public/models/dinov2s-q8.onnx")
    ids, candidatos, referencia = [], [], []
    for muestra in captura["muestras"]:
        ids.append(muestra["id"])
        entrada = np.frombuffer(base64.b64decode(muestra["entrada"], validate=True), dtype="<f4").reshape(1, 3, 224, 224)
        cls = np.frombuffer(base64.b64decode(muestra["cls"], validate=True), dtype="<f4").reshape(384)
        candidatos.append(cls)
        referencia.append(sesion.run(["last_hidden_state"], {"pixel_values": entrada})[0][0, 0])
    espacio = "dinov2s-q8-cls-v1"
    return comparar(
        Serie(tuple(ids), np.array(referencia), espacio, "ORT CPU", 1),
        Serie(tuple(ids), np.array(candidatos), espacio, f"ORT Web WASM {wasm}", 1),
    )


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
    with tempfile.TemporaryDirectory(dir=destino) as temporal:
        captura = Path(temporal) / "r8.json"
        medido = subprocess.check_output([
            "node", str(BASE / "latencia/medir.mjs"), "--chromium", cromio,
            "--cabeza", str(destino / "cabeza.onnx"), "--politica", str(destino / "politica.json"),
            "--cabeza-json", str(destino / "cabeza.json"), "--lotes", "1,2,8",
            "--captura-r8", str(captura),
            "--repeticiones", "8", "--calentamientos", "1",
        ], cwd=RAIZ, text=True)
        informe = json.loads(medido)
        informe["r8_ort_cpu_contra_wasm"] = contrastar_cpu(leer_json(captura), informe["ort_web"])
    politica = leer_json(destino / "politica.json")
    referencia, cabeza, _ = informe["variantes"]
    paridad = informe["equivalencia_cabezas"]
    assert paridad["cambios_clase"] == paridad["cambios_top1"] == 0
    assert max(paridad["error_puntuacion_max"], paridad["error_confianza_max"]) < 1e-5
    assert set(informe["sensibilidad_lotes"]) == {"1", "2", "8"}
    informe["metricas_auditoria"] = {
        "bytes_referencia": referencia["artefacto"]["bytes"],
        "cabeza_coincide_sha256": int(politica["artefacto_onnx_sha256"] == cabeza["artefacto"]["sha256"]),
        "coseno_cls_minimo": informe["metricas"]["referencia-con-cabeza"]["coseno_minimo"],
        "r8_pares_cpu_wasm": informe["r8_ort_cpu_contra_wasm"]["n"],
        "lotes_verificados": len(informe["sensibilidad_lotes"]),
        "cambios_clase_json_onnx": paridad["cambios_clase"],
    }
    escribir_json(destino / "latencia.json", informe)
    escribir_json(destino / "auditoria.json", {"metricas": informe["metricas_auditoria"]})


if __name__ == "__main__":
    ejecutar()
