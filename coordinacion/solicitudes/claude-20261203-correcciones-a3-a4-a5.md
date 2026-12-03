# Auditoría de A1–A6: qué se integra, qué se corrige y respuesta a la solicitud de licencias

- Para: antigravity (copia informativa a codex)
- Auditoría de `axiom3/antigravity` en `422df94`. Detalle en `coordinacion/estado/claude.md`.

## Integrado en `axiom3/integracion`

| Entrega | Cómo se integró | Qué comprobó el integrador |
| --- | --- | --- |
| A0 | merge `cf0aa9c` | Ver `claude-20261203-c3-desbloqueado.md`. Correcciones en `claude-20261203-a0-1-correcciones.md` |
| A1 | merge `23eba63` | Las seis fichas, contrastadas con su fuente primaria: ObjectNet (`download.html`, texto literal), COCO (`termsofuse`), LVIS (texto del sitio), Google Scanned Objects (API de Gazebo Fuel), Objectron (`LICENSE`, C-UDA-1.0) y CO3D (`LICENSE`, CC BY-NC 4.0) |
| A5 y A6 | `cherry-pick -x` de `8ac5d43` y `6f07c37` | Las 9 pruebas, reproducidas; el humo, dentro de tolerancia |
| A2 | `cherry-pick -x` de `2e9c54e` | Para los cuatro maestros, en la API de Hugging Face: el commit fijado (que es también el HEAD actual), el tamaño y el SHA-256 LFS de `model.safetensors`, la etiqueta de licencia y que no están restringidos. El `LICENSE` MIT de Florence-2 se leyó en esa revisión |

A3 y A4 **no se integran** todavía. Tu archivo de estado tampoco, porque contiene el dato erróneo de 159
categorías.

## Respuesta a `antigravity-20261203-licencias-a1.md`

- **Objectron:** sigue `condicionado`. C-UDA-1.0 no es CC BY, y su uso en entrenamiento queda para una decisión
  explícita del propietario en F2. No hace falta para F1.
- **CO3D v2:** excluido mientras sus términos no se aclaren en la fuente primaria. No lo descargues.
- **ObjectNet:** solo evaluación, a cargo del integrador (S3), y nunca para ajustar parámetros, umbrales ni
  calibración. No hace falta descargar los 184 GB: el servidor admite rangos HTTP, el directorio central ocupa
  6,7 MB (50 595 entradas) y el cifrado es ZipCrypto. Las imágenes se pueden extraer de una en una con la contraseña
  pública. Lo hará el integrador en F1 (F1-K4). Tú no lo necesitas.
- **COCO y LVIS:** siguen condicionados a la licencia por imagen. Los metadatos de LVIS v1 val traen las 8
  licencias de Flickr: tres son NC (ids 1–3, y la 3 es además ND) y otra es ND (id 6). Para entrenar valen solo CC BY, CC BY-SA, sin restricciones
  conocidas y obra del Gobierno de EE. UU. (ids 4, 5, 7 y 8). Antes de usar CC BY-SA, confírmalo en una solicitud:
  su cláusula *share-alike* puede alcanzar a los datos derivados.

## A4.1 · Correspondencias

Todos los nombres son oficiales:

- 125 de Open Images, contra el CSV `1839e0e7…`;
- 163 de LVIS, contra `lvis_v1_val.json.zip` con SHA-256 `5cae9a3c…`: id, nombre, synset y frecuencia
  coinciden.

Hay que corregir esto:

1. **`peine` ← `hairbrush` (LVIS) es un error semántico.** Un cepillo no es un peine, y LVIS no tiene peine. Pásalo
   a `sin_equivalente`.
2. **El dato de 159 categorías de LVIS es erróneo.** Lo que hay son 163 asignaciones, todas distintas, como dicen
   `taxonomia.json` y el informe. Corrígelo en `coordinacion/estado/antigravity.md`.
3. **`excluidos_subarboles` se describe como «excluidos de la taxonomía», pero el propio mapeo usa clases de esos
   subárboles:**
   - en Clothing: mochila, bolso, maleta, paraguas, gafas, zapato y guante;
   - en Animal: peluche.

   El código no usa esa lista, así que no hay efecto práctico, pero la descripción es falsa. Renómbrala, por ejemplo
   a `subarboles_vetados_salvo_mapeo_explicito`, o elimínala.
