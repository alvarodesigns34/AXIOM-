"""Particiones de F1 v2: reparto por autor de Open Images V7 train y validation (prerregistrado el 2026-12-04).

Referencia común para antigravity (F1-D1, F1-D4), codex (lectura del paquete) y el evaluador (auditoría K3).
Contrato legible: `coordinacion/contratos/particiones-f1.json`. Motivo y diseño: plan §2.6.

Reglas, fijadas antes de descargar ninguna imagen de train o validation y sin ningún resultado de modelos (solo
con los recuentos de disponibilidad de metadatos de antigravity-20261204-disponibilidad-validation-f1.md):

1. **Unidad de independencia: el autor.** `clave_autor` = AuthorProfileURL normalizada, o «imagen:<ImageID>» si
   no hay autor. Todo el autor cae en **una sola** cubeta, sea cual sea su partición de origen (train o
   validation), así que ningún autor aparece en dos roles.
2. **Cubeta** = entero de los 8 primeros bytes de sha256(SAL + «|» + resumen) módulo 1000, con resumen =
   sha256(clave). El paquete lleva el resumen como `grupo`, así que el auditor recalcula la cubeta sin ver la URL
   del autor:
   - 0–699: entrenamiento (solo imágenes de train);
   - 700–799: calibración;
   - 800–899: desarrollo;
   - 900–999: piloto de maestros.
   Las imágenes de validation en cubetas de entrenamiento no se usan («sin_uso»): el entrenamiento sale de train.
3. **Autores de S2 excluidos de todo F1** (`autores_s2.json`, SHA-256 de sus claves): S2 mide la generalización a
   autores nuevos. S2 no cambia.
4. **Etiquetas humanas en evaluación.** Calibración, desarrollo y piloto solo admiten cajas `Source == xclick`
   (dibujadas por personas). Entrenamiento admite también `activemil` (asistida y verificada), registrada en
   `origen_etiqueta`. En todos los roles: `IsGroupOf == 0` e `IsDepiction == 0`.
5. **Topes por clase y autor**: ver `LIMITES`. En los roles de evaluación, como mucho una instancia por autor y
   clase: así cada unidad es independiente y Wilson es válido (además, T1 v2 usa el mínimo con el bootstrap por
   autor).
6. **Selección determinista** dentro de cada (rol, clase): orden por sha256(SAL + «|orden|» + ImageID), aplicando
   los topes de forma voraz.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

VERSION = '2.0'
SAL = 'axiom3-f1-particiones-v2'
ROLES = (('entrenamiento', 0, 700), ('calibracion', 700, 800), ('desarrollo', 800, 900), ('piloto_maestros', 900, 1000))
ROLES_EVALUACION = ('calibracion', 'desarrollo', 'piloto_maestros')
LIMITES = {
    'entrenamiento': {'por_clase': 300, 'por_autor_y_clase': 3},
    'calibracion': {'por_clase': 150, 'por_autor_y_clase': 1},
    'desarrollo': {'por_clase': 60, 'minimo_por_clase': 30, 'por_autor_y_clase': 1},
    'piloto_maestros': {'por_clase': 100, 'por_autor_y_clase': 1},
}
AQUI = Path(__file__).resolve().parent
AUTORES_S2 = AQUI / 'autores_s2.json'


def clave_autor(image_id: str, author_profile_url: str | None) -> str:
    u = (author_profile_url or '').strip()
    if not u:
        return f'imagen:{image_id.strip().lower()}'
    u = u.lower()
    if u.startswith('http://'):
        u = 'https://' + u[len('http://'):]
    return u.rstrip('/')


def resumen(clave: str) -> str:
    return hashlib.sha256(clave.encode('utf-8')).hexdigest()


def cubeta_de_resumen(resumen_autor: str) -> int:
    return int.from_bytes(hashlib.sha256(f'{SAL}|{resumen_autor}'.encode('utf-8')).digest()[:8], 'big') % 1000


def cubeta(clave: str) -> int:
    return cubeta_de_resumen(resumen(clave))


def rol_de_cubeta(b: int, subset: str) -> str:
    nombre = next(n for n, a, z in ROLES if a <= b < z)
    return 'sin_uso' if nombre == 'entrenamiento' and subset != 'train' else nombre


def rol(clave: str, subset: str, excluidos: set[str] | None = None) -> str:
    """Rol de una imagen: uno de ROLES, «sin_uso» o «excluida_autor_s2». subset: «train» o «validation»."""
    if subset not in ('train', 'validation'):
        raise ValueError(f'subset no admitido en F1: {subset!r} (test es S2 y nunca se usa)')
    if excluidos is None:
        excluidos = autores_s2()
    if resumen(clave) in excluidos:
        return 'excluida_autor_s2'
    return rol_de_cubeta(cubeta(clave), subset)


def admite_caja(fila: dict, rol_: str) -> bool:
    """Fila del CSV oficial de cajas (Source, IsGroupOf, IsDepiction)."""
    if str(fila.get('IsGroupOf')) != '0' or str(fila.get('IsDepiction')) != '0':
        return False
    fuente = fila.get('Source')
    if rol_ in ROLES_EVALUACION:
        return fuente == 'xclick'
    return fuente in ('xclick', 'activemil')


def orden(image_id: str) -> str:
    return hashlib.sha256(f'{SAL}|orden|{image_id}'.encode('utf-8')).hexdigest()


def seleccionar(candidatos: list[dict], rol_: str) -> list[dict]:
    """Candidatos de un mismo rol y clase, con «imagen» y «clave_autor». Devuelve la selección determinista: una
    instancia por imagen y clase, los topes por autor y clase y el tope por clase."""
    lim = LIMITES[rol_]
    por_autor: dict[str, int] = {}
    vistas: set[str] = set()
    out = []
    for c in sorted(candidatos, key=lambda c: (orden(c['imagen']), c.get('caja_id', ''))):
        if len(out) >= lim['por_clase']:
            break
        if c['imagen'] in vistas or por_autor.get(c['clave_autor'], 0) >= lim['por_autor_y_clase']:
            continue
        vistas.add(c['imagen'])
        por_autor[c['clave_autor']] = por_autor.get(c['clave_autor'], 0) + 1
        out.append(c)
    return out


def autores_s2(ruta: Path = AUTORES_S2) -> set[str]:
    return set(json.loads(ruta.read_text(encoding='utf-8'))['autores_sha256'])
