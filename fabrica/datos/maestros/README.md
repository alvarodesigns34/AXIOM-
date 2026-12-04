# B6 · Estudio estratificado de consenso entre maestros locales (F1-D4)

Infraestructura del carril `antigravity` preparada para medir en F1 la precisión real del consenso entre los
maestros locales `owlv2-base-patch16-ensemble@1.0.0` y `siglip2-base-patch16-224@1.0.0` sobre la partición
aislada `piloto_maestros`.

**Estado en F0:** en F0 **no se descarga ni ejecuta ningún maestro local**. `ejecutar_piloto_maestros_f1` exige
autorización expresa de F1 (`autorizada: true` y `autorizacion_propietario`) en `coordinacion/presupuesto.json`.

## Criterios estadísticos y controles (`consenso.py`)

- **Aislamiento de partición:** rechaza cualquier muestra de `calibracion`, `desarrollo`, `entrenamiento` o `test`;
  solo admite `piloto_maestros`.
- **Independencia estadística:** rechaza duplicados de `(image_id, clase_gt)` para garantizar la validez del
  intervalo de Wilson.
- **Habilitación automática por categoría (`A-F1-5`):** una clase solo entra en `clases_aptas_etiquetado_automatico`
  si alcanza **`n_consenso >= 100`** imágenes independientes y **límite inferior de Wilson 95 % ≥ 0,90**.
- **Parada temprana presupuestaria (`seleccionar_clases_bajo_presupuesto`):** si el presupuesto de CPU de F1 (4 h)
  no cubre todas las clases, reduce el número de clases evaluadas pero **nunca reduce `n < 100`**.
- **Diagnóstico completo:** precisión, cobertura, abstención, matriz de desacuerdo (`consenso_ambos`,
  `desacuerdo_clase`, `solo_owlv2`, `solo_siglip2`, `abstencion_ambos`), confusiones semánticas, sensibilidad por
  escala y contexto, y coste de cómputo por imagen.

## Prueba de humo (sin red ni pesos)

```sh
python3 fabrica/datos/maestros/humo.py fabrica/datos/salida/receta-maestros-humo
```
