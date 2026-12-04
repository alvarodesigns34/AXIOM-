# B2 + B3 + F1-D2 · Pipeline modular, incremental y reanudable

Motor de procesamiento de imágenes del carril `antigravity` preparado para operar a escala en F1 y validado en F0
mediante pruebas industriales sin red externa.

## Etapas independientes y reanudables (`motor.py`)

```
metadatos → licencias → seleccion → descarga → verificacion → privacidad → recorte → deduplicacion → normalizacion → manifiesto → vectorizacion
```

Cada etapa:
- persiste su artefacto mediante escritura atómica (`.part` + `os.replace`) y guarda su SHA-256 en `estado_pipeline.json`;
- al reanudar tras una interrupción, omite automáticamente toda etapa cuyo artefacto conserve su SHA-256;
- verifica la caché por SHA-256 (si un archivo en `cache/` se corrompe, se elimina, registra y vuelve a descargar);
- controla el presupuesto acumulado de bytes y CPU contra `coordinacion/presupuesto.json` (`ControladorPresupuesto`),
  bloqueando fases no autorizadas y hosts fuera de la lista permitida;
- integra privacidad endurecida A5 + interfaz no biométrica de segunda opinión OWLv2 (**B3**) y las 3 capas
  separadas de deduplicación A6 (exacta, dHash64 perceptual y vectorial en mismo espacio);
- valida los artefactos producidos contra `etiqueta.schema.json`, `vectores.schema.json` y `conjuntos.verificar_ausencia_solapes`.

## F1-D2 · CORe50 ampliado (`core50_f1.py`)

Planifica de forma determinista sobre `fabrica/comun/core50/fotogramas.jsonl`:
- `calibracion`: 8 fotogramas × instancias 1–4 × 10 clases en sesión 8 (320 fotogramas);
- `desarrollo`: 8 fotogramas × instancias 1–4 × 10 clases en sesión 9 (320 fotogramas);
- `entrenamiento`: hasta 30 fotogramas/objeto en sesiones 1, 2, 4, 5 y 6 (solo 8 clases conocidas; excluye `pelota` y `rotulador`).
- Sesiones selladas `3, 7, 10, 11` estrictamente excluidas. La ejecución real queda bloqueada hasta autorización de F1 en `coordinacion/presupuesto.json`.

## Prueba de humo (sin red)

```sh
python3 fabrica/datos/pipeline/humo.py fabrica/datos/salida/receta-pipeline-humo
```
