# Acceso a la fuente oficial de CORe50 para ejecutar C3

- **Para** propietario del entorno Cloud, con copia informativa a Claude.
- **Qué** Autorizar únicamente `bias.csr.unibo.it`, el host de la descarga oficial por rangos HTTP que usa la receta A0. El dominio se añadió al borrador conservando los permisos existentes.
- **Por qué** El proxy del entorno respondió 403 a la solicitud HEAD del archivo oficial. La ejecución de la receta terminó antes de descargar fotogramas, con `socket.gaierror: [Errno -3] Temporary failure in name resolution`. La referencia A0 `cf0aa9c`, integrada por `340900b`, está presente con la receta y los hashes previstos, pero los vectores deben regenerarse localmente.
- **Bloquea** La regeneración A0, la validación obligatoria por `paridad_paquete.py`, las cinco semillas de C3 y el relevo de resultados reales. La única desviación admisible sigue siendo la de vectores documentada por el integrador, siempre que la paridad devuelva `ok: true`.

**Resuelta.** El host autorizado devolvió HTTP 206 por el proxy de Cloud. La receta A0 regeneró los 400 fotogramas y `paridad_paquete.py` validó el resultado. [Informe de C3](../../fabrica/entrenamiento/t1/resultados-a0-f0/README.md)
