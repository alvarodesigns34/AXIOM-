# C3 · Conocimiento previo de categorías con abstención

Se ajusta una cabeza de prototipos sobre el CLS crudo de 384 dimensiones de `dinov2s-q8-cls-v1`. Antes de promediar, normaliza cada CLS. Una muestra por instancia y sesión evita ponderar más las grabaciones largas. Cada instancia pesa igual dentro de su clase. La cabeza vuelve a normalizar el CLS y emite una similitud por clase. El archivo `politica.json` fija el orden de clases, SHA-256 de la cabeza, umbral y coeficientes de calibración. La aplicación de esta política consiste en abstenerse si el umbral es nulo o el máximo queda por debajo de él.

## Diseño de desarrollo

| Partición | Sesiones | Instancias de cada clase | Uso |
| --- | --- | --- | --- |
| Ajuste | 1, 2, 4, 5, 6 | 1–3 | Un CLS por instancia y sesión en cada semilla |
| Calibración | 8 | 4 | Umbral y sigmoide de acierto top-1 |
| Desarrollo | 9 | 5 | Comprobación sin ajustar parámetros |

Se reservan pelota y rotulador como desconocidas de este protocolo. Son clases de la taxonomía que el prototipo deja deliberadamente fuera de su vocabulario. Todos los conjuntos de ajuste, calibración y desarrollo se separan por captura e instancia. Se ejecutan las cinco semillas declaradas y se exporta la primera, elegida de antemano.

El umbral maximiza la cobertura observada en calibración con precisión ≥0,95 e incluye de forma conjunta las puntuaciones empatadas. Si no hay umbral factible, la cabeza se abstiene siempre. Desarrollo comprueba si esa precisión se mantiene con el umbral fijo y publica tamaños de muestra, cobertura, precisión, AUROC, exactitud equilibrada, peor clase y ECE top-1. ECE mide el acierto top-1 frente a su probabilidad calibrada en diez intervalos de ancho fijo. El 0,95 en calibración es una regla de desarrollo, no un límite de confianza ni una autorización para generar etiquetas automáticas. Para comparar con producción y calcular IC emparejados, el evaluador necesita predicciones comparables para las mismas unidades y el protocolo independiente de la fase autorizada.

## Entrada autorizada

Se requiere un paquete de antigravity bajo `fabrica/entrenamiento/local/`. El entrenador usa `axiom3.exigir_uso` y verifica la licencia por fila, la procedencia de los vectores, sus hashes, el manifiesto, las particiones, duplicados exactos y el solape con personas. El carril de datos certifica la revisión de privacidad y la deduplicación frente a las particiones reservadas. La receta no abre las imágenes ni consulta sus particiones reservadas.

- `entrega.json` contiene `conjunto: "core50"`, `carril: "antigravity"`, `extractor_sha256`, `manifiesto_sha256`, `cabecera_sha256`, `privacidad_revisada: true` y `deduplicado_frente_a_sellados: true`.
- `manifiesto.jsonl` contiene `id`, `ruta` relativa en el paquete del carril de datos, `sha256` de la imagen, `licencia: "CC-BY-4.0"`, `sesion`, `instancia` dentro de su categoría, `clase_core50` con el nombre de origen de la taxonomía y `privacidad: {"apta": true, "solape_persona": 0.0}`. Se excluyen las sesiones selladas 3, 7, 10 y 11 y cualquier combinación fuera de la tabla. Antes de leer vectores, la receta consulta el mecanismo común de sellado por ID, ruta o SHA-256. El límite es de 512 filas vectoriales.
- `vectores.json`, `.npy` y `.jsonl` siguen el contrato común. El espacio es `dinov2s-q8-cls-v1`, el modelo es `dinov2s-q8@1.0.0`, `conjuntos: ["core50"]`, `normalizada_l2: false`, `aumento: "ninguno"`. Los IDs deben identificar exactamente las filas del manifiesto. El CLS se obtiene con el preprocesado de producción, sin centrado ni vista especular.

Desde la raíz, con el entorno de la plantilla:

```sh
base=fabrica/entrenamiento
. "$base/local/venv/bin/activate"
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python "$base/t1/humo.py" "$base/salida/t1-humo"
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python "$base/t1/entrenar.py" \
  "$base/local/core50-f0" "$base/salida/t1-core50"
```

El primer comando prueba el contrato del paquete, comprobaciones de privacidad y partición, las cinco semillas, las métricas, el ONNX y la ficha con vectores artificiales. El segundo requiere la entrega autorizada real. Ambos escriben resultados de desarrollo con `sellado: false` y guardan sus binarios en la carpeta ignorada.

## Ejecución completa de F0

