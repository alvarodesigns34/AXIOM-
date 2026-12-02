# Arquitectura de AXIOM 1.0

## Bucle de inteligencia

```
cámara ─► detector (EfficientDet-Lite0, worker) ─► seguimiento IoU ─► foco (objeto tocado, el del visor o el visor)
                                                                         │
                                       recorte cuadrado ─► DINOv2-S CLS (ONNX Runtime Web, worker)
                                                                         │
                         memoria local (IndexedDB) ─► motor de prototipos ─► reconoce │ se abstiene
                                                                         │
                         ¿no lo sabe? ─► vista previa exacta ─► Mistral (servidor, con presupuesto) ─► hipótesis
                                                                         │
                         el usuario confirma / corrige / descarta ─► aprende la vista (y hechos como hipótesis)
                                                                         │
                         cola local ─► sincronización con la cuenta privada ─► otros dispositivos
```

Reconocer nunca necesita red. Mistral solo interviene a petición del usuario y su respuesta nunca entra
sola en la memoria.

## Percepción (`src/perception/`)

- **Detector y segmentación**: MediaPipe Tasks en un worker clásico (`public/workers/vision-worker.js`).
  Las personas se descartan antes de llegar al seguimiento.
- **Extractor**: DINOv2-S cuantizado (24 MB) en un worker de módulo con ONNX Runtime Web (WASM). Se
  descarga la primera vez que se enseña o reconoce, se verifica con SHA-256 y se guarda en una caché propia
  (`axiom-models-v1`) que no se borra al actualizar la app. Cada vista enseñada se codifica también en
  espejo, el aumento con el que se midió el método.
- **Planificador adaptativo** (`live.ts`): el intervalo entre análisis se ajusta a la latencia medida del
  detector, se duplica cuando la escena lleva 3 s quieta, se multiplica en modo ahorro y se acelera durante
  una medición. El reconocimiento del foco tiene su propio ritmo (≥ 450 ms o 2,2× la latencia del
  extractor) y no se ejecuta si no hay nada aprendido. La cámara se cierra al ocultar la app.
- **Escena**: profundidad relativa con Depth Anything V2 Small (worker propio, bajo demanda) y lectura de
  texto con Tesseract. Las frases espaciales solo se afirman con diferencias claras.

## Aprendizaje (`src/learning/engine.ts`, `src/memory/knowledge.ts`)

- **Representación**: vectores CLS normalizados, centrados en la media de lo enseñado más 150 vectores de
  fondo de CORe50 distribuidos con la app (solo para centrar, nunca como clases).
- **Decisión**: prototipo por concepto; umbral por concepto = cuantil de las puntuaciones de sus vistas
  cuando se deja fuera cada grupo de captura (validación cruzada), con aceptación objetivo del 70 % para
  tipos y del 50 % para objetos concretos, más estricta porque los gemelos se parecen mucho. Los ejemplos
  «no es» rechazan cuando están más cerca que el prototipo. Sin suficientes grupos, umbral prudente 0,3.
- **Guía**: vistas redundantes (coseno > 0,93) no se añaden; cobertura y consejos por concepto; aviso de
  confusiones con otros conceptos; evaluación con los datos del usuario.
- **Hechos**: relaciones con procedencia (usuario o asistente) y estado (hipótesis o confirmado).
- **Versiones**: instantánea automática cada 5 cambios (se conservan 20) y restauración.
- **Migración**: la memoria de 0.3 se importa; sus vistas, con el extractor antiguo, se reprocesan a partir
  de las miniaturas guardadas (Memoria › Actualizar), sin volver a enseñar.
- El motor TypeScript reproduce numéricamente al evaluador de Python (`test/unit/engine.test.ts`).

## Datos y sincronización (`src/memory/db.ts`, `src/cloud/client.ts`)

IndexedDB con una cola de salida. Cada cambio se replica al volver la conexión (o a mano); el servidor
aplica compare-and-swap por registro bajo un bloqueo por cuenta e ignora operaciones ya aplicadas. En un
conflicto gana la edición más reciente y la otra se conserva en un registro exportable. Las versiones
grandes se quedan solo en local.

## Servidor (`supabase/`)

Una Edge Function (`axiom`) y PostgreSQL con RLS. Detalles de seguridad y presupuesto en [nube.md](nube.md).

## Interfaz (`src/ui/`)

Preact con señales. Cámara a pantalla completa; una retícula con esquinas que se fija en ámbar y nombra lo
que reconoce; hojas inferiores (laterales en pantallas anchas) para enseñar, preguntar, memoria, escena,
medida y ajustes. Paleta casi negra cálida, un único acento ámbar, tipografía del sistema. Las hojas
gestionan el foco y se cierran con Escape; axe (WCAG 2.2 AA) pasa sin infracciones.

## Laboratorio (`src/lab/`)

Homografía con las 4 esquinas de un rectángulo conocido y una marca central de control (su error se
muestra). Se sigue el punto de apoyo del objeto, se suaviza con Kalman + RTS por eje y la velocidad media se
estima por mínimos cuadrados con una incertidumbre que suma la dispersión y el error de calibración. Se
abstiene con pocas muestras, huecos, demasiados atípicos, incertidumbre alta o si la cámara o el
rectángulo se mueven (comparación de parches de las esquinas). En simulación, el intervalo ±2σ contiene el
valor real entre el 90 % y el 99,5 % de las veces (`test/unit/motion.test.ts`). **No está validado con una
referencia física real.**

## Service worker

Generado en el build (`scripts/finalize-build.mjs`): precarga la interfaz (≈0,6 MB), guarda bajo demanda
los motores (MediaPipe, WASM, OCR) y deja los modelos ONNX a su gestor con verificación. Navegación con
red primero y copia local sin conexión (probado en e2e).
