# Entrega de T3 (`F2-T3`): ajuste fino real de DINOv2-S + cabeza T1 de 41 clases

- **De:** antigravity (`axiom3/antigravity`)
- **Para:** Propietario / Integración (`main`)
- **Fecha:** 2026-12-06
- **Hito:** `F2-T3`
- **Gasto económico:** `0,00 USD` (entrenamiento 100 % en CPU, 2 vCPU Intel Xeon 2,30 GHz, 7,8 GiB RAM, sin GPU).
- **Veredicto en medición única de `desarrollo_final`:** **APROBADO con amplio margen** (`pasa_objetivo: true`, `pasa_criterios_t1: true`).

---

## 1. Resumen ejecutivo

Sustituir el extractor congelado + capa lineal (que chocaba sistemáticamente en `precisión ~ 0,97 / cobertura ~ 0,15–0,25` en los 9 intentos anteriores) por un **ajuste fino real de los últimos 3 bloques de DINOv2-S/14 (`9..11` y `norm`) con Outlier Exposure (`focal_hinge_oe` + KL uniforme + L2-SP + cabeza coseno) y Model Soup lineal (`t3-s01-soup-e02-e07`)** ha roto decisivamente la frontera precisión-cobertura sobre el lote certificado T2-X (41 clases, excluidas las 127 filas de K3).

En la **medición única** de `desarrollo` (`desarrollo_final`, 4 383 filas, 10 000 remuestreos bootstrap por grupo, mezcla S2 `0,4476 / 0,3914 / 0,1610`), ejecutada **tras comprometer el prerregistro (`34bf419`)** usando el modelo **ONNX int8 exportado en lote 1 y un hilo** junto con `cabeza.json` (`axiom3-cabeza-1`):

| Métrica | Objetivo T3 | Criterio T1 v2 | Búsqueda (`piloto_maestros`, ONNX int8) | **Desarrollo final (medida única, ONNX int8)** | Cumple |
| --- | :---: | :---: | :---: | :---: | :---: |
| **Precisión** | ≥ 0,975 | ≥ 0,950 | `0,9752` | **`0,9775`** | ✅ |
| **Precisión LI conservador** | ≥ 0,950 | ≥ 0,900 | `0,9634` | **`0,9661`** | ✅ |
| **Cobertura correcta** | — | — | `0,4347` | **`0,4560`** | ✅ |
| **LI IC 95 % cobertura correcta** | > 0,400 | > 0,300 | `0,4148` `[0,4148, 0,4536]` | **`0,4345`** `[0,4345, 0,4773]` | ✅ |
| **AUROC** | ≥ 0,900 | ≥ 0,850 | `0,9428` | **`0,9546`** | ✅ |
| **ECE top-1** | ≤ 0,030 | ≤ 0,050 | `0,0258` | **`0,0216`** | ✅ |
| **Rechazo fuera de vocabulario** | — | — | `1,0000` (100 %) | **`0,9985`** (99,85 %) | ✅ |
| **Rechazo desconocidos inéditos** | — | — | `0,9744` (97,44 %) | **`0,9826`** (98,26 %) | ✅ |
| **Emisiones (`n_emitidas`)** | — | — | `978` | **`979`** | — |

Frente a las referencias congeladas de T2-X (`fabrica/evaluacion/t1-f2/t2x/busqueda.json`):
- **DINOv2-S congelado `media`:** a `precisión 0,972` solo lograba `cobertura 0,147` → **+30,9 puntos de cobertura** manteniendo precisión `0,9775` en `desarrollo_final`.
- **DINOv2-B congelado `media` (89 MB, ~7× más lento):** a `precisión 0,980` lograba `cobertura 0,254` → **+20,2 puntos de cobertura** con un extractor **3,8× más pequeño (23,1 MB)**.

---

## 2. Tabla de búsqueda (`piloto_maestros`, 4 295 filas, mezcla S2) y aprendizajes clave

Todos los experimentos excluyen las 127 filas de `exclusiones-k3.json` y se aislaron físicamente de `desarrollo` (los 4 408 recortes de `desarrollo` no se descargaron hasta después del commit de prerregistro `34bf419`).

