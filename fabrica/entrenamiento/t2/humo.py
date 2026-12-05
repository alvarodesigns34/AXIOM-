"""Reproduce la exportación de DINOv2-B con pesos inicializados."""

import subprocess

from exportar_base import LOCAL, SALIDA, exportar


if __name__ == "__main__":
    LOCAL.mkdir(parents=True, exist_ok=True)
    subprocess.run(["bash", str(LOCAL.parent / "paridad" / "obtener.sh")], check=True)
    exportar(SALIDA / "receta-t2-base", humo=True)
