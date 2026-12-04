# Evaluación independiente — carril claude

Quien entrena no evalúa y quien produce los datos no elige el conjunto final. Este carril:

- define los protocolos (§7 de la especificación) y los conjuntos sellados **antes** de que se entrene nada;
- guarda en `sellado/` solo **identificadores, prefijos y hashes**, nunca imágenes;
- ejecuta las evaluaciones y publica los resultados en `coordinacion/registro/resultados/`;
- decide la promoción con los criterios G1–G10 en `coordinacion/registro/decisiones/`.

## Piezas

| Archivo | Qué hace |
| --- | --- |
| `protocolos.json` | Protocolos versionados. Un protocolo usado no cambia: se crea otra versión. |
| `criterios.json` | Umbrales numéricos de G3–G7 (los de §7.5 de la especificación). |
| `vectorizar.py` | Comprueba el SHA-256 del artefacto contra su ficha, aplica el `preprocesado` declarado en la `interfaz` y escribe paquetes de vectores (`original` y `espejo`) con el contrato `vectores.schema.json`. |
| `s1.py` | Protocolo S1 de CORe50: K=5 v1.2 (reutiliza `experiments/core50_eval.py`) y bucle de uso 2.0 (ejecuta `experiments/core50_loop.ts` con el código de producción). |
| `estadistica.py` | Exactitud equilibrada, bootstrap emparejado por conglomerados objeto×sesión, Wilson, ECE y AUROC. |
| `evaluar.py` | Orquesta una evaluación y publica un resultado (`resultado.schema.json`) con commit y entorno. Raciona los protocolos sellados y anota cada consulta en `consultas.jsonl`. |
| `t1.py` | Métricas y criterios prerregistrados de T1 (cobertura correcta, precisión con Wilson y bootstrap por grupos, AUROC, ECE). `evaluar.py --cabeza` los aplica en `s2-final` y en `t1-core50-a0-desarrollo` (no sellado, IC por instancia física). |
| `red_segura.py` | Transporte de F1 del evaluador: solo HTTPS a los hosts de D2, sin redirecciones, con topes por respuesta y total (nunca por encima de la fase) y rangos verificados. Sin la fase autorizada no abre conexiones. |
| `s2_preparar.py` | F1-K1: imágenes de S2 solo en el evaluador. Comprueba la licencia, registra `OriginalMD5`, la rotación y EXIF, recorta sin conservar el original y guarda las huellas privadas. Se puede reanudar y no deja recortes huérfanos. |
| `huellas.py` | F1-K2 y K5: dHash de 64 bits, casi duplicados por tres capas y respuesta publicable con **solo** los ids del carril a excluir. Las huellas de lo sellado no salen de `local/`; se publica su compromiso SHA-256. |
| `huellas_k5.py` | F1-K5: huellas privadas de S1 (por rangos exactos del ZIP de CORe50, separando sellado y permitido), S2 y S3, y servicio `excluir --manifiesto`, que solo excluye frente a lo **sellado**. |
| `compromisos-huellas.json` | Compromisos SHA-256 publicados de las huellas privadas y la comprobación de que los fotogramas permitidos de CORe50 no se excluyen. |
| `auditar_f1.py` | F1-K3: auditoría de manifiestos de F1 (contrato `fila-f1/1`, particiones v2.0 recalculadas, autores de S2, xclick en evaluación, topes, solapes entre roles, volumen A-F1-4 y Wilson del piloto con umbral congelado). Código 1 si falla. |
| `reproducir_f1.py` | F1-K3: reproducción independiente de entregas de F1 (exactitud de datos frente al manifiesto, extractor en lote 1 y 8, estabilidad funcional) y auditoría de las cajas oficiales de Open Images (privacidad A5, xclick, grupo o dibujo). Acepta el formato histórico y `fila-f1/1`. Los vectores solo se guardan en `local/`. |
| `disponibilidad_v2.py` | Disponibilidad exacta por clase con las particiones v2 sobre los CSV oficiales completos (solo metadatos). Resultado agregado: `disponibilidad-v2.json` (A-F1-4: 36/50, idéntico al recuento de antigravity). |
| `e1e5_f1.py` | F1-E1/E5 en el entorno del evaluador: `medir_panel` de codex sobre vectores regenerados de CORe50 F1-D2, con la cabeza C3 y el manifiesto A0 verificados por SHA. Informe: `e1e5-f1.json`. |
| `objectnet_rangos.py` | F1-K4: S3 por rangos HTTP sobre el zip ZipCrypto de 184 GB. Lista las clases, selecciona por estratos de forma reproducible con una correspondencia congelada y extrae a `local/`. |
| `t1_diagnostico.py` | Diagnóstico de una cabeza T1 que **no** cambia decisiones. Calcula: confusiones; riesgo-cobertura (AURC); abstención por clase; estratos por dominio, instancia, sesión y escala, con su estabilidad; clases pequeñas; fiabilidad; representación (1-NN fuera del grupo); y coste. Emite alertas sobre defectos concretos. Con `evaluar.py --diagnostico` se escribe en la caché local; en un protocolo sellado lleva `publicable: false` y no sale de ella. |
| `paridad_paquete.py` | Paridad de un paquete regenerado: datos exactos y envolvente de vectores frente a la referencia en git; con `--vectores-referencia`, coseno fila a fila y, con `--cabeza`, estabilidad de decisiones. |
| `decidir.py` | Aplica G1–G10 a un candidato frente a la referencia y escribe la decisión. Un criterio sin evidencia queda «sin evaluar» y la decisión es `pedir_evidencia`. |
| `s2_openimages.py` | Selección reproducible de S2 sobre Open Images V7 test: metadatos oficiales fijados por SHA-256, privacidad, licencia por imagen y semilla publicada. `--comprobar` verifica la selección publicada. |
| `sellado.py` | Sella una selección con semilla publicada y detecta fugas (por id, prefijo o sha256) y casi duplicados (coseno ≥ 0,97) en un manifiesto de entrenamiento. |

