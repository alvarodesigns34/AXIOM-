"""Reproduce la exportación de humo con la arquitectura oficial fijada."""
import subprocess
import sys
from pathlib import Path

CARPETA = Path(__file__).resolve().parent
BASE = CARPETA.parent
from exportar import FUENTE


if __name__ == "__main__":
    (BASE / "local").mkdir(parents=True, exist_ok=True)
    subprocess.run(["bash", str(CARPETA / "obtener.sh")], check=True)
    subprocess.run([
        sys.executable, str(CARPETA / "exportar.py"),
        str(BASE / "local" / f"dinov2-{FUENTE}.tar.gz"), str(BASE / "salida/receta-paridad"), "--humo",
    ], check=True)