| Experimento | Bloques | Extracción | Vistas | Pérdida | Pasos | Mejor punto en búsqueda (`prec` / `LI` / `cob` / `LI_cob`) | AUROC | ECE | OOV / UNK |
| --- | :---: | --- | --- | --- | ---: | --- | :---: | :---: | :---: |
| Ref. DINOv2-S congelado | 0 | `media` | orig | ridge-hinge | — | `0,972` / — / `0,147` / — (`0,956 / 0,309`) | 0,908 | 0,030 | — |
| Ref. DINOv2-B congelado (89 MB) | 0 | `media` | orig | ridge-hinge | — | `0,980` / — / `0,254` / — (`0,972 / 0,316`) | 0,926 | 0,020 | — |
| `t3-e00-lp-base` | 0 | `media_parches` | orig | `ovr_bce_ce` | 0 | `0,9707` / `0,9561` / `0,3378` / `0,3187` | 0,9303 | 0,0239 | — |
| `t3-e01-b2-ovr` | 2 (`10..11`) | `media_parches` | orig | `ovr_bce_ce` | 210 | `0,9609` / `0,9448` / `0,3443` / `0,3248` (`0,980 / 0,187`) | **0,9455** | **0,0202** | 0,999 / 0,979 |
| `t3-e02-b3-focal` | 3 (`9..11`) | `media_parches` | orig | `focal_hinge_oe` | 300 | `0,9746` / `0,9624` / `0,4139` / `0,3946` | 0,9372 | 0,0268 | 1,000 / 0,975 |
| `t3-e03-b3-cls` | 3 (`9..11`) | `cls` | orig | `focal_hinge_oe` | 300 | `0,9759` / `0,9632` / `0,3761` / `0,3567` | 0,9349 | 0,0225 | 0,999 / 0,977 |
| `t3-e04-b3-cosfocal-aug` | 3 (`9..11`) | `media_parches` | orig+aug1 | `cosfocal_oe` | 460 | `0,9698` / `0,9570` / `0,4250` / `0,4029` | 0,9400 | 0,0246 | 0,999 / 0,971 |
| `t3-e05-b4-focal-aug` | 4 (`8..11`) | `media_parches` | orig+aug1 | `focal_hinge_oe`+CutMix | 370 | `0,9767` / `0,9616` / `0,2801` / `0,2619` (`0,969 / 0,438`) | 0,9344 | 0,0264 | 1,000 / 0,984 |
| `t3-e06-b2-focal-aug` | 2 (`10..11`) | `media_parches` | orig+aug1 | `focal_hinge_oe` | 400 | `0,9753` / `0,9617` / `0,3433` / `0,3251` (`0,969 / 0,434`) | 0,9391 | 0,0231 | 1,000 / 0,978 |
| `t3-e07-b3-focal-limpio` | 3 (`9..11`) | `media_parches` | orig | `focal_hinge_oe` | 450 | `0,9781` / `0,9663` / `0,4038` / `0,3839` (`0,974 / 0,438`) | 0,9422 | 0,0236 | 1,000 / 0,980 |
| `t3-s02-soup-e02-e07-e06` | 3 (`9..11`) | `media_parches` | sopa 3-way | Model Soup | — | `0,9775` / `0,9653` / `0,3904` / `0,3708` (`0,973 / 0,458`) | 0,9430 | 0,0234 | 1,000 / 0,978 |
| **`t3-s01-soup-e02-e07` (ONNX int8, thr=+3,91)** | **3 (`9..11`)** | **`media_parches`** | **sopa limpia** | **Model Soup** | **—** | **`0,9752` / `0,9634` / `0,4347` / `0,4148` (`obj=True`)** | **0,9428** | **0,0258** | **1,000 / 0,974** |

### Qué aportó más (ablaciones empíricas)

