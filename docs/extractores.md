# Extractores candidatos para AXIOM 2.0

AXIOM reconoce comparando vectores de un extractor congelado. Hoy usa DINOv2-S (q8, 24 MB, Apache-2.0).
Este documento mide alternativas con el mismo protocolo CORe50 que [benchmark.md](benchmark.md):

- 5 semillas;
- calibración por sesiones;
- prueba en sesiones nuevas;
- objetos desconocidos que deben rechazarse.

También comprueba la licencia de cada candidato antes de considerarlo.

## Licencias revisadas

| Modelo | Licencia de los pesos | ¿Se puede publicar con la app? |
| --- | --- | --- |
| DINOv2-S / DINOv2-S con registros | Apache-2.0 | Sí. |
| SigLIP2-B, nomic-embed-vision v1.5 | Apache-2.0 | Sí, pero son modelos «base» (unos 90 M de parámetros): 95 MB en int8, demasiado para el uso en vivo en un iPhone 13. No se han medido todavía. |
| TinyCLIP | MIT | Sí. Sin medir. |
| MobileCLIP / MobileCLIP2 | apple-amlr: solo investigación | **No.** Medido y descartado (ver benchmark.md). |
| **DINOv3** | **DINOv3 License (Meta), propia** | **Solo si el propietario la acepta.** Detalles abajo. |

La licencia DINOv3 se leyó completa (versión del 19-08-2025). Concede uso, copia, distribución y
modificación, incluido el uso comercial y sin coste. **No es una licencia abierta estándar.** Al usarla o
distribuirla:

- hay que incluir una copia del acuerdo;
- se aceptan restricciones de control de exportaciones (ITAR, usos militares, armas…) y la prohibición de
  ingeniería inversa;
- el licenciatario indemniza a Meta frente a reclamaciones de terceros;
- Meta puede modificar el acuerdo unilateralmente, y seguir usándolo implica aceptar los cambios;
- se rige por la ley de California.

AXIOM cumple sus restricciones de uso, porque no tiene usos militares, de vigilancia ni de armas. Aun así,
publicarlo en GitHub Pages es «distribuir», y aceptar esos términos es una decisión del propietario, no
técnica. **No se ha integrado en la app.**

## Resultados (CORe50, 5 vistas por concepto, umbral q70 en las dos tareas)

> **Corrección (2026-12-03, evaluador independiente de AXIOM 3.0).** Esta tabla usa el umbral de categorías
> (`proto-call-q70`) también para los objetos concretos. **La app usa q50 para objetos**: con su método real,
> DINOv2-S obtiene **0,72** en objeto concreto (no 0,68) y DINOv3-S q4 obtiene **0,80** (no 0,82). La ventaja de
> DINOv3 en objetos es **+0,082, con IC 95 % [+0,026, +0,143]**, no +0,14. Sigue siendo una mejora clara, pero
> es más pequeña. En categorías empeora el rechazo de lo desconocido: −0,057, IC 95 % [−0,096, −0,023].
> Cifras reproducibles con `fabrica/evaluacion/evaluar.py`; resultados en
> `coordinacion/registro/resultados/base-*-s1-core50-*.json`.

Exactitud equilibrada (± desviación entre semillas) y AUROC:

| Extractor | Tamaño | Categoría | Objeto concreto |
| --- | --- | --- | --- |
| **DINOv2-S q8 (en la app)** | 24 MB | **0,76 · 0,91** | 0,68 · 0,78 |
| DINOv2-S con registros, fp32 | 88 MB | 0,74 ± 0,03 · 0,89 | 0,66 ± 0,03 · 0,79 |
| DINOv2-S con registros, int8 o uint8 (publicados) | 24 MB | 0,32–0,33 · 0,70 (**roto**) | 0,46–0,47 · 0,70–0,71 |
| DINOv3-S q8 (publicado) | 22 MB | 0,47 ± 0,04 · 0,77 (degradado) | 0,68 ± 0,02 · 0,85 |
| DINOv3-S fp32 | 86 MB | 0,77 ± 0,02 · 0,88 | **0,80 ± 0,03 · 0,88** |
| DINOv3-S, pesos fp16 (`experiments/weights16.py`) | 43 MB | igual que fp32 (coseno 1,000000) | igual que fp32 |
| **DINOv3-S q4 (publicado)** | **15 MB** | 0,75 ± 0,02 · 0,87 | **0,82 ± 0,02 · 0,88** |

Lecciones:

- **La cuantización por defecto puede romper un extractor.** Las versiones int8 y uint8 publicadas de
  DINOv2 con registros y la q8 de DINOv3 rinden mucho peor que sin cuantizar. Antes se vio lo mismo con
  MobileCLIP q8.
