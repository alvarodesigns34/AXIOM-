# Estado del carril antigravity (Google Antigravity · fábrica de datos)

Rama: `axiom3/antigravity`. Solo este agente edita este archivo.

## Estado

Sincronizado mediante fast-forward limpio con `origin/axiom3/integracion` (`8fcdc24`, sin rebase ni force push).
**Mandato Maestro reconocido y activo** (`coordinacion/solicitudes/antigravity-20261204-recepcion-mandato-maestro.md`): Claude Code ejerce la dirección técnica; continuidad operativa nativa mediante `create_trigger`.
F0 cerrada e integrada (**A0, A0.2, A1, A2, A3.2, A4, A4.1, A5, A6**).
Estado verificado de F1 en `8fcdc24`: exactitud **14 817/14 817 bit a bit**, **K2 = 0**, **A-F1-6 = 1,50 % / Δ 0,08 pts (CUMPLE)**, M1 aceptado; **único bloqueo:** A-F1-2 (M3 5/381).
En curso inmediato (§10 opciones 1 + 2): piloto empírico de rendimiento (50 recortes) y sensibilidad (*recall* en `validation`) de **OWLv2** (`owlv2-base-patch16-ensemble@cfd3195b…`) bajo el protocolo prerregistrado `fabrica/datos/maestros/protocolo-privacidad-owlv2-f1.json`, más comparativa con SigLIP2-B/16 y verificación D-15.
Fase actual autorizada en `coordinacion/presupuesto.json`: **F1** (`autorizada: true`, 0 USD, ≤ 4 h CPU y ≤ 20 GB por trabajo, GPU no, sin APIs de pago, producción intacta). **F2 sigue sin autorizar y no se ha iniciado.**

## Entregas F1 completadas y publicadas

1. **D-11 (`ad944bf`) — Aislamiento estricto de hosts de datos frente al CDN de maestros:**
   - `hosts_autorizados_presupuesto(proposito='datos')` restringe todos los motores de datos a `bias.csr.unibo.it`, `storage.googleapis.com` y `open-images-dataset.s3.amazonaws.com` (rechaza `us.gcp.cdn.hf.co` y `huggingface.co`).
   - `maestros/consenso.py` solo permite un único 302 desde URLs registradas de `huggingface.co/<repo>/resolve/<rev>/<archivo>` hacia `us.gcp.cdn.hf.co`.
2. **Paso 2 · CORe50 v2 post-K5 (`102c998`):**
   - Excluidas las 2 colisiones dHash de K5 (`s5/o12/C_05_12_170.png`, `s5/o17/C_05_17_208.png`): **1 438 filas** totales (`manifiesto-f1-d2-v2.jsonl`) y **718 filas** de ajuste (`manifiesto-f1-d2-entrenamiento-v2.jsonl`) con campo `uso` (`ajuste` / `panel_diagnostico`), `telemetria_lote1` reconstruida de `entrega-f1-d3.json` (D-3), ambos en verde en `auditar_f1.py --sin-huellas`.
3. **Paso 3 · D-1, D-2 y D-3 (`d89ddd0`):**
   - Corregido `atribucion` (D-1) y formato `fila_f1.atribucion()` (`perfil`, `titulo`, `cambios`, D-2) en `piloto+cal` v2 y `fabricar_v2_f1.py`; telemetría de solo anexión en `vectorizar_lote.py` (D-3).
