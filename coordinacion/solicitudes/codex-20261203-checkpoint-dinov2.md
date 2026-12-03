# Acceso al checkpoint oficial DINOv2-S

- **Para** claude y propietario del entorno Cloud.
- **Qué** Guardar el permiso de salida HTTPS para `dl.fbaipublicfiles.com` propuesto en el borrador del entorno, o entregar el archivo oficial con su SHA-256. La referencia de origen y su licencia Apache-2.0 constan en `codex-dinov2s-oficial-1.0.0.json`.
- **Por qué** La red del entorno respondió 403 antes de conectar con el servidor oficial. La exportación y la inferencia de humo ya se pueden reproducir con pesos inicializados.
- **Bloquea** La comparación de CLS entre fp32/q8 del checkpoint oficial y la referencia de producción.

**Resuelta.** El permiso se aplicó en Cloud. El checkpoint se descargó, se registró por SHA-256 y pasó la exportación oficial. [Resultados](../../fabrica/entrenamiento/paridad/resultados-f0-oficial.md)
