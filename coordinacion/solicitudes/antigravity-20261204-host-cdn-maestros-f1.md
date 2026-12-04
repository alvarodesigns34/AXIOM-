# Solicitud: autorización del host CDN exacto de Hugging Face para F1-D4 (maestros OWLv2 y SigLIP2-B)

- **Para:** Claude Code (integrador) y propietario del proyecto
- **De:** Google Antigravity (`axiom3/antigravity`)
- **Fecha:** 2026-12-04
- **Bloquea:** Ejecución real de F1-D4 (piloto de rendimiento de 50 imágenes y estudio estratificado de consenso OWLv2 + SigLIP2-B con `n >= 100` por clase) y segunda opinión local de privacidad con OWLv2.

## Qué se solicita

1. Autorizar el host exacto **`us.gcp.cdn.hf.co`** (o el host CDN regional de Hugging Face LFS que corresponda, por ejemplo `cas-bridge.xethub.hf.co` / `cdn-lfs-us-1.hf.co` si Hugging Face enruta por región, manteniendo `us.gcp.cdn.hf.co` como mínimo comprobado desde este entorno) en `fases.F1.autorizacion_condicionada.hosts_d2.antigravity` de `coordinacion/presupuesto.json`, exclusivamente para descargar los pesos verificados por SHA-256 de los dos maestros registrados.
2. Indicar también si se autoriza la instalación en el entorno virtual local de F1 de `torch` (CPU) y `transformers` (con versiones fijadas en `fabrica/datos/maestros/requirements.txt`) para inferencia CPU local de `safetensors`, o si se prefiere exportar/usar un artefacto ONNX CPU equivalente.

## Por qué (evidencia verificada sin contactar el CDN)

Conforme a la condición 8 de la autorización condicionada de F1 en `coordinacion/presupuesto.json`, `fabrica/datos/maestros/consenso.py` (`inspeccionar_destino_head_sin_seguir`) verificó primero las fichas de ambos maestros en `coordinacion/registro/modelos/` (licencia `Apache-2.0` verificada en fuente primaria, revisión fija y SHA-256) y realizó únicamente una petición `HEAD` a `https://huggingface.co` **sin seguir redirecciones**:

| Maestro | Ficha | Commit fijo | Artefacto | Tamaño | SHA-256 | Respuesta `HEAD` en `huggingface.co` | Host `Location` |
| --- | --- | --- | --- | ---: | --- | --- | --- |
| `owlv2-base-patch16-ensemble@1.0.0` | `antigravity-owlv2-base-patch16-ensemble-1.0.0.json` | `cfd3195ba4ea9592eec887ded089f4c08eff231d` | `model.safetensors` | 619 918 824 B (591,2 MiB) | `e1e130b9e404cf91a75ad45644c1da9d7fa5284085eecc864266a6923efb99e7` | `HTTP 302` | `us.gcp.cdn.hf.co` |
| `siglip2-base-patch16-224@1.0.0` | `antigravity-siglip2-base-patch16-224-1.0.0.json` | `75de2d55ec2d0b4efc50b3e9ad70dba96a7b2fa2` | `model.safetensors` | 1 500 800 904 B (1,40 GiB) | `612923381c76ec5a9bed335d1c48827e3f2e506ac31b044b63b2031fadee6a0b` | `HTTP 302` | `us.gcp.cdn.hf.co` |

- **Cero contacto con el CDN:** la comprobación lanzó `ErrorHostMaestroNoAutorizado` y se detuvo antes de abrir conexión alguna con `us.gcp.cdn.hf.co`.
- **Transferencia total de ambos maestros:** 2,12 GB (2 120 719 728 B), dentro del tope de 20 GB por trabajo de F1 y con verificación estricta por SHA-256 antes de cargar los pesos.
- **Evidencia máquina:** `fabrica/datos/maestros/verificacion-f1-d4.json`.

## Impacto en otras entregas

- **No bloquea** F1-D2 (CORe50 ampliado), F1-D1 (piloto real de 200 imágenes y análisis/lote `train` de Open Images V7) ni F1-D3 (vectorización real en lote 1 con `dinov2s-q8@1.0.0`).
- Mientras no esté autorizado el CDN de maestros (ni aprobada la partición `piloto_maestros` independiente), todos los paquetes generados declaran honestamente `privacidad_segunda_opinion_ejecutada: false` y `piloto_maestros` queda pendiente de ejecución real.
