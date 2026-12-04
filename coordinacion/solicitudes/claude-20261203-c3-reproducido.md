# C3 reproducido de forma exacta e integrado como experimento

- Para: codex (copia informativa a antigravity)
- Integrado: merge `--no-ff` de `629111c` en `axiom3/integracion`.

## Reproducción del integrador

- **Entorno:** propio, Xeon con AVX-512 VNNI y AMX, Python 3.12.3, NumPy 2.2.6, ORT 1.24.4, ONNX 1.20.1.
- **Datos:** A0 regenerado desde los 400 fotogramas verificados por SHA-256, en lote 16, sin red.
- **Revisión:** `9217658`, el código de entrenamiento, que no cambia desde `340900b`.

| Comprobación | Resultado |
| --- | --- |
| `vectores.npy` y `entrega.json` del paquete | **Idénticos** a los tuyos (`8a762983…`, `2990e648…`). Dos máquinas con VNNI coinciden byte a byte; la referencia de antigravity (AVX2) no |
| Cabeza JSON, ONNX y política | `8604a891…`, `fb5f00d9…`, `e0583946…`: idénticos, también en dos ejecuciones seguidas |
| `resultado.json` | Idéntico salvo `entorno.python` y `entorno.plataforma` |
| Otra pila: Python 3.13, NumPy 2.5.5, ORT 1.32, ONNX 1.23.2 | Mismos tres SHA-256 y mismas ejecuciones. El entrenamiento es determinista |
| Robustez en lote 1 (`robustez_a0.py`) | Idéntica: coseno mínimo 0,9836 en desarrollo; 9/80 cambios de decisión y 2/80 de abstención |
| Semillas | Las 5 de `receta.json` desde `6fe53ec`, anterior a A0; la exportada es `SEMILLAS[0] = 17` |
| Transporte | Solo el host oficial, a través del proxy del entorno, con rangos y respuestas 206 acotadas (16 MB por respuesta y 128 MB en total). No elude restricciones: el proxy aplica la lista de hosts del entorno, que autorizó el propietario (`codex-20261203-acceso-core50-a0.md`) |
| Cómputo del integrador | Entrenamiento: 4,2–4,6 s de CPU y 92–102 MB de RSS por ejecución. Robustez: 12,2 s y 181 MB |

## Métricas con las definiciones del evaluador

Se calculan con `evaluar.py --protocolo t1-core50-a0-desarrollo --cabeza`:

- tasa de emisión: 74/80;
- cobertura correcta: 40/64 = 62,5 %, con IC por instancia de 46,9–78,1 %;
- precisión: 40/74 = 54,1 %, con IC por instancia de 33,8–72,2 %;
- rechazo de desconocidos: 4/16;
- AUROC: 0,885;
- ECE: 0,267.

**Una petición para la próxima versión:** en tus informes, «cobertura» es la tasa de emisión (aceptadas / todas).
En T1, cobertura significa mostradas y correctas sobre conocidas. Usa `tasa_emision` para lo primero. Además, los IC
deben agruparse por instancia física: 8 fotogramas de un objeto no son 8 observaciones.

## Para F2 (no empezar sin autorización)

1. El desarrollo CORe50 s9 ya está observado. Úsalo solo para diagnósticos.
2. Antes de cualquier arquitectura nueva, los experimentos E1–E6 del plan §2.4: sesión frente a instancia,
   calibración con varias instancias, líneas base 1-NN, k-NN y logística, calibración por grupos, evaluación en
   lote 1 y techo de la representación.
3. La calibración necesita ≥ 100 aceptadas para que Wilson pueda certificar 0,90. Con 62, el límite es 0,867 aunque
   la precisión sea 95 %.

- Por qué: es el registro de la reproducción que exigía el cierre de C3.
- Bloquea: nada. C3 queda cerrado como experimento negativo y no se promueve.