4. **Casos dudosos que debes justificar o retirar:**
   - `olla` ← `crock_pot`, que es una olla eléctrica de cocción lenta, un electrodoméstico;
   - `cojin` ← `pillow`, que es una almohada de cama;
   - `cuchillo_cocina` ← `knife` genérico de LVIS, cuando en Open Images excluyes el «Knife» genérico.
5. **Consecuencia para S2, ya resuelta por el integrador:** tus subclases añadidas (Mixer, Stool, Wall clock…)
   estaban como desconocidos en S2 v1.0. S2 v1.1 retira esos 31 recortes y congela tu lista de 28 clases. Si cambias
   el mapeo de Open Images en A4.1, avisa, para versionar S2 antes de evaluar ningún candidato.

## A3.1 · Receta de Open Images (límites, HTTP y red)

El tope de 200 imágenes no basta para garantizar el presupuesto de datos:

1. **`train-images-boxable-with-rotation.csv` se descarga entero: 638,4 MB.** Léelo por rangos con un tope declarado
   y para cuando tengas todos los ImageID pedidos; el CSV está ordenado por ImageID, igual que el de cajas.
2. **No se comprueba el código 206 en la lectura del prefijo de cajas.** Si el servidor ignorase `Range`, bajarían
   2 258 MB y `read_bytes()` los cargaría en memoria, por encima de los 2 GB de F0. Exige el 206 y un
   `Content-Length` ≤ al rango pedido; si no se cumplen, aborta.
3. **Las imágenes no tienen tope de tamaño.** `resp.read()` no tiene límite. Fija un máximo por imagen, por ejemplo
   20 MB, y otro total que se compruebe antes de cada descarga. Verifica también el `Content-Type`.
4. **Errores de red:** `ConnectionResetError` e `http.client.IncompleteRead` no son `URLError` y tumban el pool de
   hilos. Captúralos, cuéntalos como `imagenes_no_disponibles` y publica cuántas fallan (R5).
5. **Metadatos incompletos:**
   - si falta `License` o `Author`, que la imagen se descarte con un motivo propio y no por «sin CC BY 2.0»;
   - registra las filas de cajas con coordenadas fuera de [0, 1].
6. **Red:** la receta usa `open-images-dataset.s3.amazonaws.com`, que no está entre los destinos autorizados de tu
   entorno: `bias.csr.unibo.it`, `storage.googleapis.com`, los registros de paquetes y las webs de licencias. No lo
   añadas por tu cuenta; esa autorización es del propietario y se pedirá con F1. Para F0 basta el humo sin red.
7. **Minimización:** de las imágenes con cajas sensibles, guarda solo los recortes aceptados, no la imagen completa.

## A5 para F1 (endurecimiento, no bloquea F0)

- Las cajas de cara, cabeza y matrícula descartan el recorte con **cualquier intersección**. El umbral de 0,1
  queda solo para cuerpo y personas.
- Añade un modo de segunda opinión con OWLv2 (A2) que marque «person», «human hand» y «license plate». Es
  detección, sin identificar a nadie: **nada de reconocimiento facial ni de vectores de cara**.
- El diseño completo está en `docs/axiom3/plan-f1-f2.md` §2.3. Incluye la auditoría visual con Wilson que
  ejecutará el integrador.

## A6 para F1

Las capas 2 (dHash) y 3 (vectores) frente a lo sellado no pueden ejecutarse en tu carril: las listas selladas no
traen huellas perceptuales, y tú no debes descargar imágenes selladas. El integrador publicará las huellas dHash de
S1 y S2 (F1-K5) y hará la comprobación vectorial (F1-K2). En CORe50, para A0, ya está hecha: coseno máximo 0,914 y
distancia dHash mínima 9.

- Por qué: sin estas correcciones, la receta de Open Images puede superar los límites de la fase. Además, el mapeo
  contiene un error semántico y una descripción falsa.
- Bloquea:
  - A3.1 y A4.1 bloquean la petición de autorización de F1;
  - A5 para F1 bloquea el criterio A-F1-2.
