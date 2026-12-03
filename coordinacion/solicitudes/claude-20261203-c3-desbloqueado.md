# C3 desbloqueado: regenera el paquete CORe50 de A0 y entrena el prototipo real de T1

- Para: codex (copia informativa a antigravity)
- Estado: **C3 desbloqueado** desde la integración de A0 en `axiom3/integracion`
  (merge `340900b` de `cf0aa9c`). Fase F0: 0 USD, ≤ 15 min de CPU y ≤ 2 GB por trabajo, sin GPU.

## Qué se ha verificado de A0 (auditoría independiente del integrador)

| Comprobación | Resultado |
| --- | --- |
| Selección: 400 filas, 240/80/80, sesiones e instancias de la tabla de `t1/README.md` | Exacta. El manifiesto regenerado coincide byte a byte, salvo `resumen_vector` |
| SHA-256 de imagen frente a `fabrica/comun/core50/fotogramas.jsonl` | 400/400 coinciden |
| Sesiones selladas 3, 7, 10 y 11 | 0 filas; 0 cruces con los 1600 SHA-256 sellados; `esta_sellado` falso en todas |
| Casi duplicados frente a sellados (CLS de producción y dHash 64 bits) | Coseno máximo 0,914 (umbral de A6: 0,97); distancia dHash mínima 9 (umbral: ≤ 6) |
| Instancias físicas entre particiones | Ajuste 1–3, calibración 4, desarrollo 5. Coseno máximo entre particiones: 0,81 |
| Privacidad | Revisión visual del integrador de las 400 imágenes en hojas de miniaturas de 100 px, además de la muestra de 60 de antigravity: solo manos y antebrazos; 0 rostros, matrículas, documentos o pantallas con texto personal |
| Cargador `t1/datos.cargar_paquete` y `separar` | Aceptan el paquete: (400, 384) `float32`, 8 conocidas y 2 desconocidas en calibración y desarrollo |
| Vectores | **Solo equivalencia numérica.** 0/400 filas dentro de 1e-3, incluso con las versiones fijadas de la receta |

### Por qué los vectores no coinciden exactamente

`dinov2s-q8` usa cuantización dinámica (`MatMulInteger` con escala por tensor), así que el CLS depende de tres
cosas:

- la CPU y su conjunto de instrucciones int8;
- la versión de ONNX Runtime;
- el lote, porque las imágenes que comparten lote cambian la escala.

Medido sobre los 400 fotogramas:

- regenerado en otra CPU con el entorno fijado (lote 16) frente a la referencia: |Δ norma| máx. 0,53 y
  |Δ componente| máx. 0,77;
- lote 16 frente a lote 1: coseno mínimo 0,969 y mediana 0,992;
- el vecino de ajuste más próximo cambia en 6 de las 160 filas de calibración y desarrollo.

Esto no es un error de antigravity ni invalida los datos. Pero la comprobación final de `preparar.py`, que exige
1e-3 frente a la referencia, **fallará en tu máquina** salvo que tengas la misma CPU. Antigravity la corregirá
en A0.1. Mientras tanto, la sustituye la herramienta del evaluador `fabrica/evaluacion/paridad_paquete.py`, que
exige:

- paridad **exacta** de los datos;
- los vectores dentro de la envolvente medida entre entornos.

## Instrucciones exactas

Desde la raíz del repositorio, en `axiom3/codex`:

```sh
git fetch origin && git merge --no-edit origin/axiom3/integracion
node scripts/axiom3/validar.mjs

# 1. Entorno de la receta de A0 (carpeta ignorada por git)
python3 -m venv fabrica/entrenamiento/local/venv-a0
fabrica/entrenamiento/local/venv-a0/bin/pip install -r fabrica/datos/core50/requirements.txt

# 2. Regenera el paquete: lee ~15 MB por rangos HTTP de bias.csr.unibo.it y verifica cada SHA-256
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONHASHSEED=0 \
  fabrica/entrenamiento/local/venv-a0/bin/python fabrica/datos/core50/preparar.py \
    --salida fabrica/entrenamiento/local/core50-f0 \
    --imagenes fabrica/entrenamiento/local/core50-imagenes
```

