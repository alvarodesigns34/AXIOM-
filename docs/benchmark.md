# Benchmark de reconocimiento (AXIOM 1.0)

Mide lo que AXIOM promete: reconocer objetos domésticos que el usuario le ha enseñado con pocas vistas,
**en sesiones nuevas** (otro fondo, otra luz, exteriores) y **abstenerse** ante lo que no conoce.
Todo lo que aparece aquí es reproducible con los scripts de `experiments/` y los resultados íntegros están
en `experiments/resultados/`.

## Datos y protocolo

- **CORe50** (Lomonaco y Maltoni, 2017), licencia CC BY 4.0: 50 objetos de 10 categorías grabados en
  11 sesiones con fondos e iluminación distintos. Se usan fotogramas espaciados de cada sesión.
- **Particiones congeladas antes de comparar métodos** (protocolo 1.0, texto íntegro en
  `experiments/core50_eval.py`):
  - enseñanza en las sesiones 1, 2, 4, 5 y 6; evaluación en las sesiones 3, 7 y 10 (las de prueba
    estándar de CORe50, que incluyen exteriores). Al separar por sesión no hay fotogramas casi idénticos
    entre enseñanza y prueba.
  - **categoría**: se enseñan las instancias 1–3 de 7 categorías y se evalúa con la instancia 5, un objeto
    nunca visto; deben rechazarse 2 categorías desconocidas (pelota y rotulador).
  - **instancia**: se enseña la instancia 1 de cada categoría y deben rechazarse las instancias 2,
    objetos de la misma categoría y muy parecidos (el caso difícil).
- El umbral de cada método se fija solo con lo enseñado (validación cruzada dejando fuera una sesión)
  y con un fondo genérico, igual que en la app. Ningún método ve datos de evaluación.
- 5 semillas por configuración; se informa de la media (± desviación típica cuando se indica).

**Métricas.** *Conocidos*: fracción de objetos conocidos reconocidos con el nombre correcto. *Rechazo*:
fracción de desconocidos que el sistema rechaza. *Equilibrada*: media de las dos. *Cerrada*: acierto si
se obligara a elegir entre lo conocido (techo del extractor). *AUROC*: separación entre conocidos y
desconocidos según la puntuación.

### Declaración de cambios de protocolo

- **1.1** (declarado tras ver 1.0, sin cambiar particiones): centrado sobre la media de todo lo enseñado
  más el fondo, y umbrales por cuantil de aceptación de positivos.
- **1.2** (igual): aceptación distinta por tipo de concepto, 70 % para categorías y 50 % para instancias.
- El método final se eligió mirando estos mismos resultados, así que **sus cifras son algo optimistas**.
  La medida que cuenta es la evaluación con los datos del propio usuario que hace la app (Memoria ›
  Evaluar), por validación cruzada sobre sus vistas.

## Resultado principal: DINOv2-S frente a AXIOM 0.3

Extractor DINOv2-S (token CLS, ONNX cuantizado a 8 bits, 24 MB, Apache-2.0) con prototipos, centrado y
umbral por tipo, que es lo que ejecuta la app. Frente al método de AXIOM 0.3 (similitud máxima, umbral
fijo 0,75 y margen 0,05) sobre el **mismo** extractor:

| Tarea | Vistas por concepto | 0.3: conocidos / rechazo | 1.0: conocidos / rechazo | 1.0: equilibrada |
| --- | --- | --- | --- | --- |
| Categoría (objeto nuevo) | 3 | 0,01 / 1,00 | 0,57 / 0,67 | 0,62 |
| Categoría | 5 | 0,01 / 1,00 | 0,58 / 0,94 | 0,76 |
| Categoría | 20 | 0,04 / 1,00 | 0,53 / 0,99 | 0,76 |
| Instancia (rechazar gemelos) | 3 | 0,20 / 0,98 | 0,70 / 0,62 | 0,66 |
| Instancia | 5 | 0,26 / 0,97 | 0,66 / 0,78 | 0,72 |
| Instancia | 20 | 0,42 / 0,93 | 0,66 / 0,84 | 0,75 |

Lectura honesta:

- El método 0.3 casi nunca reconocía en sesiones nuevas: su umbral fijo estaba pensado para la misma
  escena. Rechazaba bien porque apenas aceptaba nada.
- Con 5 vistas, 1.0 reconoce más de la mitad de los objetos nuevos de una categoría y rechaza el 94 % de
  las categorías desconocidas. Con una sola vista el sistema todavía es pobre (equilibrada 0,47 en
  categoría, 0,59 en instancia); por eso la app pide al menos 5 vistas desde ángulos distintos.
- Distinguir **un objeto concreto de su gemelo** sigue siendo difícil: con 20 vistas reconoce el 66 % y
  rechaza el 84 % de los gemelos.
- La mayor parte de la mejora viene del extractor. Un prototipo sin centrado con umbral automático sobre
  DINOv2 (variante `proto-0.3` del script) ya obtiene 0,71 de equilibrada en categoría y en instancia con
  5 vistas; el centrado y el umbral por tipo añaden poco en promedio pero estabilizan el rechazo.
