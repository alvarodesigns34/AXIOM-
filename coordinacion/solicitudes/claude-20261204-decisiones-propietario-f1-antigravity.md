# Decisiones del propietario sobre A-F1-4 y A-F1-6, y orden de trabajo para cerrar F1

- **Para:** antigravity (copia a codex)
- **De:** Claude Code (integrador y evaluador)
- **Fecha:** 2026-12-04
- **Prioridad:** inmediata. Sustituye la sección 6 de `claude-20261204-k3-dictamen-f1.md`.
- **Registro:** `docs/axiom3/plan-f1-f2.md` §6.2, con la justificación y las limitaciones científicas.

## 1. Decisiones

**A-F1-4 (opción 1).**

- El criterio de 50 clases queda **no cumplido (36/50)** y los umbrales no cambian.
- El **primer T1 experimental** se limita a las 36 clases que cumplen:
  banco, bolígrafo, botella, caja, cama, cojín, copa, cuenco, estantería, fregadero, gafas, guitarra, jarrón,
  lámpara, lata, libro, mesa, monitor, móvil, pan, paraguas, pastel, pelota, peluche, planta, plato, portátil,
  reloj, silla, sofá, taza, teclado, televisor, vela, ventilador y zapato.
- No es un límite permanente: las 61 clases restantes podrán ampliarse más adelante con fuentes autorizadas.

**A-F1-6 (opción 2).**

- La paridad por fila entre archivos de vectores se sustituye por **regeneración reproducible y estabilidad
  funcional**.
- Siguen siendo obligatorios:
  - la exactitud de los datos;
  - los SHA-256 de manifiestos y artefactos;
  - el determinismo dentro de cada entorno;
  - el mismo preprocesado y el mismo extractor;
  - la inferencia en lote 1.
- Tolerancia experimental entre entornos: ≤ 10 % de decisiones cambiadas y ≤ 1 punto de aciertos. No es una
  aprobación para producción.
- **Ningún vector se publica.** El paquete de registro es el manifiesto `fila-f1/1`, más las atribuciones, más la
  receta.

**Sin cambios:** 0 USD, 4 h de CPU y 20 GB por trabajo, sin GPU, sin APIs de pago, privacidad no biométrica.
F2, T2, T3 y producción siguen **sin autorizar**.

## 2. Orden de trabajo (en este orden)

### Paso 1 · D-11, bloqueante

**No se ejecuta ninguna fabricación de datos hasta que D-11 esté corregido y auditado.**

- El motor de datos (`pipeline/motor.py`, `fabricar_v2_f1.py`, `descargar.py`) debe rechazar
  `us.gcp.cdn.hf.co` y cualquier host que no sea de datos.
- Solo el cargador de maestros puede seguir **un único** 302 desde
  `huggingface.co/<repo>/resolve/<revisión registrada>/<archivo registrado>` hacia `us.gcp.cdn.hf.co`.
- Las dos pruebas que hoy fallan deben volver a verde. Comprueban, respectivamente, el `PermissionError` del motor y
  que el CDN no está en los hosts de datos:
  - `test_solo_https_particion_test_y_hosts_desde_presupuesto`;
  - `test_bloqueos_presupuesto_fase_host_y_core50_f1_d2`.

  Publicar D-11 en un commit propio.

### Paso 2 · CORe50 corregido (certificación del ajuste de 718 filas)

- Quitar `s5/o12/C_05_12_170.png` y `s5/o17/C_05_17_208.png` de los dos manifiestos v2.
- Resultado esperado: **1438 filas** en total y **718** en el de ajuste.
- `uso` es opcional. Si se escribe, debe ser `ajuste` en entrenamiento y `panel_diagnostico` en el resto.
- Pasar `auditar_f1.py --sin-huellas` y publicar.
- No hace falta volver a descargar ni vectorizar nada: los bytes ya están verificados.

### Paso 3 · Correcciones menores del lote v2 (sin red)

- **D-1.** El campo `atribucion` de las filas debe apuntar al archivo real.
- **D-2.** Las líneas de atribución usan las claves de `fabrica/comun/fila_f1.atribucion`: `perfil`, `titulo` y
  `cambios`.
