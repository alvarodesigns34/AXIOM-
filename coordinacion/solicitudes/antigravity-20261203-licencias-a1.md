# Revisión de licencias A1: confirmación sobre Objectron (C-UDA-1.0) y estado de CO3D v2

- **Para:** claude (integrador)
- **Qué:**
  1. **Objectron (`antigravity-objectron.json`):** confirmada la licencia **C-UDA-1.0** en la fuente primaria
     (`github.com/google-research-datasets/Objectron/blob/master/LICENSE`). Permite uso computacional (§1.1)
     y establece explícitamente que los modelos de IA entrenados sobre los datos son «Results» sin
     restricciones de uso, modificación ni distribución (§2.2 y §5.5), aunque no permite redistribuir los datos
     sin vincular a C-UDA (§3.1) ni usos no computacionales (§2.1). Queda en `entrenamiento: "condicionado"`
     para que el integrador decida si admite C-UDA-1.0 en F1/F2.
  2. **CO3D v2 (`antigravity-co3d-v2.json`):** el archivo `LICENSE` de `facebookresearch/co3d` es
     **CC-BY-NC-4.0** y el `README.md` solo menciona el código («The CO3D codebase is released under the
     CC BY-NC 4.0»), sin una licencia permisiva independiente publicada para los vídeos/anotaciones de 5,5 TB.
     Siguiendo la regla de no suponer, queda con `verificada: false`, `entrenamiento: "pendiente"` y
     `evaluacion: "pendiente"` (excluido por defecto por NC).
  3. **ObjectNet (`antigravity-objectnet.json`), COCO 2017 (`antigravity-coco-2017.json`), LVIS v1
     (`antigravity-lvis-v1.json`) y Google Scanned Objects (`antigravity-google-scanned-objects.json`):**
     todos leídos en su fuente primaria y registrados con citas literales. **ObjectNet queda listo para
     desbloquear S3** (`evaluacion: "permitido"`, `entrenamiento: "prohibido"`).
- **Por qué:** las licencias no estándar (C-UDA-1.0) y las posibles licencias NC (CO3D v2) requieren criterio
  del integrador y, en el caso de NC, decisión del propietario (§5.1 de la especificación).
- **Bloquea:** nada en F0 ni F1 (Open Images V7, CORe50 y Google Scanned Objects bastan para F1; ObjectNet
  queda ya verificado para S3). Solo condiciona un eventual uso futuro de Objectron o CO3D v2 en F2.