- La desviación de *equilibrada* aparece como 0 en `core50-v1.2.json` por un error ya corregido del
  script; las de conocidos y rechazo sí son correctas en todos los JSON.

## Extractores

Misma tarea y método (protocolo 1.2), 5 vistas por concepto (media de 5 semillas; ± desviación donde se calculó):

| Extractor | Tamaño | Categoría: equilibrada · AUROC | Instancia: equilibrada · AUROC |
| --- | --- | --- | --- |
| **DINOv2-S CLS (en la app)** | 24 MB (q8) | 0,76 · 0,91 | 0,72 · 0,78 |
| DINOv2-S CLS + media de parches | 24 MB (q8) | 0,73 · 0,90 | 0,71 · 0,78 |
| MobileCLIP-S0 (visión, sin cuantizar) | 46 MB (fp32) | **0,80 ± 0,05 · 0,95** | 0,71 ± 0,02 · 0,78 |
| MobileCLIP-S0 (visión, fp16) | 23 MB | **0,80 ± 0,05 · 0,95** | 0,71 ± 0,02 · 0,78 |
| CLIP ViT-B/32 (visión) | 89 MB (q8) | 0,64 · 0,85 | 0,68 · 0,77 |
| MobileNet-V3 Small (extractor de 0.3) | 4 MB | 0,21 ± 0,01 · 0,50 | 0,67 ± 0,03 · 0,80 |
| MobileCLIP-S0 (visión, q8) | 12 MB | 0,08 · 0,41 (roto) | 0,08 · 0,48 (roto) |

- **DINOv2-S** es el más equilibrado entre tamaño y resultado, y es el que se distribuye.
- **MobileCLIP-S0 sin cuantizar** es el mejor en categorías (con 20 vistas: 0,74 de equilibrada pero AUROC
  0,97, y 0,81 de acierto cerrado frente a 0,75 de DINOv2) e igual en instancias. La versión **fp16**
  (23 MB) da los mismos resultados que la fp32 y destaca con pocas vistas: con 1 vista por concepto,
  0,70 de equilibrada en categorías frente a 0,47 de DINOv2. Latencia en Chromium sin GPU, 1 hilo WASM,
  mediana por imagen: DINOv2 q8 257 ms (carga 522 ms), MobileCLIP fp16 233 ms (carga 194 ms), fp32 222 ms.
  **No se distribuye por su licencia**: los pesos de Apple (`apple-amlr`, «Apple Machine Learning Research
  Model License») solo permiten investigación no comercial y excluyen expresamente el desarrollo de
  productos. AXIOM los usa solo en este experimento, sin incluirlos en el repositorio ni en la app. Si el
  propietario quisiera usarlos, tendría que revisar esa licencia por su cuenta; la alternativa es buscar un
  modelo de calidad parecida con licencia abierta.
- La **versión q8 de MobileCLIP-S0** publicada da vectores casi aleatorios: es la cuantización, no el
  modelo (la fp32, con el mismo preprocesado, funciona).
- **MobileNet-V3** (la 0.3): una primera extracción en Python usaba una normalización equivocada y daba
  resultados al azar; corregida y comprobada frente al navegador (coseno 0,98-0,99), distingue instancias
  razonablemente pero no generaliza a objetos nuevos de una categoría. Con el método original de 0.3
  (umbral fijo 0,75) **no reconoce nada** en sesiones nuevas (0 % de conocidos con 5 y 20 vistas).
- Una regresión lineal (`lineal-call-q80`) puntúa parecido o algo mejor en instancia con 20 vistas
  (0,78 con DINOv2), pero en las pruebas con un fondo mezclado su rechazo se degradaba; se prefirió el
  prototipo, más predecible.

## En el navegador

`test/e2e/learning.spec.ts` ejecuta el bucle completo en Chromium con el modelo real (ONNX Runtime Web,
WASM) y fotos de CORe50: enseña una taza con una vista de la sesión 1 y otra de la 2 (cada una con su
espejo), la reconoce en la sesión 3 y rechaza un adaptador y un rotulador. En la sesión 7 (exterior), con
solo dos vistas enseñadas, no la reconoce: coherente con las cifras de arriba. La prueba también comprueba
que la memoria sigue ahí tras recargar.

`test/unit/engine.test.ts` verifica que el motor TypeScript reproduce los umbrales y decisiones del
evaluador de Python sobre vectores reales (paridad numérica).

**Lo que no está medido todavía:** rendimiento y latencia en un iPhone físico, vídeo en directo con
movimiento y desenfoque, y objetos de casa reales del usuario. Los tiempos de Chromium en Linux no
representan un teléfono.

## Reproducir

```sh
python3 -I experiments/core50_fetch.py /datos/core50           # descarga por rangos (CC BY 4.0)
python3 -I experiments/embed.py /datos/core50 /modelos /datos/emb
npm run bench:core50 -- /datos/emb salida.json todos proto-call-q70,proto-call-q50,base-0.3
```

Los argumentos exactos de cada script están en su cabecera. El benchmark de flores de AXIOM 0.3 se
conserva en [benchmark-flores-v03.md](benchmark-flores-v03.md).
