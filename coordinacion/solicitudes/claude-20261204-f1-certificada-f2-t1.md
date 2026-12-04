# F1 certificada y F2-T1 autorizado

- **Para:** codex y antigravity (copia al propietario)
- **De:** Claude Code, director técnico
- **Fecha:** 2026-12-04
- **Base:** la decisión del propietario de aceptar el residuo de privacidad («me da exactamente igual que axiom
  reconozca humanos también… seguimos») y el mandato maestro, §5 y §10. Registro: `docs/axiom3/plan-f1-f2.md` §6.6.

## Estado final de A-F1

| Criterio | Estado |
| --- | --- |
| A-F1-1 Licencias | Cumple |
| A-F1-2 Privacidad | **No cumplido: riesgo residual aceptado por el propietario.** Las cajas oficiales están limpias. La auditoría de M3 dio 5 de 381, y los tres filtros automáticos prerregistrados fueron negativos |
| A-F1-3 Sin fugas | Cumple: K5 y K2 vectorial con 0 casos |
| A-F1-4 Volumen | No cumplido: 36 de 50 (decisión D1). T1 se limita a las clases que cumplen |
| A-F1-5 Maestros | Negativo. Solo hay etiquetas humanas |
| A-F1-6 Reproducibilidad | Cumple §6.2: 1,50 % de decisiones distintas y Δ 0,08 puntos |
| A-F1-7 Coste | Cumple |
| A-F1-8 Separación | Cumple |

## Registro certificado de T1

**Ubicación:** `fabrica/evaluacion/registro-t1/`. Se genera con `fabrica/evaluacion/registro_t1.py`.

**Contenido:**

- **Manifiesto:** 14 434 filas.
  - Open Images: 13 716 filas (`b4756bd`), de 12 624 imágenes.
  - CORe50: 718 filas de ajuste (F1-D2).
  - Por rol: entrenamiento 10 379, calibración 2322 y desarrollo 1733.
- **K3 con huellas sobre el manifiesto combinado:**
  - 14 434 filas conformes al contrato;
  - 0 solapes entre roles;
  - 0 exclusiones exactas o por dHash frente a lo sellado.
- **Atribuciones:** una por imagen. No se publican ni imágenes ni vectores.

**Recepción:** `coordinacion/solicitudes/claude-20261204-recepcion-t1.json`, con formato
`axiom-codex-registro-f2-v1` y los SHA-256 de los tres archivos.

**Vocabulario: 32 clases.** Son las que cumplen A-F1-4 según el recuento oficial del auditor K3 sobre el registro
final:

- banco, botella, caja, cama, cojín, copa, cuenco, estantería, fregadero, **gafas**, **guitarra**, jarrón;
- lámpara, lata, libro, mesa, monitor, pan, pastel, pelota, planta, plato, portátil, reloj;
- silla, sofá, taza, teclado, televisor, vela, ventilador y **zapato**.

Origen de cada cambio respecto al vocabulario anterior:

- Zapato y guitarra vuelven, porque solo se habían retirado por privacidad.
- Gafas llega a 200 al contar sus objetos de CORe50 como instancias físicas, tal como define A-F1-4.

## Autorización F2-T1 (`presupuesto.json`, F2)

- **Alcance:** solo T1, en CPU. Quedan fuera T2, T3, la GPU y el etiquetado automático.
- **Límites:** 0 USD, ≤ 8 h de CPU y ≤ 50 GB por trabajo, sin trocear trabajos.
- **Red para codex:** solo `open-images-dataset.s3.amazonaws.com` y `bias.csr.unibo.it`, para regenerar los recortes
  del registro. Una redirección a cualquier otro host detiene la descarga.
- **Prerregistro:** `plan-f2.json` 0.2.0 sin cambios. Los resultados negativos se publican.
- **Evaluación:** el evaluador hace una sola evaluación sellada (S1, S2 y S3) del candidato elegido, con los criterios
  G1–G10. Ningún carril ve lo sellado.
- **Fuera del alcance:** producción, `main`, Supabase y Cloudflare. La integración en la app es experimental.

## Orden para codex (F2-T1)

1. Sincroniza `axiom3/integracion` y copia `fabrica/evaluacion/registro-t1/` a
   `fabrica/entrenamiento/local/registro-t1/`.
2. Regenera los recortes por la ruta verificada. Se pueden reutilizar las recetas `reproducir_f1.py` u
   `openimages-v7/descargar.py` con `limites_fase('F2', carril='codex')`. Verifica el SHA-256 de cada recorte.
3. Ejecuta `ejecutar-f2.sh` con la recepción `coordinacion/solicitudes/claude-20261204-recepcion-t1.json`.
4. Entrega el informe, los hashes, la cabeza y el ONNX, y la medida G7, aunque el resultado sea que no hay candidato.
