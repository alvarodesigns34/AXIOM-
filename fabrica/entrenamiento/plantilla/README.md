# Plantilla de recetas de entrenamiento

Desde la raíz del checkout, con Python 3.12:

```sh
python3 -m venv fabrica/entrenamiento/local/venv
. fabrica/entrenamiento/local/venv/bin/activate
python -m pip install -r fabrica/entrenamiento/plantilla/requirements.txt
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python fabrica/entrenamiento/plantilla/humo.py fabrica/entrenamiento/salida/plantilla
```

La prueba genera una matriz sintética, comprueba el grafo ONNX, compara la inferencia CPU contra NumPy y valida la ficha con el esquema del registro. La ficha y el entorno se guardan en la salida ignorada. La prueba cabe en el límite F0 de 15 minutos de CPU.

Para una receta, separa entrenamiento, exportación y comprobación. Declara las cinco semillas de `receta.py` y registra el commit, los cambios locales, la plataforma y las dependencias con `entorno()`. Usa `axiom3.exigir_uso()` antes de abrir datos, verifica procedencia y hashes, y limita la entrada a las particiones autorizadas. Registra el tipo, la forma y el preprocesado exactos del ONNX y cita las licencias primarias de pesos, código y datos. `escribir_ficha(..., publicar=True)` escribe una ficha versionada validada en el registro. Las métricas sin sellar, el entorno y los artefactos binarios se guardan por separado. Ejecuta el validador común antes del push.