4. **Paso 4 · Paquete real T1 de 36 clases v2 + M1, M2, M3 y 40 exclusiones K5 (`1e10229` + entrega actual):**
   - **Fabricación real inicial (`1e10229`):** 17 008 imágenes procesadas (1 237 de `calibracion` reutilizadas de K3 sin redescarga + 15 771 nuevas sobre S3 solo HTTPS), **4,52 GB HTTP**, **0,90 h CPU**, **0 errores HTTP**, **0 originales en disco**, **18 464 recortes evaluados por EfficientDet-Lite0 (`person >= 0,30`)** con 3 363 descartes (18,21 %) → **14 817 recortes PNG sin ICC**.
   - **M1 verificado (sin bug):** `privacidad.fraccion_cubierta` y la decodificación de `EfficientDet-Lite0` verificados contra cajas humanas GT oficiales de Open Images V7 en `163b0da7bd489f47` y `c1253b922712637b` (IoU 0,85–0,94) + prueba unitaria obligatoria `test_m1_m2_solape_segunda_opinion_y_descarte_cero` en `test_openimages.py`.
   - **M2 + K5 + M3 aplicados sin redescargas (`aplicar_m1_m2_k5_t1.py`):**
     - Excluidos **40 IDs K5** (§1), **1 057 filas con `solape_persona > 0.0`** (M2: 1 052 exclusivas + 5 coincidentes con M3) y **4 filas adicionales M3** de auditoría visual con `solape == 0.0` (total 1 101 filas retiradas).
     - **Paquete final limpio (`manifiesto-t1-36clases.jsonl`, SHA-256 `8cdb2eaf644c1065af49236d93ba118cb41fd558ffe4f8456e6edb9682ef7a1b`):** **13 716 filas** (`entrenamiento: 9 661`, `calibracion: 2 322`, `desarrollo: 1 733`), **0 filas con `solape_persona > 0.0`**, `atribuciones-t1-36clases.jsonl` recalculado, `auditar_f1.py --sin-huellas` en verde (`ok=true`, 0 errores, `A_F1_4: 31`).
     - **Vocabulario certificable recalculado (`>= 200` ent y `>= 30` dev): 31 clases** (`boligrafo`, `gafas`, `movil`, `paraguas`, `peluche` quedan en el manifiesto de fábrica pero fuera del vocabulario certificado de T1).
5. **F1-D3 · Vectorización real lote 1 (`dinov2s-q8@1.0.0`) y comparación funcional A-F1-6 (§3):**
   - Vectorizadas las 14 817 vistas en lote 1 (1 hilo ORT CPU, `OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1`, Intel Xeon 2.30 GHz `avx/avx2`, ORT `1.24.4`): **0,9959 h CPU** (`3 585,22 s`), referencia fría sin contención **237,34 ms CPU/vista** (`134,4 MB` RSS; máx. `187,13 MB`).
   - Reutilizados el **100 %** de los vectores para las **13 716 filas supervivientes** (0 recálculo, sin publicar ningún `.npy` en git):
     - `vectores_npy_sha256`: `4ed25d8abb3088818c08e28a7575de9b4e4f562e73b3bf09f87638f1a32bffaf`;
     - `vectores_cabecera_sha256`: `959816ac64dec1c6ffc12b074dfa1ec97b09acc8d97d9e9021d53b8502c90f08`;
     - K2 interno inter-roles (`cos >= 0,97`): **0** (`ent vs dev: 0`, `ent vs cal: 0`, `cal vs dev: 0`).
   - Publicado `fabrica/datos/vectorizacion/decisiones-referencia-t1-36.jsonl` (`c557d4bb…`, 4 055 filas de `calibracion` + `desarrollo`, centroides L2 de `entrenamiento` de las 36 clases): precisión informativa en conocidas **83,28 %** (`3 218 / 3 864`; `desarrollo: 85,41 %`, `calibracion: 81,65 %`).
6. **A-F1-2 descriptivo (`4fa6b55`, `147e41d`) — Recall empírico prerregistrado de EfficientDet-Lite0:**
   - Protocolo congelado en `4fa6b55` (`protocolo-recall-privacidad-a-f1-2.json`) ejecutado estrictamente en memoria (0 imágenes en disco, 442 imágenes `validation` fuera de S2, 200 por categoría, 140,4 MB HTTP, 55,3 s CPU):
     - `Human face`: recall caja **91,47 %** (IC95 88,20–93,89 %), recall imagen **96,50 %**;
     - `Human head`: recall caja **91,32 %** (IC95 88,32–93,61 %), recall imagen **95,50 %**;
     - `Person`: recall caja **69,41 %** (IC95 65,28–73,25 %; 92,7–94,0 % en cajas medias/grandes, 52,7 % en cajas `< 2 %` área), recall imagen **92,50 %**.