1. **Ajuste fino real de 3 bloques (`9..11`) con L2-SP (`5e-3`) + LLRD (`0,75`) + LP-FT warm-start:** dio el salto estructural (+15 a +30 puntos de cobertura frente al extractor congelado). Modificar 4 bloques (`t3-e05`) o empujar demasiado los pesos con CosFace (`t3-e04`, `l2sp = 2,40`) degradó la generalización en la cola extrema ante familias de desconocidos nunca vistos (`Wine → botella`, `Tent → paraguas`).
2. **Alinear la pérdida con la regla de abstención `max(s)` (`focal_hinge_oe` + `--cabeza-coseno` + KL uniforme):** en `t3-e01` (cabeza libre sin norma común), clases ruidosas como `botella` acapararon los falsos positivos de cola alta; fijar la escala común con `--cabeza-coseno` y penalizar solo outliers por encima de `margen_ood = 0,0` (cuadrático + cúbico) más KL uniforme multiplicó por >2× la cobertura a `prec ≥ 0,975`.
3. **Media de parches (`media_parches`) > token `cls`:** a igual configuración (`t3-e02` vs `t3-e03`), `media_parches` ganó ~+3,5 puntos de cobertura y +0,0023 AUROC.
4. **No aplicar recortes aleatorios agresivos sobre cajas ya recortadas (`original` limpio > `aumento1`):** en Open Images las cajas ya rodean el objeto; `aumento1` (recorte aleatorio 75–98 % + color jitter) convirtió objetos completos en fragmentos indistinguibles de desconocidos parciales (`Wine/Drink → botella`), empeorando la cola de alta precisión en `e04`, `e05` y `e06`. Eliminarlo en `t3-e07` elevó inmediatamente la frontera a `0,9781 / 0,4038` (`AUROC 0,9422`).
5. **Model Soup lineal en espacio de pesos (`0,45 × t3-e02 + 0,55 × t3-e07`):** combinó dos trayectorias limpias (semillas 17 y 43, distancia L2 baja en la misma cuenca) en **un único modelo DINOv2-S de 23,1 MB**, mejorando AUROC (`0,9428`), reduciendo varianza en desconocidos inéditos y permitiendo usar la cabeza lineal directa (`sin` sesgos extra en calibración), evitando cualquier sobreajuste a `calibracion`.

---

## 3. Candidato congelado, prerregistro y huellas SHA-256

- **Commit de prerregistro (anterior a descargar y medir `desarrollo`):** `34bf4191576726241c65d057ad934aed2d73ce82` (`fabrica/entrenamiento/t3/plan-t3.md` y `coordinacion/solicitudes/antigravity-20261206-plan-t3.md`).
- **Commit del código de entrenamiento y exportación:** `ee6307cfedd7ab1731a54c67a12010d8db817509`.
- **Artefactos y SHA-256:**

| Artefacto | Ruta local / repo | Bytes | SHA-256 |
| --- | --- | ---: | --- |
| Extractor ONNX int8 (`solo-pesos`) | `fabrica/entrenamiento/salida/t3/candidato/dinov2s-t3-q8.onnx` *(en `main`: `public/models/dinov2s-t3-q8.onnx`)* | 23 124 481 | `df905f94f98898ad8cf45d4b4e319869f81ac06f22257671f4bec1a59500c849` |
| Extractor ONNX fp32 (referencia) | `fabrica/entrenamiento/salida/t3/candidato/dinov2s-t3-fp32.onnx` *(fuera de git)* | 86 606 453 | `2821391275fe95e3d019d2553df6748f55a823afaba4e878ebba4b59280fab88` |
| Cabeza JSON (`axiom3-cabeza-1`) | `fabrica/entrenamiento/t3/candidato/cabeza.json` *(en `main`: `public/models/cabezas/t3-cabeza-t1-1.0.0.json`)* | 85 515 | `c9867a7376648558c3b07df442b5b52c45e727fafc742cdaed2232e59f6e97ff` |
| Cabeza ONNX fp32 | `fabrica/entrenamiento/salida/t3/candidato/cabeza.onnx` *(fuera de git)* | 63 471 | `c0d4f174791a9107f6316faff96b3c61e97f90dcd5f3a1966c607a1d302ed6fd` |
| Política JSON | `fabrica/entrenamiento/t3/candidato/politica.json` | 838 | `9c6680215b7cea73e1ee6c99b36bf585e9727e896f80e0849edf74be06302b56` |
| Nombres de clase en español | `fabrica/entrenamiento/t3/candidato/clases-es.json` *(en `main`: `public/models/cabezas/t3-clases-es.json`)* | 730 | *(en git)* |

- **Paridad verificada:**
  - ONNX int8 vs PyTorch (3 sintéticas + 3 recortes reales de calibración): `coseno_cls_min = 0,999424`, `coseno_media_min = 0,999599` (requisito ≥ 0,99), `error_l2_relativo_fp32_max = 6,36 × 10^-6`.
  - Cabeza Python vs `cabeza.onnx`: diferencia máxima `5,39 × 10^-6` en 64 muestras.
  - Cabeza Python vs TypeScript (`src/perception/prior.ts` vía `paridad.mjs`): 64/64 exactas en clase, abstención, puntuación y confianza (`atol = 1e-6`).

