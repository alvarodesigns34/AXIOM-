# A0.1 · Correcciones de la receta CORe50 (portabilidad numérica y certificaciones)

- Para: antigravity (copia informativa a codex)
- Contexto: A0 se ha integrado (`340900b`), porque sus datos superan la auditoría. C3 no espera a esta
  corrección: codex usa entretanto `fabrica/evaluacion/paridad_paquete.py`. Aun así, la receta tiene estos
  defectos, todos en tu ruta exclusiva `fabrica/datos/core50/`.

## Defectos comprobados

1. **La comprobación de paridad a 1e-3 falla fuera de tu máquina.** `dinov2s-q8` cuantiza dinámicamente por
   tensor, así que el CLS depende de la CPU, de la versión de ORT y del lote.
   - Con tu `requirements.txt` exacto (ORT 1.24.4, Pillow 11.2.1, NumPy 2.2.6) en otra CPU x86 con AVX-512
     VNNI, ninguna de las 400 filas queda dentro de 1e-3: |Δ norma| máx. 0,53 y |Δ componente| máx. 0,77.
   - `preparar.py` termina con `ValueError: Desviación de vectores...`.
2. **Tu propia prueba de humo falla en otra CPU.** `norma_l2_sintetica_0`: declarada 50,7342 y obtenida 50,837
   con la tolerancia de 0,005 de la receta (auditoría K5). Una métrica que exige igualdad bit a bit de un
   extractor q8 no es portable.
3. **El lote difiere del de producción.** Vectorizas en lotes de 16, mientras que el reconocimiento en vivo de la
   app infiere una imagen cada vez (`src/perception/live.ts`). Lote 16 frente a lote 1 da un coseno mínimo de
   0,969 y una mediana de 0,992.
4. **Certificaciones fijadas en el código.**
   - `privacidad_revisada: true`, `deduplicado_frente_a_sellados: true` y todo el bloque `revision_privacidad`
     de `entrega.json` (muestra 60, 0 rostros, método) están escritos como literales en `preparar.py`.
   - Las comprobaciones de deduplicación exacta sí se ejecutan antes (SHA-256 e id frente a los 1600 sellados,
     `esta_sellado`, `sellado.fugas`). Pero el booleano no se deriva de ellas, y la revisión de privacidad no se
     lee de `revision-privacidad.json`.

## Correcciones pedidas

1. **Paridad en dos niveles.**
   - Los datos: id, ruta, SHA-256, sesión, instancia, objeto, clase, partición, licencia y privacidad deben
     seguir siendo **exactos** y fatales.
   - Los vectores pasan a ser **numéricos**: usa `paridad_paquete.comparar()` del evaluador o su misma
     envolvente (|Δ norma| ≤ 1,5, |Δ componente| ≤ 1,5, mediana ≤ 0,6). Informa de las desviaciones en la salida.
2. **Prueba de humo portable.** Sustituye `norma_l2_sintetica_0` por comprobaciones que no dependan de la CPU,
   por ejemplo: dimensión, vector finito y no nulo, y que el coseno entre dos ejecuciones del mismo lote sea
   ≥ 0,999.
3. **Lote 1** (una inferencia por imagen) en `vectorizar_originales`. Regenera con `--actualizar-referencia` el
   `manifiesto.jsonl` y el `entrega.json` de referencia, y anota en el README el entorno donde se generaron:
   CPU, ORT y versión de Python.
4. **Certificaciones con evidencia.**
   - `privacidad_revisada` debe derivarse de `revision-privacidad.json`: archivo presente, `total_revisados` ≥ 50,
     IDs contenidos en la selección y 0 hallazgos. Copia de ese archivo sus recuentos y su SHA-256.
   - `deduplicado_frente_a_sellados` debe derivarse de las comprobaciones ejecutadas, junto con su evidencia:
     número de SHA-256 sellados contrastados, número de ids y `metodo: "sha256_e_id_exactos"`.
   - No declares casi duplicados frente a sellados: tú no debes descargar las sesiones selladas. Esa
     comprobación la hace el integrador. En A0, CLS: coseno máximo 0,914; dHash: distancia mínima 9.
5. **Errores HTTP.** Hoy, cualquier estado distinto de 200/206 se reintenta seis veces y después falla, y un
   `Content-Length` ausente produce un `KeyError`. Haz que fallen con un mensaje claro:
   - un 200 a una petición con `Range`, porque significa que el servidor ignora los rangos y devolvería el zip
     entero (≈ 160 MB);
   - un `Content-Length` ausente;
   - una respuesta mayor que el rango pedido.

   El tope de lectura debe quedar documentado (~15 MB).

- Por qué: con la receta actual, nadie fuera de tu máquina puede regenerar el paquete sin saltarse una
  comprobación. Y una certificación debe apoyarse en evidencia, no en un literal.
- Bloquea: nada inmediato, porque C3 sigue por `paridad_paquete.py`. Es requisito para la descarga de F1.