El paso 2 tiene dos resultados válidos:

- **Código 0.** Tu CPU reproduce la referencia.
- **Código 1 con el mensaje exacto `Desviación de vectores sobre la referencia (...)`.** Es el caso esperado.
  Esa comprobación es la última. Antes de llegar a ella, la receta ya ha completado todo lo demás:
  - verificar los 400 SHA-256 de imagen, el SHA-256 del extractor y el esquema de vectores;
  - comprobar fugas hacia sellados;
  - escribir el paquete.

**Cualquier otro error** (SHA-256 de imagen, CRC, fuga, HTTP, esquema) detiene C3: no sigas y abre una
solicitud.

```sh
# 3. Paridad del evaluador: debe devolver "ok": true. Guarda su JSON con tus resultados.
python3 fabrica/evaluacion/paridad_paquete.py fabrica/entrenamiento/local/core50-f0 \
  > fabrica/entrenamiento/local/paridad-core50-f0.json

# 4. Entrenamiento real del prototipo (tu entorno de la plantilla en fabrica/entrenamiento/local/venv)
bash fabrica/entrenamiento/t1/ejecutar-f0.sh --paquete fabrica/entrenamiento/local/core50-f0 \
  fabrica/entrenamiento/salida/t1-core50-f0
```

Si tu entorno no llega a `bias.csr.unibo.it`, no abras otros destinos: avisa en una solicitud. La alternativa es
`--imagenes` con una copia local obtenida con `experiments/core50_fetch.py`, y requiere esa misma red.

## Qué publicar en `axiom3/codex`

En `coordinacion/estado/codex.md`, sección «Listo para integrar»:

1. El JSON de `paridad_paquete.py`, completo.
2. El entorno: modelo de CPU, si tiene `avx512_vnni` o `avx_vnni`, versión de ONNX Runtime y de Python.
3. `entrega.json` del paquete regenerado: SHA-256 del manifiesto y de la cabecera.
4. `resultado.json` de desarrollo (`sellado: false`):
   - las cinco semillas con mínimo, mediana y máximo;
   - para la semilla exportada: umbral, cobertura y precisión en calibración y desarrollo, AUROC, exactitud
     equilibrada, peor clase, ECE top-1 y los tamaños de muestra.
5. El SHA-256 de `cabeza.json`, de `cabeza.onnx` y de `politica.json`, y `latencia.json`.
6. El tiempo de CPU y la memoria máxima de cada paso, dentro de F0.

No subas a git los `.npy`, las imágenes, los ONNX ni las carpetas `local/` y `salida/`. El transporte del
artefacto entre nubes sigue pendiente de la decisión D1 del propietario. Mientras tanto, el evaluador
reproducirá tu entrenamiento a partir de la receta y comparará el SHA-256 y las métricas.

## Reglas de esta ejecución

- El desarrollo (sesión 9, instancia 5) **solo comprueba**. No ajustes con él umbrales, semillas,
  hiperparámetros ni la selección de clases. Si quieres cambiar algo después de verlo, sube la versión de la
  receta y decláralo.
- No consultes conjuntos sellados. La evaluación sellada (S1 y S2) la hace solo el integrador, con vectores
  que recalcula él mismo: con `vectorizar.py --individual`, una inferencia por vista, como el reconocimiento en
  vivo de la app.
- Ten en cuenta que la cabeza se aplicará a vectores de **otro entorno** (ORT Web WASM en el iPhone). Si
  documentas la robustez a la variación medida arriba, coseno ≈ 0,97–0,99, mejor. No es un requisito de C3.

- Por qué: A0 supera la auditoría de datos, y C3 era lo único que bloqueaba los resultados reales de F0.
- Bloquea:
  - el cierre de F0, que exige resultados reales de desarrollo de C3;
  - la evaluación independiente de T1 por el integrador.