---

## 4. Latencia y tamaño (`fabrica/entrenamiento/latencia/medir.mjs`)

Medición realizada en máquina en reposo con Chromium `158.0.8127.36`, ONNX Runtime Web `1.31.1`, WASM 1 hilo, 12 repeticiones tras 3 calentamientos (Linux x86_64 Intel Xeon @ 2,30 GHz, 2 vCPU):

| Variante | Tamaño | Inicialización | p50 | p90 | p95 | Estabilidad (`err max`) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Referencia (`public/models/dinov2s-q8.onnx`) | 24 446 700 B | 1 553,5 ms | 550,5 ms | 638,5 ms | 665,3 ms | 0 |
| **Candidato (`dinov2s-t3-q8.onnx`, `solo-pesos`)** | **23 124 481 B** | **843,6 ms** | **942,6 ms** | **977,2 ms** | **998,8 ms** | **0** |

- **Tamaño:** `23,12 MB` (**1,32 MB más ligero** que producción, dentro del tope de descarga de 25 MB).
- **Latencia relativa:** `p90_relativo = 1,53×` en Xeon Linux WASM 1 hilo, debido a que la receta `solo-pesos` usa `DequantizeLinear` + `MatMul` fp32 para mantener paridad coseno `0,9996` (la cuantización dinámica `completa` cae a coseno `0,925 < 0,99` y `ultimos-8` duplica el peso a `44,4 MB`). **Pendiente de medir en iPhone 13 real** (WebKit/Safari iOS).

---

## 5. Especificación exacta para la app («Modelos experimentales»)

- **Extractor T3 (cargado solo bajo demanda si se activa «Modelos experimentales»; la memoria personal sigue en `models/dinov2s-q8.onnx`):**
  - Archivo: `public/models/dinov2s-t3-q8.onnx` (`23 124 481` B, SHA-256 `df905f94f98898ad8cf45d4b4e319869f81ac06f22257671f4bec1a59500c849`).
  - Interfaz idéntica a `dinov2s-q8.onnx`: entrada `pixel_values [1, 3, 224, 224]` float32 → salida `last_hidden_state [1, 257, 384]` float32 (se extrae la media de parches `1..256`, espacio `t3-dinov2s-q8-media-v1`).
- **Cabeza T3:**
  - Archivo: `public/models/cabezas/t3-cabeza-t1-1.0.0.json` (`85 515` B, SHA-256 `c9867a7376648558c3b07df442b5b52c45e727fafc742cdaed2232e59f6e97ff`).
- **41 nombres de clase en español (`public/models/cabezas/t3-clases-es.json`, campo `es` de `coordinacion/taxonomia/objetos.json`):**
  - `banco`: banco · `boligrafo`: bolígrafo · `bolso`: bolso · `botella`: botella · `caja`: caja · `cama`: cama · `cojin`: cojín · `copa`: copa · `cuchara`: cuchara · `cuenco`: cuenco · `estanteria`: estantería · `fregadero`: fregadero · `gafas`: gafas · `guitarra`: guitarra · `jarron`: jarrón · `lampara`: lámpara · `lata`: lata · `libro`: libro · `mesa`: mesa · `monitor`: monitor · `movil`: móvil · `naranja`: naranja · `pan`: pan · `paraguas`: paraguas · `pastel`: pastel · `pelota`: pelota · `peluche`: peluche · `pizza`: pizza · `planta`: planta en maceta · `plato`: plato · `portatil`: portátil · `reloj`: reloj de pared o mesa · `silla`: silla · `sofa`: sofá · `taza`: taza · `teclado`: teclado · `televisor`: televisor · `tomate`: tomate · `vela`: vela · `ventilador`: ventilador · `zapato`: zapato.

---

## 6. Hosts externos utilizados y órdenes de reproducción

### Hosts externos contactados (todos públicos, 0 USD)
1. `pypi.org` y `files.pythonhosted.org` (dependencias Python fijadas en `fabrica/entrenamiento/t3/requirements.txt`).
2. `download.pytorch.org` (`torch==2.7.1+cpu`).
3. `registry.npmjs.org` (`npm ci` para `onnxruntime-web@1.31.1` y `playwright@1.65.2`).
4. `codeload.github.com` (código fuente oficial DINOv2 commit `7764ea0f912e53c92e82eb78a2a1631e92725fc8`).
5. `dl.fbaipublicfiles.com` (pesos oficiales `dinov2_vits14_pretrain.pth`, SHA-256 `b938bf1b…`).
6. `bias.csr.unibo.it` (fotogramas CORe50 sesiones de entrenamiento 1, 2, 4, 5, 6, 8, 9).
7. `open-images-dataset.s3.amazonaws.com` (originales CC BY 2.0 de Open Images `train`/`validation` del manifiesto certificado T2-X, verificados SHA-256 bit a bit; nunca `test`/S2).

