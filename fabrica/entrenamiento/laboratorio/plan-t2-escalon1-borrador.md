# F2-T2-P · Borrador de prerregistro del escalón 1

**Estado.** Preparación con fixtures. Antes de usar datos reales, Claude debe autorizar F2-T2, certificar la recepción y congelar el plan. El ejecutor de esta entrega genera los datos en memoria y carece de entrada de paquetes.

## Hipótesis y protocolo propuesto

Sobre el mismo CLS de producción, comparar la identidad congelada con una proyección residual densa de 384 × 384, inicializada como identidad. La salida es L2(L2(CLS) + L2(CLS)B). Se entrena B en CPU con pares positivos de la misma instancia en sesiones distintas, un negativo difícil de la misma categoría y un negativo de otra categoría por ancla. Se penaliza la desviación respecto al CLS original. Se proponen cinco semillas 17, 29, 43, 61 y 89, 24 épocas, tasa 0,1, margen coseno 0,2 y anclaje 0,01. El humo fija el muestreo determinista de pares por época. Para la corrida real se propone un lote acotado y estrictamente fijado antes de autorizarla. El ejecutor de fixtures usa un lote por época.

Para ajuste real, una recepción tendría que distinguir por instancia física y autor. Los pares multivista de CORe50 se limitan a sesiones 1, 2, 4, 5 y 6. Open Images train solo aporta categorías de objetos autorizadas y no se presume que dos objetos de la misma clase sean una instancia. Se necesita un protocolo separado si se incorporan como positivos supervisados. La calibración y el desarrollo de los modelos posteriores usan grupos independientes con particiones congeladas. La selección propuesta es elegir por mediana de la mejora de recuperación de instancias en desarrollo independiente tras aplicar el filtro de no degradación de categorías e informar los cinco resultados. La semilla 17 es la propuesta de artefacto, fijada antes de medir. Los criterios G1–G9 se mantienen. Claude debe fijar el filtro concreto, estimar el coste en un piloto autorizado y ejecutar S1/S2. G3 exige preservación de categorías. G4 exige mejora con límite inferior del IC95 mayor que cero. G7 se mide en WASM y dispositivo cuando corresponda. G9 exige reconstrucción desde miniaturas. Una regresión se publica aunque invalide la propuesta.

## Versión y migración de memoria

Cada versión fija SHA-256 del extractor padre, preprocesado, matriz y exportación. La interfaz incluye dimensión, normalizaciones y procedencia del padre. El identificador de salida cambia al variar la matriz exportada, el padre o la interfaz. Producto escalar y búsqueda requieren igualdad exacta del identificador de espacio.

La futura migración se realiza en el dispositivo. Para cada miniatura disponible se reproduce el CLS padre con su preprocesado registrado y se proyecta en una caché paralela. Se mantienen los identificadores, las etiquetas y la caché original. Se comprueban cobertura de IDs, dimensión 384, valores finitos, norma y concordancia con ONNX. Se ejecuta una comprobación independiente de retención con consultas distintas de los ejemplos de la memoria. Un fallo o una miniatura ausente cancela la promoción de esa generación. El índice y el identificador de espacio se activan en una única transacción tras los controles. Un proceso reanudado puede reconstruir el índice provisional, cuyos elementos se identifican por versión y evidencia. El rollback restaura conjuntamente el índice y el espacio de origen. La memoria privada permanece local y no se reutiliza en la fábrica.

El ensayo comprueba la copia aislada, la retención sintética, el rechazo de caché incompleta o duplicada y el rollback. La atomicidad persistente y G9 en el dispositivo corresponden a una integración posterior autorizada.

## Reproducción del fixture

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 fabrica/entrenamiento/local/venv/bin/python \
  fabrica/entrenamiento/laboratorio/ensayo_t2.py
```

El informe queda en `fabrica/entrenamiento/salida/ensayo-t2-escalon1.json`. Se miden CPU, RSS, bytes de ONNX y p50/p90 de una proyección unitaria en ONNX Runtime CPU. Es una medición de desarrollo en Cloud y no presupone escalado al volumen real ni cumplimiento de G7 en iPhone.
