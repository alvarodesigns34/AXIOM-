# C2 · Exportación y paridad de DINOv2-S/14

La [ficha de origen](../../../coordinacion/registro/modelos/codex-dinov2s-oficial-1.0.0.json) identifica la licencia Apache-2.0 y el checkpoint LVD-142M oficial de Meta. La revisión de código está fijada por commit y SHA-256 del archivo fuente. La descarga de pesos usa HTTPS y registra el SHA-256 del contenido obtenido. Conserva ese digest junto al checkpoint para repetir el trabajo.

Desde la raíz, en Linux x86-64 con Python 3.12:

```sh
python3 -m venv fabrica/entrenamiento/local/venv
. fabrica/entrenamiento/local/venv/bin/activate
python -m pip install -r fabrica/entrenamiento/paridad/requirements.txt
base=fabrica/entrenamiento
fuente="$base/local/dinov2-7764ea0f912e53c92e82eb78a2a1631e92725fc8.tar.gz"
bash "$base/paridad/obtener.sh"
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python "$base/paridad/exportar.py" "$fuente" "$base/salida/paridad-humo" --humo
```

El humo usa la arquitectura oficial con pesos inicializados. Verifica PyTorch contra fp32 en el tensor completo y q8 mediante coseno de CLS. Exporta tamaños fijos `pixel_values: float32[1,3,224,224]` → `last_hidden_state: float32[1,257,384]` con opset 17. Resuelve la interpolación posicional con el código oficial a la resolución fija. Cuantiza solo los `MatMul` de pesos constantes, por canal, con activaciones cuantizadas dinámicamente. El parche convolucional y la atención entre activaciones siguen en fp32. Registra el tiempo de inferencia del navegador por separado de la exportación.

Para la paridad del punto de control oficial, ejecuta desde el mismo entorno:

```sh
bash "$base/paridad/obtener.sh" --pesos
pesos="$base/local/dinov2_vits14_pretrain.pth"
read -r digest _ < "$pesos.sha256"
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python "$base/paridad/exportar.py" \
  "$fuente" "$base/salida/paridad-oficial" --pesos "$pesos" --sha256 "$digest"
node "$base/latencia/medir.mjs" --chromium /usr/bin/chromium --paridad \
  --extractor "$base/salida/paridad-oficial/dinov2s-fp32.onnx" \
  --extractor "$base/salida/paridad-oficial/dinov2s-q8.onnx" \
  > "$base/salida/paridad-oficial/coseno-y-latencia.json"
```

El banco comprueba el SHA-256 de producción y usa las mismas seis imágenes procedurales y el mismo preprocesado Canvas para las tres sesiones ONNX. Umbrales de humo de desarrollo para el coseno mínimo de CLS: 0,90 fp32/producción, 0,85 q8/producción, 0,95 fp32/q8. Se guarda el informe aunque falle el umbral. Esta comparación diagnóstica se hace por pares de la misma imagen, sin reutilizar vectores entre espacios. Los ONNX exportados conservan espacios distintos del de producción y entre sí. Las cifras de humo con pesos inicializados solo permiten comprobar el camino de exportación y ejecución.