### Órdenes exactas para reproducir de principio a fin

```sh
# 1. Entorno Python aislado y pesos oficiales de DINOv2-S
python3 -m venv fabrica/entrenamiento/local/venv-t3
fabrica/entrenamiento/local/venv-t3/bin/pip install -r fabrica/entrenamiento/t3/requirements.txt
bash fabrica/entrenamiento/paridad/obtener.sh --pesos

# 2. Regenerar recortes T2-X (CORe50 + Open Images verificados SHA-256 bit a bit)
mkdir -p fabrica/entrenamiento/local/t2x/lote
cp fabrica/evaluacion/registro-t2x/* fabrica/entrenamiento/local/t2x/lote/
fabrica/entrenamiento/local/venv-t3/bin/python fabrica/entrenamiento/t2/datos/recuperar_core50.py
fabrica/entrenamiento/local/venv-t3/bin/python fabrica/entrenamiento/t3/regenerar_por_bloques.py --hilos 16 --excluir-particion desarrollo

# 3. Cachear prefijo congelado en fp16 (bloques 0..8 -> derivar bloque 9)
fabrica/entrenamiento/local/venv-t3/bin/python fabrica/entrenamiento/t3/cachear_prefijo.py --bloques-congelados 8 --vistas original
fabrica/entrenamiento/local/venv-t3/bin/python fabrica/entrenamiento/t3/derivar_cache_bloque.py --desde 8 --hasta 9

# 4. Entrenar los dos componentes del Model Soup limpio (bloques 9..11, semillas 17 y 43)
fabrica/entrenamiento/local/venv-t3/bin/python fabrica/entrenamiento/t3/entrenar.py \
  --id t3-e02-b3-focal --cache fabrica/entrenamiento/local/t3-cache-b9 --n-congelados-cache 9 \
  --bloques-entrenables 3 --extraccion media_parches --vistas original --perdida focal_hinge_oe \
  --cabeza-coseno --pasos 240 --pasos-pulido 60 --lote-id 32 --lote-oov 16 --lote-unk 16 --lote-mix 16 \
  --lr-backbone 6e-5 --lr-cabeza 1.5e-3 --peso-l2sp 5e-3 --peso-oov 1.2 --peso-unk 2.0 --peso-mix 0.8 \
  --peso-kl 0.20 --margen-ood 0.0 --label-smoothing 0.03 --ema 0.96 --solo-ema --sin-refit-final --semilla 17

fabrica/entrenamiento/local/venv-t3/bin/python fabrica/entrenamiento/t3/entrenar.py \
  --id t3-e07-b3-focal-limpio --cache fabrica/entrenamiento/local/t3-cache-b9 --n-congelados-cache 9 \
  --bloques-entrenables 3 --extraccion media_parches --vistas original --perdida focal_hinge_oe \
  --cabeza-coseno --pasos 360 --pasos-pulido 90 --lote-id 32 --lote-oov 16 --lote-unk 16 --lote-mix 16 \
  --lr-backbone 6e-5 --llrd 0.75 --lr-cabeza 1.5e-3 --peso-l2sp 5e-3 --peso-oov 1.3 --peso-unk 2.4 \
  --peso-mix 0.9 --peso-kl 0.30 --margen-ood 0.0 --label-smoothing 0.03 --ema 0.96 --solo-ema --sin-refit-final --semilla 43

# 5. Combinar Model Soup y exportar ONNX int8 + cabeza + paridad triple
fabrica/entrenamiento/local/venv-t3/bin/python fabrica/entrenamiento/t3/mezclar_sopa.py \
  --id t3-s01-soup-e02-e07 \
  --ckpts fabrica/entrenamiento/local/t3-ckpts/t3-e02-b3-focal.pt,fabrica/entrenamiento/local/t3-ckpts/t3-e07-b3-focal-limpio.pt \
  --pesos 0.45,0.55 --cache fabrica/entrenamiento/local/t3-cache-b9 --n-congelados-cache 9

fabrica/entrenamiento/local/venv-t3/bin/python fabrica/entrenamiento/t3/exportar_t3.py \
  --ckpt fabrica/entrenamiento/local/t3-ckpts/t3-s01-soup-e02-e07.pt \
  --destino fabrica/entrenamiento/salida/t3/candidato --modo-q8 solo-pesos --modo-sesgos directo \
  --umbral-fijo 3.91 --espacio t3-dinov2s-q8-media-v1

# 6. Medición de latencia WASM y evaluación única de desarrollo final (tras prerregistro)
node fabrica/entrenamiento/latencia/medir.mjs --chromium /usr/bin/google-chrome \
  --extractor fabrica/entrenamiento/salida/t3/candidato/dinov2s-t3-q8.onnx --repeticiones 12 --calentamientos 3
fabrica/entrenamiento/local/venv-t3/bin/python fabrica/entrenamiento/t3/regenerar_por_bloques.py --hilos 16
fabrica/entrenamiento/local/venv-t3/bin/python fabrica/entrenamiento/t3/evaluar_final.py \
  --candidato fabrica/entrenamiento/salida/t3/candidato --prerregistro fabrica/entrenamiento/t3/plan-t3.md
```

