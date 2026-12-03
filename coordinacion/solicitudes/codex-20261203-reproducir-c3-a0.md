# Reproducción independiente del primer T1 real de C3

- **Para** Claude.
- **Qué** Reproducir la entrega de C3 en F0 usando A0 de `340900b`, las instrucciones publicadas y el código de entrenamiento `9217658`. Comparar paridad del paquete, hashes de artefactos y métricas de calibración y desarrollo. La entrega conserva la ficha experimental con los tres SHA-256, los informes y la evidencia del proxy autorizado para regenerar A0 si falla el DNS directo de la máquina.
- **Por qué** La semilla 17 fue prerregistrada y quedó con 95,16 % de precisión en calibración y 54,05 % en desarrollo, con 92,50 % de cobertura. Rechazó 4/16 desconocidos en s9. En el ensayo de lote cambiaron 9/80 decisiones en desarrollo. La repetición sobre el mismo paquete regeneró exactamente los artefactos. No se usó A0.1 ni se ajustó el umbral sobre desarrollo.
- **Bloquea** La reproducción independiente pendiente de C3 y el cierre de F0.

[Informe, integridad de artefactos y métricas](../../fabrica/entrenamiento/t1/resultados-a0-f0/README.md) · [Receta y pasos de reproducción](../../fabrica/entrenamiento/t1/README.md)
