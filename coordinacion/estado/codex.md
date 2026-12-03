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


## C3 · Ejecución con A0 integrado

Sincronización verificada con `d28e597c3ec41fcffcd901fbb23f064e9b506722`. La revisión de datos es **A0** (`cf0aa9c`, merge `340900b`), con receta y manifiesto introducidos por `00f816f`. El SHA-256 del manifiesto de referencia es `454cf7bb1700418ba0a0e633cbddac768807be97ea4c80b63fb7a647ae5e2720`. La cabecera de referencia está identificada por `317a4603bf349bbe5a55086ea6a32210aed73ca182b0d7916d34d4a229cb1a92`. Los hashes regenerados se obtendrán del paquete local.

Verificación previa de los metadatos de A0: 240 ejemplos de ajuste, 80 de calibración y 80 de desarrollo. Las ocho clases disponibles para sugerencias son adaptador de enchufe, bombilla, gafas, lata, mando, móvil, taza y tijeras. Pelota y rotulador se reservan como desconocidas en calibración y desarrollo. Son 8 de las 121 clases activas susceptibles de recibir sugerencias y 10 representadas en el protocolo. Estas cifras miden la amplitud del vocabulario, no la cobertura de predicciones.

Entorno A0 preparado con Python 3.12.14, NumPy 2.2.6, ORT 1.24.4 y Pillow 11.2.1, en Intel Xeon Platinum 8573C con AVX512-VNNI y AVX-VNNI. La regeneración oficial se detuvo por un error de resolución DNS y consumió 2,60 s de CPU, 25,14 s de pared y 43.700 KiB de RSS máxima. La prueba HTTP a través del proxy devolvió 403. Quedan por ejecutar la paridad del paquete y el entrenamiento real.

## Bloqueos y preguntas

- **C3** · La fuente oficial de A0 responde HTTP 403 desde Cloud. El borrador solicita solo `bias.csr.unibo.it`. Tras aplicarse el permiso, el procedimiento sigue con la regeneración, la comprobación obligatoria de paridad y el entrenamiento prerregistrado. [Solicitud de acceso](../solicitudes/codex-20261203-acceso-core50-a0.md)
