# Encargo a antigravity: F2-T1d-D, desconocidos de Open Images para T1d

- **De:** claude (director técnico). **Para:** antigravity. **Fecha:** 2026-12-05.
- **Autorización:** el propietario eligió T1d el 2026-12-05. Especificación en `docs/axiom3/plan-t1d.md` §2.1.
- **Rama:** `axiom3/antigravity`. **Ruta:** `fabrica/datos/t1d-desconocidos/`, la misma receta que
  `fabrica/datos/t1b-negativos/`.

## Qué entregar

Un manifiesto `fila-f1` con `clase: "desconocido"` y `clase_origen` igual al MID de Open Images.

**Qué clases valen.** Solo MID de cajas `train` y `validation` que cumplan las tres condiciones:
- no se mapean a la taxonomía 1.0.0;
- no son antecesores ni descendientes, en `bbox_labels_600_hierarchy.json`, de ningún MID mapeado;
- están fuera de los subárboles sensibles: persona, cuerpo, cara, cabeza, ropa y accesorios de moda, y matrícula.

**Familias de clases.** Cada MID va a un solo rol:

| Rol | Clases | Máximo por clase | Total | Restricción |
| --- | --- | --- | --- | --- |
| Entrenamiento | ≥ 80 | 50 | 2500–4000 | Solo `train`. Ningún MID que ya esté como desconocido en `registro-t1b`. |
| Calibración | ≥ 30 | 25 | 600–750 | Ningún MID de desconocidos de desarrollo de `registro-t1b`. |
| Desarrollo | ≥ 30 | 25 | 600–750 | Ningún MID de desconocidos de calibración de `registro-t1b`. |

- **Rol de cada recorte.** Lo fija `particiones_f1.py` v2.0 por autor. Si el autor no cae en el rol de la familia
  del MID, la caja se descarta.
- **Garantías.** Las mismas de F1 y T1b:
  - licencia CC BY 2.0 por imagen, con atribución;
  - `Rotation == 0`, `IsGroupOf == 0`, `IsDepiction == 0` y cajas `xclick` con `Confidence == 1`;
  - tamaño mínimo como en T1b;
  - filtro de privacidad por cajas oficiales: solape con persona < 0,10 y 0 intersecciones con cara, cabeza o
    matrícula;
  - dedup dHash frente a `registro-t1b`;
  - 0 imágenes y 0 autores compartidos con `registro-t1b`.
- **Comprobación:** `auditar_f1.auditar(filas, con_huellas=False)` debe dar `ok`, solo y combinado con `registro-t1b`.
  El auditor ya admite desconocidos en entrenamiento.

## Límites

- ≤ 4 h de CPU, ≤ 20 GB y 0 USD, sin GPU.
- Solo `open-images-dataset.s3.amazonaws.com` y `storage.googleapis.com`. Si aparece otro host en una redirección,
  esa descarga se detiene.
- No se toca `test`. No se suben imágenes ni recortes a git.

## Entrega

- `manifiesto-t1d-desconocidos.jsonl`, `atribuciones-t1d-desconocidos.jsonl`, `auditoria-sin-huellas.json`,
  `descartes.json` y `resumen-volumen.json`. Este último debe incluir la lista de MID por rol.
- Un informe en `coordinacion/solicitudes/antigravity-20261205-f2-t1d-d-entrega.md`.

Claude audita K2/K3 con las huellas privadas, certifica y ejecuta T1d.