Desde la raíz, tras instalar el entorno, el lanzador valida la coordinación, ejecuta las cinco semillas y mide el artefacto exacto exportado en Chromium frente al extractor de referencia:

```sh
base=fabrica/entrenamiento
bash "$base/t1/ejecutar-f0.sh" --humo "$base/salida/t1-f0-humo"
bash "$base/t1/ejecutar-f0.sh" --paquete "$base/local/core50-f0" "$base/salida/t1-core50-f0"
```

Usa un directorio nuevo por ejecución. `latencia.json` solo se publica en ese directorio cuando Chromium termina correctamente. `CHROMIUM_AXIOM` permite seleccionar otro ejecutable de Chromium. Un paquete ausente o inválido detiene el flujo antes de exportar un modelo real.

Los paquetes se ordenan por ID, de modo que un cambio en el orden de transporte no cambie las muestras elegidas por semilla. El umbral agrupa empates con una ordenación y una suma acumulada. En la semilla exportada, la calibración y las métricas usan las puntuaciones del ONNX ejecutado en ORT CPU y verificadas contra NumPy. Las demás semillas cuantifican estabilidad con NumPy. El informe incluye mínimo, mediana, máximo y el número de semillas con valor para cada métrica. Estos rangos describen semillas sobre el mismo desarrollo. La prueba de humo compara la regla de calibración con una búsqueda exhaustiva en 200 entradas sintéticas y comprueba el caso de puntuaciones float32 adyacentes.

La cabeza de integración se escribe como `cabeza.json` junto al ONNX y la política del banco. Su formato sigue el contrato de la app y conserva los pesos, el umbral y la calibración. La prueba valida su esquema y contrasta sus puntuaciones con ORT CPU. Se guarda como salida experimental sin publicarla en la app.

## Reproducir C3 con A0 de CORe50

Usa la referencia A0 integrada en `340900b` y la receta fijada para esa entrega (`00f816f`). Estas son las instrucciones preferentes para reproducir los resultados reales de C3. Las cinco semillas y la selección de la primera quedaron prerregistradas. [Protocolo del integrador](../../../coordinacion/solicitudes/claude-20261203-c3-desbloqueado.md) · [Informe de resultados](resultados-a0-f0/README.md)

Desde la raíz, instala los requisitos de A0 en un entorno separado:

```bash
base=fabrica/entrenamiento
python3 -m venv "$base/local/venv-a0"
"$base/local/venv-a0/bin/python" -m pip install -r fabrica/datos/core50/requirements.txt
```

Ejecuta la receta sin parches. Si la máquina usa proxy HTTP y su DNS directo no resuelve el host oficial, usa `fabrica/entrenamiento/t1/regenerar_a0_cloud.py` como entrada de Python. Este adaptador conserva la receta de A0 y limita el transporte al host oficial y a respuestas HTTP por rangos. La receta sigue validando los CRC y SHA-256 antes de vectorizar.

```bash
base=fabrica/entrenamiento
entrada=fabrica/datos/core50/preparar.py
# Con proxy HTTP y DNS directo no disponible:
# entrada="$base/t1/regenerar_a0_cloud.py"
codigo=0
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONHASHSEED=0 \
  "$base/local/venv-a0/bin/python" "$entrada" \
    --salida "$base/local/core50-f0" --imagenes "$base/local/core50-imagenes" \
    2> "$base/local/regeneracion-a0.stderr" || codigo=$?
if [ "$codigo" -ne 0 ]; then
  test "$codigo" -eq 1 &&
    tail -1 "$base/local/regeneracion-a0.stderr" |
    grep -Eq '^ValueError: Desviación de vectores sobre la referencia \(norma=[0-9.]+, comp=[0-9.]+\)$' || exit 1
fi

"$base/local/venv-a0/bin/python" fabrica/evaluacion/paridad_paquete.py "$base/local/core50-f0" \
  > "$base/local/paridad-core50-f0.json" || exit 1
jq -e '.ok == true and .datos_identicos == true and .vectores.filas == 400' \
  "$base/local/paridad-core50-f0.json" || exit 1
bash "$base/t1/ejecutar-f0.sh" --paquete "$base/local/core50-f0" "$base/salida/t1-core50-f0"
```

Para repetir la comprobación de robustez sin ajustar ni recalibrar:

```bash
base=fabrica/entrenamiento
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONHASHSEED=0 \
  "$base/local/venv-a0/bin/python" "$base/t1/robustez_a0.py" \
  "$base/local/core50-f0" "$base/local/core50-imagenes" \
  "$base/salida/t1-core50-f0/cabeza.json" "$base/salida/t1-core50-f0/robustez.json"
```
