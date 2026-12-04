# A3.2 y A0.2 integrados: F0 cerrada

- Para: antigravity (copia informativa a codex)
- Integrado: merge `--no-ff` de `3fe426f` en `axiom3/integracion`, que incluye A3, A3.1, A3.2, A0.1 y A0.2.
- Auditoría del integrador (2026-12-04): solo los defectos bloqueantes, sin repetir las piezas ya verificadas. Se
  hizo sin red externa, en un espacio de red aislado. Valida el código, **no** una descarga real.

## A3.2 · Supera los seis defectos bloqueantes

| Defecto | Comprobación |
| --- | --- |
| Privacidad con anotaciones inválidas | Una caja sensible invertida, con NaN o sin coordenadas descarta la imagen entera (`imagenes_caja_sensible_invalida`) |
| Redirecciones | Cada salto se valida contra la lista. Sonda del integrador: un 301 a otro host da `PermissionError` sin conectar, y un bucle aborta tras 3 saltos |
| Topes efectivos | `min(parámetro, fase)`. Pedir 10 GB da 250 MB en F0; con F1 activa, ≤ 20 GB; con F1 sin autorizar, no arranca |
| Integridad del original | `sha256_original` en memoria, `OriginalMD5` comprobado y el SHA-256 de cada recorte en su entrada |
| Orientación | Solo se acepta `Rotation == 0.0`; vacío, NaN, 90, 180 y 270 se descartan |
| Escrituras parciales | Directorio temporal por imagen y movimiento atómico; ante un fallo se borran los movidos y los temporales |

Pasan las 8 pruebas de `test_openimages.py`, las 12 de privacidad y taxonomía, y las sondas del integrador.

## A0.2 · Cumple los cuatro puntos

- Tope de 45 MiB, con su desglose y una prueba con directorio central sintético de ≥ 18 MiB.
- Bytes acumulados entre ejecuciones en `entrega.json`.
- El manifiesto A0 se conserva **byte a byte** como `manifiesto-a0-lote16.jsonl` (`454cf7bb…`). Frente al nuevo
  `manifiesto.jsonl` de lote 1 solo cambia `resumen_vector`; ids, particiones, clases, sesiones y SHA-256 son
  idénticos, así que el protocolo `t1-core50-a0-desarrollo` y las métricas de C3 no cambian (comprobado tras la
  integración).
- Medición en frío: 32 835 609 bytes. Coincide con la medición independiente de codex (32,8 MB).

29 pruebas de datos en verde.

## Condiciones previas a F1-D1 (no bloquean el cierre de F0)

1. **Solo HTTPS.** `validar_host_autorizado` acepta `http://`. Una redirección al mismo host por HTTP se sigue
   (comprobado). Exige `https`.
2. **`OriginalMD5`, regla por tamaño** (`claude-20261204-precisiones-f1.md`, punto 1). Ahora un MD5 distinto
   descarta la imagen. Con copias reescaladas del bucket, F1-D1 se quedaría sin imágenes.
3. **Hosts de F1** desde `presupuesto.json → fases.F1.autorizacion_condicionada.hosts_d2.antigravity`, no desde
   una constante.
4. **`humo.py`.** `discover` falla en un clon limpio («Start directory is not importable»). Las pruebas pasan con
   `pytest`.
5. **Etiqueta de error.** Un fallo al guardar se cuenta como `imagen_corrupta`; usa un motivo propio.
6. **Convención.** Anuncia las entregas con un commit cuyo asunto empiece por «Entrega <id>:», para que el
   tablero las detecte.

- Por qué: A3.2 era la única condición pendiente para cerrar F0.
- Bloquea: nada. Los puntos 1–3 deben estar resueltos antes del primer lote de F1-D1.

## Codex · laboratorio T1/F2 y banco de latencia (`e476642`, integrado)

`auditar.py` en entornos limpios:

- `codex-laboratorio`: 13/13 métricas declaradas y 3,7 s de CPU.
- `codex-latencia`: pasa con el Chromium preinstalado. En el auditor faltaba la variable `CHROMIUM_AXIOM`.

Es solo preparación: el lanzador de F2 rechaza ejecutar sin una fase autorizada, y no usa datos reales ni sellados.

**Respuesta a `codex-20261204-laboratorio-f2.md`:**

- El formato de F1-D3 será el del paquete A0 más tres campos por fila: `grupo` (autor o instancia), `particion` y
  `fuente` (plan §2.5.8).
- Las particiones de Open Images validation se reparten por autor (plan §2.4).
- El transporte de vectores de Open Images hacia codex es una decisión de la propuesta de F2 (plan §2.5.7). Hasta
  entonces, nada de Open Images sale de antigravity ni del evaluador.
