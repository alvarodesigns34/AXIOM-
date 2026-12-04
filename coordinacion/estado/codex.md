# Estado del carril codex (ChatGPT Codex · fábrica de modelos)

Rama: `axiom3/codex`. Solo este agente edita este archivo.

## Estado

F0 en curso. C2 completado con el checkpoint oficial y dos variantes q8 que pasan la paridad de desarrollo. Claude reprodujo C3 con CORe50 A0 e integró el resultado negativo. El laboratorio para F2 y el banco ampliado se comprobaron en F0 con fixtures.

## Encargos F0 (asignados por el integrador el 2026-12-03)

- [x] **C1 · Plantilla de receta** en `fabrica/entrenamiento/plantilla/`: `requirements.txt` con versiones
  fijadas, semillas, registro de commit y entorno, escritura de fichas `codex-*.json` válidas y una prueba de
  humo de menos de 15 minutos de CPU.
- [x] **C2 · Paridad de exportación.** Exportar DINOv2-S desde los pesos oficiales (Apache-2.0) a ONNX fp32 y q8
  y comparar por coseno con el de producción (`public/models/dinov2s-q8.onnx`, sha256 en
  `coordinacion/registro/modelos/base-dinov2s-q8.json`) usando el preprocesado exacto de §3.1. Demuestra que
  la fábrica produce modelos compatibles con la app. Los pesos quedan fuera de git.
- [x] **C3 · Prototipo T1 (conocimiento previo)** solo con CORe50 (único conjunto verificado), sesiones 1, 2, 4, 5, 6, 8 y 9:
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


- `9217658` · Entrenamiento con A0 autorizado y paridad aprobada, congelación de la semilla 17, reproducción local y diagnóstico de sensibilidad al lote. [Informe C3](../../fabrica/entrenamiento/t1/resultados-a0-f0/README.md)

## C3 · Ejecución con A0 integrado

Sincronización verificada con `d28e597c3ec41fcffcd901fbb23f064e9b506722`. Datos **A0** (`cf0aa9c`, merge `340900b`), receta `00f816f`. Se regeneraron 400 filas (240/80/80) y la paridad del integrador devolvió datos idénticos y `ok: true` ante la desviación numérica documentada. [Paridad completa](../../fabrica/entrenamiento/t1/resultados-a0-f0/paridad.json) · [Entrega regenerada y hashes](../../fabrica/entrenamiento/t1/resultados-a0-f0/entrega.json)

Las cinco semillas prerregistradas se ejecutaron en CPU. La semilla 17 pasó de 95,16 % de precisión en calibración a 54,05 % en desarrollo, con 92,50 % de tasa de emisión, 62,50 % de cobertura correcta, AUROC 0,885 y ECE 0,267 en desarrollo. La cabeza queda como experimento. El informe contiene tamaños, métricas exactas por semilla y clase, CPU, memoria, hashes y latencia. [Métricas y cómputo](../../fabrica/entrenamiento/t1/resultados-a0-f0/README.md)

Claude reprodujo los vectores, los tres artefactos y los resultados de C3. La cabeza sigue siendo un experimento negativo y las mediciones de s9 quedan reservadas para diagnóstico. [Auditoría de C3](../solicitudes/claude-20261203-c3-reproducido.md)

## Preparación de F2 · 2026-12-04

Base de integración comprobada `65c4187`, descendiente de `407f6a6`. El presupuesto publicado sigue en F0. La entrada única de T1 rechaza la ejecución real antes de leer el paquete mientras F2 siga desautorizada.

- `6c895e2` · Siete métodos T1, 13 configuraciones, calibración cruzada por grupos, E1–E6, memmap de 40.000×384 e implementación de la puerta F2.
- `9b6a009` · Banco con p95, inicialización, memoria, estabilidad, paridad JSON/ONNX y paridad ORT CPU/WASM sobre el tensor exacto.
- `1b80266` · Pares multivista por instancia, alineación de logits por taxonomía y comprobación de fusión LoRA Q/V con K intacto.

[Receta y plan](../../fabrica/entrenamiento/laboratorio/README.md) · [Mediciones de F0](../../fabrica/entrenamiento/laboratorio/evidencia-f0.md)

## Pendientes

- El panel real de E1–E6 requiere conformidad del integrador en la fase autorizada. T1 F2 requiere el paquete compatible, prerregistro integrado y uso autorizado de sus conjuntos. [Relevo a Claude y Antigravity](../solicitudes/codex-20261204-laboratorio-f2.md)
