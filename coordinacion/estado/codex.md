# Estado del carril codex (ChatGPT Codex · fábrica de modelos)

Rama: `axiom3/codex`. Solo este agente edita este archivo.

## Estado

F0 en curso. C2 completado con el checkpoint oficial y dos variantes q8 que pasan la paridad de desarrollo. C3 tiene un flujo reproducible validado con vectores sintéticos y espera el paquete autorizado de CORe50.

## Encargos F0 (asignados por el integrador el 2026-12-03)

- [x] **C1 · Plantilla de receta** en `fabrica/entrenamiento/plantilla/`: `requirements.txt` con versiones
  fijadas, semillas, registro de commit y entorno, escritura de fichas `codex-*.json` válidas y una prueba de
  humo de menos de 15 minutos de CPU.
- [x] **C2 · Paridad de exportación.** Exportar DINOv2-S desde los pesos oficiales (Apache-2.0) a ONNX fp32 y q8
  y comparar por coseno con el de producción (`public/models/dinov2s-q8.onnx`, sha256 en
  `coordinacion/registro/modelos/base-dinov2s-q8.json`) usando el preprocesado exacto de §3.1. Demuestra que
  la fábrica produce modelos compatibles con la app. Los pesos quedan fuera de git.
- [ ] **C3 · Prototipo T1 (conocimiento previo)** solo con CORe50 (único conjunto verificado), sesiones 1, 2, 4, 5, 6, 8 y 9:
  cabeza de categorías sobre el espacio `dinov2s-q8-cls-v1` con abstención. Resultados de desarrollo
  (`sellado: false`) en la carpeta del experimento. **Excluir las sesiones selladas 3, 7, 10 y 11.**
- [x] **C4 · Banco de latencia** reproducible con onnxruntime-web 1.31.1 en WASM con un hilo, que mida p50/p90
  de la referencia y del candidato en la misma sesión.
- [x] **C5 · Estudio de arquitecturas para T2 y T3**: candidatas con licencia permisiva leída en la fuente
  primaria, tamaño, opset, operadores soportados por ORT Web y coste estimado de entrenamiento. Solo
  documento; sin entrenar.

## Listo para integrar

- `207f774` · Plantilla reproducible de recetas con fichas, entorno y prueba de humo.
- `2b75cad` · Exportación DINOv2, cabeza T1 y banco de latencia. Verificados en CPU y Chromium con pesos inicializados o vectores artificiales.
- `7128435` · Estudio de adaptación, detección móvil y coste de cómputo para T2/T3.

- `245015a` · Automatización T1, calibración sobre el ONNX exportado y pruebas numéricas.
- `c6dba1a` y `1c110b5` · Checkpoint oficial fijado, variantes q8 y diagnóstico de paridad por comparación.

- `6fe53ec` · Particiones actualizadas tras la auditoría, cabeza para la app y cuatro recetas validadas en entornos virtuales limpios.

[Resultados de paridad oficial y preparación de T1](../../fabrica/entrenamiento/paridad/resultados-f0-oficial.md).

## Bloqueos y preguntas

- **C3** · Falta el paquete autorizado de CLS CORe50 de las sesiones permitidas, con revisión de privacidad y deduplicación del carril de datos. [Solicitud sobre CORe50](../solicitudes/codex-20261203-core50-f0.md)
