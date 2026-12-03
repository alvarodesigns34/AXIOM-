# A4 · Informe de correspondencias con la taxonomía 1.0.0

Generado el 2026-12-03 a partir de las listas oficiales completas (nunca de memoria):

- **Open Images V7** (`fabrica/datos/openimages-v7/taxonomia.json`): 601 clases oficiales con cajas (`oidv7-class-descriptions-boxable.csv`, SHA-256 `1839e0e7…`).
- **LVIS v1.0** (`fabrica/datos/lvis-v1/taxonomia.json`): 1203 categorías oficiales (`lvis_v1_val.json.zip`, SHA-256 `5cae9a3c…`).

## Resumen de cobertura sobre las 121 clases activas

| Conjunto | Clases activas cubiertas | Clases sin equivalente | Categorías de origen asignadas |
| --- | ---: | ---: | ---: |
| Open Images V7 (entrenamiento) | 97 / 121 | 24 | 125 |
| LVIS v1.0 | 114 / 121 | 7 | 163 |
| Unión (OI V7 ∪ LVIS v1) | 117 / 121 | 4 | — |

## Clases de la taxonomía sin equivalente en Open Images V7 ni en LVIS v1

| Id | Español | Inglés | Grupo | Alternativa disponible |
| --- | --- | --- | --- | --- |
| `adaptador_enchufe` | adaptador de enchufe | plug adapter | `energia_iluminacion` | CORe50 (`plug adapters`) + maestros locales en F1 |
| `regleta` | regleta | power strip | `energia_iluminacion` | Consenso de maestros locales (F1) / Google Scanned Objects (renders 3D) |
| `cargador` | cargador | phone charger | `energia_iluminacion` | Consenso de maestros locales (F1) / Google Scanned Objects (renders 3D) |
| `cable` | cable | cable | `energia_iluminacion` | Consenso de maestros locales (F1) / Google Scanned Objects (renders 3D) |

## Clases sin equivalente en Open Images V7 (24 clases)

| Id | Español | Inglés | ¿En LVIS v1? | ¿En COCO/CORe50? | Observación |
| --- | --- | --- | --- | --- | --- |
| `vaso` | vaso | drinking glass | `glass_(drink_container)` | No | Sin clase boxable oficial en OI V7. |
| `olla` | olla | cooking pot | `pot`, `saucepan`, `crock_pot` | No | No existe clase oficial de olla/cazuela en las 601 clases con caja de OI V7. |
| `aspiradora` | aspiradora | vacuum cleaner | `vacuum_cleaner` | No | Sin clase boxable oficial en OI V7. |
| `plancha` | plancha | clothes iron | `iron_(for_clothing)` | No | Solo existe plancha de gofres, no plancha de ropa. |
| `altavoz` | altavoz | loudspeaker | `speaker_(stero_equipment)` | No | Sin clase boxable oficial en OI V7. |
| `cuaderno` | cuaderno | notebook | `notebook`, `notepad` | No | Sin clase boxable oficial en OI V7. |
| `lapiz` | lápiz | pencil | `pencil` | No | Solo existen estuche y sacapuntas, no el lápiz en sí. |
| `rotulador` | rotulador | marker pen | `marker` | CORe50:`markers` | Sin clase boxable oficial en OI V7. |
| `cesta` | cesta | basket | `basket` | No | Solo cubre cestas de picnic, demasiado estrecho para cesta doméstica general. |
| `escoba` | escoba | broom | `broom` | No | Sin clase boxable oficial en OI V7. |
| `peine` | peine | comb | `hairbrush` | No | Sin clase boxable oficial en OI V7. |
| `jabon` | jabón | soap | `soap` | No | Etiqueta el dispensador, no la pastilla de jabón ni el jabón en general. |
| `alicates` | alicates | pliers | `pliers` | No | Sin clase boxable oficial en OI V7. |
| `cinta_metrica` | cinta métrica | tape measure | `tape_measure` | No | Sin clase boxable oficial en OI V7. |
| `bloques_juguete` | bloques de construcción | toy building blocks | `Lego` | No | Sin clase boxable oficial en OI V7. |
| `llaves` | llaves | keys | `key` | No | Sin clase boxable oficial en OI V7. |
| `cartera` | cartera | wallet | `wallet` | No | Sin clase boxable oficial en OI V7. |
| `gorra` | gorra | cap | `baseball_cap`, `cap_(headwear)` | No | Hat es demasiado amplio (incluye sombreros); no existe clase específica de gorra con visera. |
| `tarro` | tarro | jar | `jar` | No | Sin clase boxable oficial en OI V7. |
| `pila` | pila | battery | `battery` | No | Sin clase boxable oficial en OI V7. |
| `adaptador_enchufe` | adaptador de enchufe | plug adapter | No | CORe50:`plug adapters` | Mezcla tomas de pared, enchufes, adaptadores y regletas. |
| `regleta` | regleta | power strip | No | No | Mezcla tomas de pared, enchufes, adaptadores y regletas. |
| `cargador` | cargador | phone charger | No | No | Sin clase boxable oficial en OI V7. |
| `cable` | cable | cable | No | No | Sin clase boxable oficial en OI V7. |

## Clases sin equivalente en LVIS v1.0 (7 clases)

| Id | Español | Inglés | ¿En Open Images V7? | Observación |
| --- | --- | --- | --- | --- |
| `perrito_caliente` | perrito caliente | hot dog | `Hot dog` | Solo existe salchicha general, no perrito caliente. |
| `tableta` | tableta | tablet computer | `Tablet computer` | Sin categoría oficial equivalente en las 1203 de LVIS v1.0. |
| `planta` | planta en maceta | potted plant | `Houseplant` | Designan la maceta/jardinera, no la planta doméstica. |
| `adaptador_enchufe` | adaptador de enchufe | plug adapter | No | Solo existe enchufe de pared, no adaptador. |
| `regleta` | regleta | power strip | No | Sin categoría oficial equivalente en las 1203 de LVIS v1.0. |
| `cargador` | cargador | phone charger | No | Sin categoría oficial equivalente en las 1203 de LVIS v1.0. |
| `cable` | cable | cable | No | Sin categoría oficial equivalente en las 1203 de LVIS v1.0. |

## Diferencias clave respecto al mapeo S2 del evaluador (Open Images V7)

- Se añade **`frisbi` → `Flying disc`**, presente en el CSV oficial de 601 clases y ausente en el mapeo S2.
- Se incorporan subclases oficiales limpias para enriquecer el entrenamiento en F1/F2 (`Mixing bowl`, `Saucer`, `Wok`, `Pitcher (Container)`, `Mixer`, `Ceiling fan`, `Alarm clock`, `Digital clock`, `Wall clock`, `Stool`, `Coffee table`, `Desk`, `Kitchen & dining room table`, `Bookcase`, `Tennis ball`/`Football`/`Golf ball`/`Cricket ball`/`Rugby ball`/`Volleyball (Ball)`, `Table tennis racket`/`Racket`, `Briefcase`, `Sunglasses`, `Boot`/`Sandal`/`High heels`).
- Se mantienen excluidas por ambigüedad `Hat`, `Soap dispenser`, `Picnic basket`, `Power plugs and sockets` y `Knife` genérico (solo se usa `Kitchen knife`).