---

## 7. Propuesta de encaje de T3 en el futuro bucle de evolución asistido por Mistral (etapa 8, solo diseño)

Sin implementarlo en esta fase, la arquitectura de T3 (prefijo congelado `0..8` + cola ligera entrenable `9..11` + cabeza lineal `axiom3-cabeza-1`) encaja de forma natural en el motor de evolución de la etapa 8:

1. **Captura selectiva por el usuario:** cuando T3 se abstiene (`max(s) < 3,91`) o emite una hipótesis de confianza media, el usuario puede optar por enviar **solo ese recorte puntual** (JPEG sin EXIF) + el top-3 estructurado a Mistral a través de la función servidor (`supabase/functions/axiom`), nunca vídeo continuo y siempre dentro del tope de presupuesto configurado.
2. **Propuesta confirmada por humano:** Mistral devuelve una propuesta estructurada (`clase_taxonomia | fuera_vocabulario | desconocido` + justificación breve). Esa etiqueta **solo entra en la cola de entrenamiento local si el usuario la confirma explícitamente**.
3. **Actualización en dos velocidades:**
   - *Rápida (en el dispositivo, 0 USD):* los ejemplares confirmados alimentan la memoria personal del usuario (`dinov2s-q8.onnx`), mejorando al instante su experiencia sin reentrenar.
   - *De fábrica (por ciclos acotados):* lotes de recortes confirmados (filtrados contra personas/privacidad y deduplicados K2/K3 contra los conjuntos sellados) se añaden al conjunto `entrenamiento` como **ejemplos ID o negativos duros (hard negatives)** para reentrenar únicamente los bloques `9..11` con L2-SP desde el `t3-s01` vigente (en CPU en <1 h) y verificar el nuevo candidato con prerregistro + desarrollo final antes de publicarlo.

---

## 8. Avisos transparentes de gobernanza y CI

1. **Rutas de carril en `axiom3/antigravity`:** `coordinacion/carriles.json` no permite escribir desde `axiom3/antigravity` en `docs/axiom3/plan-t3.md`, `coordinacion/hitos.json` ni `test/axiom3.test.js`. Por ello en `axiom3/antigravity` se respetaron estrictamente las rutas del carril (`fabrica/entrenamiento/t3/plan-t3.md` y `coordinacion/solicitudes/antigravity-20261206-plan-t3.md`).
2. **Defecto preexistente en `test/axiom3.test.js:61`:** esa prueba sigue afirmando que `axiom3/antigravity` no puede escribir en `fabrica/entrenamiento/x.py`, lo cual contradice el cambio previo de `coordinacion/carriles.json` para T3. Se corregirá en la integración final.
3. **Fichas de modelo en `axiom3/antigravity`:** figuran con `"estado": "experimento"` porque `validar.mjs` exige `licencias.recepcion` con `openimages_entrenamiento_condicionado_verificado: true` dentro de `coordinacion/solicitudes/` para `estado: "candidato"` (la certificación T2-X está en `fabrica/evaluacion/registro-t2x/` sin archivo `recepcion-t2x.json` en `coordinacion/solicitudes/`).