## Uso

```sh
# Vectores en caché local (fabrica/evaluacion/local/, ignorada por git)
python fabrica/evaluacion/evaluar.py --modelo base-dinov2s-q8@1.0.0 --protocolo s1-core50-k5 \
  --imagenes <core50> --artefacto public/models/dinov2s-q8.onnx --publicar base-dinov2s-q8-s1-core50-k5
# Candidato con paquete de vectores entregado y comparación emparejada con producción
python fabrica/evaluacion/evaluar.py --modelo codex-<id>@<v> --protocolo s1-core50-k5 \
  --imagenes <core50> --vectores <paquete> --referencia base-dinov2s-q8@1.0.0 --publicar claude-<id>-s1-k5
python fabrica/evaluacion/decidir.py claude-<id>-s1-k5 base-dinov2s-q8-s1-core50-k5 --publicar
python fabrica/evaluacion/sellado.py fugas <manifiesto.jsonl>
# Cabeza T1 registrada (SHA-256 contra su ficha), congelada, sobre un paquete de vectores
python fabrica/evaluacion/evaluar.py --protocolo t1-core50-a0-desarrollo --cabeza <cabeza.json> --vectores <paquete A0>
python fabrica/evaluacion/decidir.py t1-<id>@<v> dinov2s-q8@1.0.0 --tarea t1
```

Coste medido en este contenedor (CPU, sin GPU):

- vectorizar las 4400 imágenes de CORe50 con DINOv2-S q8: 7 min de reloj y ≈ 27 min de CPU (supera el límite F0
  de 0,25 h por trabajo; ver `coordinacion/estado/claude.md`). Por eso los vectores se guardan en caché y un
  candidato puede entregar su paquete de vectores (`origen_vectores: paquete`);
- S1-K5 sobre vectores en caché: segundos; S1-bucle: ≈ 3 min de CPU.

## Diagnóstico de C3 en el desarrollo CORe50 (2026-12-04, no sellado)

`evaluar.py --protocolo t1-core50-a0-desarrollo --cabeza … --vectores … --diagnostico`. Es la misma consulta
del desarrollo ya observado, y solo sirve para diagnosticar.

- **Precisión por clase sugerida.** Las de «bombilla» y «mando» bajan a 0,33: aparecen 15 y 12 veces, respectivamente.
- **Desconocidos.** 7 de los 16 se nombran «bombilla» y 4, «mando». Es el principal origen del rechazo de 4/16.
- **Instancias.** La cobertura va de 0,25 (móvil) a 1,0 (adaptador). Con una instancia por clase, ninguna clase es
  evaluable por separado (8 fotogramas en 1 grupo).
- **Fiabilidad.** Con confianza de 0,66, el acierto es 0,07 (n = 15). La sobreconfianza se concentra en la franja
  media: de ahí el ECE de 0,267.
- **Representación.** No es medible aquí: cada clase tiene una sola instancia. E1 la medirá con F1-D2.
- **Coste.** Cabeza de 17 KB (JSON) y 12,6 KB (ONNX); 7 µs por aplicación en la CPU del evaluador.

## Resultados de referencia (S1, reproducidos el 2026-12-03)

| Modelo | K=5 categoría | K=5 objeto concreto | Bucle objeto | Bucle categoría |
| --- | --- | --- | --- | --- |
| `base-dinov2s-q8` (producción) | 0,758 (AUROC 0,914) | 0,718 (AUROC 0,782) | 0,733 | 0,822 |
| `base-dinov3-s-q4` (investigación) | −0,012 [−0,042; +0,018] | +0,082 [+0,026; +0,143] | +0,081 | −0,025 |

La decisión `claude-dinov3-s-q4-0.1.0` es **rechazar**: falla G1 (licencia), G2 (artefacto sin origen ni sha256
registrados), G3 (rechazo de desconocidos en categoría −0,057), G5 (peor clase −0,167) y G6.