- Ningún extractor se adopta sin medir su versión cuantizada exacta.
- La q4 de DINOv3 (MatMulNBits) sí conserva la calidad.

### Con el uso (protocolo 2.0, conjunto final, 5 semillas, estrategia «informativo»)

| Tarea | DINOv2-S: día 0 → día 6 | DINOv3-S fp32: día 0 → día 6 | Diferencia final por semilla |
| --- | --- | --- | --- |
| Objeto concreto | 0,597 → 0,733 | 0,640 → **0,795** | +0,047 a +0,085 (5 de 5) |
| Categoría | 0,701 → **0,822** | 0,644 → 0,781 | −0,033 a −0,049 (5 de 5) |

El resultado tiene dos caras:

- **DINOv3 distingue mejor *tu* objeto de sus gemelos** y rechaza mejor los parecidos: 0,95 de rechazo
  final en objeto, frente a 0,87.
- **DINOv2 generaliza mejor a objetos nuevos de una categoría.**

### En el navegador (ONNX Runtime Web 1.31, WASM, un hilo, Chromium en Linux)

| Modelo | Carga | Inferencia (p50 / p90, 1 imagen 224 px) |
| --- | --- | --- |
| DINOv2-S q8 | 0,3–1,3 s | 361–387 / 488–512 ms |
| DINOv3-S pesos fp16 | 0,9 s | 492 / 686 ms |
| DINOv3-S q4 | 0,3 s | 446 / 550 ms |

Medido con la CPU compartida con otros trabajos: sirve como comparación relativa, **no** como cifra de
iPhone. Los tres modelos funcionan en ORT Web WASM, incluido el operador MatMulNBits de la q4. En Safari de
iOS no se ha probado.

## Recomendación

La propuesta es un **nivel híbrido**, que requiere aceptar la licencia DINOv3:

- DINOv2-S para categorías, como ahora;
- DINOv3-S q4 (15 MB) para los objetos concretos.

Cada concepto usa el espacio vectorial de su tipo. Los espacios nunca se mezclan: cada vista guarda vectores
por extractor (`Example.vectors[extractor]`). Las vistas existentes se pueden recalcular desde sus
miniaturas.

Coste: dos extracciones por recorte cuando hay ambos tipos de concepto, unas 2,2 veces la latencia en
Chromium. Antes de adoptarlo:

1. el propietario acepta la licencia DINOv3;
2. se mide en el iPhone 13 (prueba 20 de [validacion.md](validacion.md)) que el tiempo por reconocimiento
   sigue siendo aceptable;
3. se repite el protocolo 2.0 con el sistema híbrido en un conjunto final nuevo.

Si la licencia no se acepta, se mantiene DINOv2-S: ninguna alternativa Apache-2.0 medida lo supera.

## Reproducir

```sh
python3 -I experiments/embed.py <core50> <modelos> <salida> dinov3_s_fp32,dinov3_s_q4
python3 -I experiments/core50_eval.py <salida> resultados.json dinov3_s_q4
python3 -I experiments/weights16.py modelo.onnx modelo-pesos-fp16.onnx
```

Resultados en `experiments/resultados/core50-v2.0-*.json`.

---

## Actualización AXIOM 3.0 (2026-12-08 · Etapas 14–15 en producción)

En Fase 2 se evaluaron y desplegaron en `main` los dos extractores principales Apache-2.0 del modo de conocimiento previo (con la memoria personal de 2.0 intacta en `dinov2s-q8-cls-v1`):

| Motor en la app | Extractor y cabeza | Tamaño | Precisión fuerte (`reservado` / `dev`) | Cobertura fuerte (`reservado` / `dev`) | Estado |
| --- | --- | --- | --- | --- | --- |
| **Rápido (por defecto)** | `dinov2s-t3-q8.onnx` + `t4-cabeza-v3@3.0.0` (90 clases, 384D) | 23,1 MB + 186 KB | **80,0 %** / 88,9 % | 28,0 % / **70,9 %** | En `public/models/` y activo al inicio |
| **Alta precisión** | **`SigLIP 2 ViT-B/16 Q4`** + `t5-siglip2-cabeza@1.0.0` (90 clases, 768D) | 63,21 MB + 371 KB | **93,6 %** | **79,3 %** (3× `T4 v2` en escenas reales, top-1 **88,3 %**) | Alojado en Cloudflare Edge / Supabase Storage (**0 bytes en git**, SHA-256 verificado); `2,48–2,72 s` p50 en Chromium |

> Las mediciones físicas de latencia y memoria de `T4 v3` y `SigLIP 2 ViT-B/16 Q4` en Safari iOS (iPhone 13 e iPad A16 11") siguen pendientes de validación física en dispositivo (`docs/validacion.md`).

