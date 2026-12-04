# AXIOM 3.0 · Informe de F1 y propuesta de F2 (plantilla)

Estado a 2026-12-04: **F1 no está activada** y F2 no está autorizada. Este documento es una plantilla. Se completa
solo con datos de F1 auditados y no se presenta al propietario hasta cumplir la §1. El integrador no inicia F2 por
su cuenta.

## 1. Informe A-F1 (se rellena con evidencias, nunca con estimaciones)

| Criterio (plan §2.2) | Medida | Valor | Cumple | Evidencia (commit, archivo, auditoría) |
| --- | --- | --- | --- | --- |
| A-F1-1 Licencias | % de imágenes con licencia comprobada; fichas de los maestros | — | — | — |
| A-F1-2 Privacidad | Descartes por motivo; intersecciones con caras y matrículas; LS de Wilson del residuo (auditoría por modelo, §2.5.3) | — | — | — |
| A-F1-3 Sin fugas | Coincidencias por capa (exacta, dHash, vector) y compromiso de las huellas | — | — | — |
| A-F1-4 Volumen y diversidad | Clases con ≥ 200 instancias independientes en entrenamiento y ≥ 30 en desarrollo; autores efectivos por clase | — | — | — |
| A-F1-5 Etiquetado automático | Clases con LI de Wilson ≥ 0,90 y n ≥ 100 | — | — | — |
| A-F1-6 Reproducibilidad | `auditar.py` en limpio; paridad completa; ejecución en frío dentro de los topes | — | — | — |
| A-F1-7 Coste | USD, h de CPU y GB por trabajo frente a los límites | — | — | — |
| A-F1-8 Separación | Solapes de ImageID y de autor entre particiones | — | — | — |

Además se informa de:

- E1 y E5 (plan §2.5.9);
- la referencia de producción en S2, según F1-K1: solo la ejecución autorizada, registrada en el registro de
  consultas;
- las desviaciones y paradas;
- lo que **no** se pudo medir.

## 2. Hipótesis de F2 (se confirman o se retiran según A-F1)

| | Hipótesis | Qué la refutaría |
| --- | --- | --- |
| H1 | Una cabeza T1 lineal o de prototipos sobre el CLS de producción, calibrada con varias instancias por clase, alcanza el criterio T1 v2 en S2 | E3: 1-NN, k-NN y logística por debajo del criterio en el desarrollo de Open Images |
| H2 | La sobreconfianza de C3 (ECE 0,267) se debe a calibrar con una instancia por clase | E2 y E4 no bajan el ECE de forma apreciable con varias instancias |
| H3 | Una proyección residual (T2, escalón 1) mejora la separación entre instancias sin regresión en S1 | E6: el techo lineal del CLS ya separa lo que la proyección promete |
| H4 | La variación entre lotes no cambia las decisiones en la app | S4 en iPhone: cambios de decisión por encima del umbral de paridad |

## 3. Candidatos prioritarios (orden por valor y coste)

1. **T1-a:** prototipos o regresión logística sobre el CLS, en lote 1, con calibración por grupos. Solo CPU, en
   minutos. Sin riesgo para la memoria.
2. **T1-b:** igual que T1-a, más etiquetas automáticas solo de las clases que pasen A-F1-5.
3. **T2-1:** proyección residual 384 → 384. Crea un espacio nuevo, así que exige el protocolo de migración
   (`integracion.md` §5).
4. **T2-2:** cuantización estática (QDQ) del extractor actual. Elimina la dependencia del lote; crea un espacio
   nuevo.
5. **T3:** aplazado a F2b. Necesita GPU autorizada y licencias de esqueleto verificadas.

## 4. Criterios congelados

- `fabrica/evaluacion/criterios.json`: T1 v2, con el LI mínimo entre Wilson y bootstrap por grupos, fijado antes
  de evaluar nada en S2.
- G1–G10.
- Protocolo de migración (`integracion.md` §5).
- Diagnóstico sin efecto en la decisión (`t1_diagnostico.py`).
- **Una sola evaluación en S2 por candidato**, registrada.

Cualquier cambio exige subir la versión con su motivo y fecha, y **nunca** después de ver un resultado de S2.

## 5. Recursos, dependencias y riesgos (se completan con los datos de F1)

- **Recursos:** los límites de F2 de `presupuesto.json`, que el propietario puede reducir. Sin GPU salvo
  autorización expresa (D3).
- **Dependencias:**
  - A-F1 superado;
  - decisión de transporte de los vectores derivados de Open Images hacia codex (plan §2.5.7);
  - S4 en iPhone para H4.
- **Riesgos:** plan §5, más los nuevos de F1.

## 6. Propuesta única de autorización de F2 (borrador)

> Se redacta al cerrar el informe A-F1. Debe nombrar:
> - los objetivos concretos (T1 y, si procede, T2-1);
> - los trabajos y los carriles;
> - los límites de cómputo y de datos;
> - los hosts;
> - la decisión de transporte;
> - las paradas;
> - y lo que **no** autoriza (F3, F4, `main`, producción, Supabase y Cloudflare).