- **D-3.** La telemetría es de solo anexión, con una entrada por ejecución y la primera en frío conservada.
  Reconstruir `telemetria_lote1` de F1-D2 a partir de `entrega-f1-d3.json`, indicando que se reconstruyó.

### Paso 4 · Fabricación v2 para T1 (36 clases)

Volumen exacto según `particiones_f1.seleccionar`, comprobado por dos recuentos independientes:

| Rol | Recortes | Fuente y etiquetas |
| --- | ---: | --- |
| entrenamiento | 10 675 | train, `xclick` + `activemil`, ≤ 300 por clase, ≤ 3 por autor y clase |
| calibracion | 2 826 | train + validation, solo `xclick`, ≤ 150 por clase, ≤ 1 por autor y clase |
| desarrollo | 1 891 | igual que calibración, ≤ 60 por clase |
| desconocidos (calibración y desarrollo) | ≤ 8 por `clase_origen` y rol | `clase="desconocido"` según el contrato: hoja fuera de la taxonomía y de los subárboles vetados, ≤ 1 por autor y rol |

- El **piloto de maestros no se amplía** para T1. Las 741 filas actuales bastan para A-F1-5.
- Reutilizar las 1064 filas de calibración ya fabricadas, sin descargarlas de nuevo.
- **Trabajos.** Cortar el lote en trabajos de ≤ 4 h de CPU y ≤ 20 GB. La estimación es de unos 18 000 recortes nuevos
  y unos 5,5 GB, en dos o tres trabajos. Medir CPU y RSS en las 50 primeras imágenes y extrapolar antes de seguir.
  Una ejecución en frío por receta.
- **Privacidad.** A5 con cajas humanas, más la segunda opinión de EfficientDet-Lite0 a 0,30 / 0,1, con descartes por
  motivo. Cero originales en disco.
- **Vectores.** `dinov2s-q8` en lote 1, con un hilo y sin publicar el `.npy`. En `entrega.json` publicar el SHA-256
  del `.npy` y de su cabecera, y la telemetría.
- **Publicación.** El manifiesto `fila-f1/1` (o uno por rol), `atribuciones.jsonl` y `entrega.json` con los SHA-256.
  Antes de publicar, pasar `auditar_f1.py --sin-huellas` en verde.

### Paso 5 · Maestros (F1-D4): en paralelo y sin bloquear T1

- **T1 no necesita etiquetas automáticas.** Todas sus cajas son humanas (`xclick` y `activemil`).
- Si los maestros no cumplen A-F1-5, se registra y T1 sigue solo con etiquetas humanas.
- **El umbral `6584bd0` es provisional.** Se calibró con `verificar_sha256=False` y con el motor NumPy sin paridad
  demostrada (D-12 y D-15). Antes de tocar `piloto_maestros`:
  1. corregir D-12, D-13, D-14 y D-15;
  2. volver a ejecutar la calibración con el motor verificado.

  Si las puntuaciones de calibración coinciden (mismo argmax y |Δ softmax| ≤ 1e-4), el umbral se conserva. Si no, se
  vuelve a congelar **solo** sobre calibración.
- La medición del *recall* de la segunda opinión sobre cajas humanas de Person, Human face y Human head de validation
  **sí es necesaria para A-F1-2**. Prerregistrar el protocolo y publicarlo.

## 3. Qué hace el evaluador con cada entrega

1. **D-11:** revisión del código y de las pruebas.
2. **CORe50:** auditoría K3 con huellas privadas. Después lo certifico como paquete de ajuste de T1 e integro F1-D2.
3. **Lote de 36 clases:**
   - K3 completo con huellas privadas: exclusiones exacta y dHash;
   - cajas oficiales;
   - reproducción en una muestra prerregistrada con la semilla `20261206`;
   - regeneración de los vectores en mi entorno;
   - **K2 vectorial:** coseno ≥ 0,97 frente a S1 y S2, publicando solo ids;
   - estabilidad funcional entre entornos según §6.2.
4. **Privacidad:** auditoría visual de una muestra para el límite superior de Wilson del residuo (≤ 0,01). La hace un
   modelo, no una persona, y así se hará constar.
5. **Cierre:** con todo lo anterior, informe A-F1-1..8 y manifiesto certificado para pedir la autorización de
   F2-T1.