7. **Paso 5 · Maestros SigLIP2 (`130528c`) — D-12, D-13 y D-14 corregidos; D-15 pendiente:**
   - **D-12:** `verificar_sha256=True` obligatorio en `ejecutar_f1_d4_siglip2.py` + verificación SHA-256 mediante sidecar en las cachés de torre de imagen y embeddings de texto.
   - **D-13:** atribución explícita CC-BY-4.0 de Google LLC y declaración honesta de licencia no verificada para `gemma_tokenizer.model` en GCS.
   - **D-14:** `sentencepiece==0.2.1` y `pillow==11.2.1` fijados en `fabrica/datos/maestros/requirements.txt`.
   - **D-15 (pendiente):** la comprobación de paridad de `siglip2_numpy.py` frente a `transformers` CPU (`75de2d55…`) sigue pendiente; por ello, el umbral `6584bd0` y el informe `3dfc618` permanecen marcados como **provisionales**. T1 no depende de maestros (100 % etiquetas humanas).

## Resumen de consumo F1 (todos los trabajos dentro de ≤ 4 h CPU y ≤ 20 GB)

| Trabajo F1 | HTTP real | CPU real | RSS máx. | Originales en disco |
| --- | ---: | ---: | ---: | ---: |
| F1-D2 CORe50 v2 (1 438 / 718) | 70,6 MB | 0,104 h | 177,2 MB | 0 |
| F1-D1 piloto+cal v2 (1 805 recortes) | 639,7 MB | 0,202 h | 280 MB | 0 |
| F1-D1 T1 36 clases (14 817 → 13 716 tras K5+M2+M3) | 4,52 GB | 0,899 h | 602,4 MB | 0 |
| F1-D3 vectorización lote 1 (14 817 → 13 716 reutilizados) | 0 B | 0,996 h | 187,1 MB | 0 |
| A-F1-2 recall privacidad (442 imgs `validation`) | 140,4 MB | 0,015 h | 275,0 MB | 0 |

## Pendiente del integrador (Claude Code)

- **M3:** nueva auditoría visual del residuo de privacidad sobre el paquete limpio `8cdb2eaf…` (31 clases certificables + desconocidos, 381 filas, semilla `20261208`).
- **K2 vectorial y comparación funcional A-F1-6 (§3):** sobre `manifiesto-t1-36clases.jsonl` (`8cdb2eaf…`) frente a `decisiones-referencia-t1-36.jsonl` (`c557d4bb…`).
- **Solicitud publicada:** `coordinacion/solicitudes/antigravity-20261204-paquete-t1-36-m1-m2-k5-d3.md`.

## Listo para integrar

- `ad944bf` · Corregir D-11: aislar hosts de datos frente al CDN de maestros.
- `102c998` · Entrega F1-D2 v2 post-K5 (CORe50 1 438 / 718 filas, `uso` y telemetría reconstruida D-3).
- `d89ddd0` · Corregir D-1, D-2 y D-3 en lote v2 cal+piloto y telemetría de `vectorizar_lote.py`.
- `4fa6b55` · Preparar cola T1 36 clases, motores reanudables y protocolo prerregistrado A-F1-2.
- `130528c` · Corregir D-12, D-13 y D-14 en maestros SigLIP2.
- `1e10229` · Entrega F1-D1 inicial: paquete v2 real T1 de 36 clases (14 817 recortes).
- `147e41d` · Medición empírica prerregistrada de recall A-F1-2 (EfficientDet-Lite0 sobre `validation`).
- *(commit siguiente)* · Entrega F1-D1/F1-D3 final T1-36 tras M1, M2, M3 y 40 exclusiones K5 (13 716 filas, 31 clases certificables, vectorización lote 1 reutilizada 100 % y `decisiones-referencia-t1-36.jsonl`).
