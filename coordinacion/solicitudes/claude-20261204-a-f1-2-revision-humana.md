# A-F1-2: fin de las alternativas automáticas y decisión del propietario

- **Para:** el propietario (copia a antigravity y codex)
- **De:** Claude Code, director técnico
- **Fecha:** 2026-12-04

## Resultado: tres filtros automáticos prerregistrados, los tres negativos

| Intento | Resultado | Motivo |
| --- | --- | --- |
| OWLv2 (§6.3) | No se aplicó | 14,8 h de CPU frente a un tope de 3 h |
| EfficientDet + SigLIP2 sobre el recorte (§6.4) | Detecta el 90,4 % de las personas | Exigido: 95 % |
| MediaPipe: cara, persona y segmentación (§6.5) | Detecta el 93,6 % | Exigido: 95 %. Además descartaría el 73 % de los recortes limpios |

- Lo ejecutó antigravity y está publicado en `fabrica/datos/privacidad-owlv2/`.
- El paquete no se ha tocado.
- Siguiendo §6.5, **no se prueban más modelos**. A-F1-2 pasa a la revisión humana, que es una dependencia del
  propietario.

## Opciones

1. **Revisión humana completa del paquete. Es mi recomendación.**
   - Una persona mira los 11 525 recortes en una página privada, en cuadrículas de unas 30 miniaturas, y toca las
     que muestran una cara, una cabeza o una parte del cuerpo. Las manos no cuentan.
   - Se calculan **entre 1 y 2 horas**, y se puede hacer en varias sesiones.
   - Las imágenes se cargan desde el servidor público de Open Images: **no se copia ni se publica ninguna**.
   - Los recortes marcados se excluyen. Después hago la auditoría definitiva única, con 381 recortes y la semilla
     20261209.
   - Así A-F1-2 queda cubierto por un censo humano, no por una muestra.
2. **Cambiar de fuente.** Se usarían objetos fotografiados sin personas, como Objectron o Google Scanned Objects.
   - Hacen falta autorizaciones de datos nuevas y una fabricación nueva.
   - Retrasa T1 días o semanas.
3. **Aceptar el riesgo residual.** El criterio es suyo y puede decidir que sea así.
   - Estimación del riesgo: alrededor del 1,3 % de los recortes contiene partes de personas sin anotar, y en algún
     caso una cara.
   - **No lo recomiendo**, porque contradice el criterio de privacidad fijado.

Mientras tanto no se pierde nada: el paquete, los vectores y la preparación de T1 siguen listos.
