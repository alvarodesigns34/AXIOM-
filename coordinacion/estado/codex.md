# Estado del carril codex (ChatGPT Codex · fábrica de modelos)

Rama: `axiom3/codex`. Solo este agente edita este archivo.

## Estado

Sin empezar. Fase autorizada: **F0** (preparación; nada de entrenamientos largos ni GPU).

## Encargos F0 (asignados por el integrador el 2026-12-03)

- [ ] **C1 · Plantilla de receta** en `fabrica/entrenamiento/plantilla/`: `requirements.txt` con versiones
  fijadas, semillas, registro de commit y entorno, escritura de fichas `codex-*.json` válidas y una prueba de
  humo de menos de 15 minutos de CPU.
- [ ] **C2 · Paridad de exportación.** Exportar DINOv2-S desde los pesos oficiales (Apache-2.0) a ONNX fp32 y q8
  y comparar por coseno con el de producción (`public/models/dinov2s-q8.onnx`, sha256 en
  `coordinacion/registro/modelos/base-dinov2s-q8.json`) usando el preprocesado exacto de §3.1. Demuestra que
  la fábrica produce modelos compatibles con la app. Los pesos quedan fuera de git.
- [ ] **C3 · Prototipo T1 (conocimiento previo)** solo con CORe50 (único conjunto verificado), sesiones 1–9:
  cabeza de categorías sobre el espacio `dinov2s-q8-cls-v1` con abstención. Resultados de desarrollo
  (`sellado: false`) en la carpeta del experimento. **No usar las sesiones 10–11.**
- [ ] **C4 · Banco de latencia** reproducible con onnxruntime-web 1.31.1 en WASM con un hilo, que mida p50/p90
  de la referencia y del candidato en la misma sesión.
- [ ] **C5 · Estudio de arquitecturas para T2 y T3**: candidatas con licencia permisiva leída en la fuente
  primaria, tamaño, opset, operadores soportados por ORT Web y coste estimado de entrenamiento. Solo
  documento; sin entrenar.

## Listo para integrar

(Commit y descripción de cada entrega.)

## Bloqueos y preguntas

(Abiertos; las peticiones formales van en `coordinacion/solicitudes/codex-AAAAMMDD-<tema>.md`.)
