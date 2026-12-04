"""Conversión de referencia a filas `axiom3/fila-f1/1` (coordinacion/contratos/fila-f1.schema.json).

La usan antigravity, para reconstruir sus manifiestos, y codex, para entender exactamente qué recibe. El evaluador
audita el resultado con `fabrica/evaluacion/auditar_f1.py`. Sin red y sin dependencias.

- `desde_openimages(...)`: una caja de Open Images con su recorte PNG sin ICC. Devuelve `(fila, None)` o
  `(None, motivo)` si no es admisible (rol fuera de F1, autor de S2, caja no humana en evaluación, grupo o dibujo…).
- `desde_core50(...)`: un fotograma permitido de CORe50 con su rol por sesión y el uso (ajuste o panel diagnóstico).
- `atribucion(...)`: la línea del archivo de atribuciones CC BY que acompaña a cada paquete. Las URL de autor van
  ahí, nunca en las filas (la fila solo lleva el resumen del autor).
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import particiones_f1 as part  # noqa: E402

LICENCIA_OI = 'https://creativecommons.org/licenses/by/2.0/'
CORE50_ROL = {1: 'entrenamiento', 2: 'entrenamiento', 4: 'entrenamiento', 5: 'entrenamiento', 6: 'entrenamiento',
              8: 'calibracion', 9: 'desarrollo'}
ORIGEN = {'xclick': 'humana-xclick', 'activemil': 'humana-activemil'}


def caja_oi(xmin: float, xmax: float, ymin: float, ymax: float) -> list[float]:
    """Orden del contrato: [XMin, XMax, YMin, YMax] (el del CSV oficial)."""
    return [round(float(v), 6) for v in (xmin, xmax, ymin, ymax)]


def caja_desde_xywh(caja: list[float]) -> list[float]:
    """De [x, y, ancho, alto] (formato interno de la fábrica) a [XMin, XMax, YMin, YMax]."""
    x, y, w, h = caja
    return caja_oi(x, x + w, y, y + h)


def desde_openimages(*, image_id: str, n_caja: int, subset: str, author_profile_url: str, clase: str,
                     label_name: str, caja: list[float], csv: dict, sha256_png: str, dhash_original: str,
                     solape_persona: float, segunda_opinion: dict | None = None, excluidos: set[str] | None = None,
                     sha256_original: str | None = None) -> tuple[dict | None, str | None]:
    """csv: la fila oficial de la caja con Source, IsGroupOf, IsDepiction y Confidence."""
    if not author_profile_url:
        return None, 'sin_autor'
    clave = part.clave_autor(image_id, author_profile_url)
    rol = part.rol(clave, subset, excluidos)
    if rol not in part.LIMITES:
        return None, rol                                   # sin_uso o excluida_autor_s2
    if str(csv.get('Confidence', '1')) != '1' or not part.admite_caja(csv, rol):
        return None, 'caja_no_admitida_en_rol'
    if not 0 <= solape_persona < 0.1:
        return None, 'privacidad'
    resumen = part.resumen(clave)
    img = image_id.lower()
    f = {
        'conjunto': 'openimages-v7', 'id': f'{img}#{n_caja}', 'fuente': f'openimages-v7-{subset}',
        'particion': rol, 'particiones_version': part.VERSION, 'grupo': f'autor:{resumen}',
        'cubeta': part.cubeta_de_resumen(resumen), 'instancia_fisica': f'oi:{img}', 'imagen': img, 'clase': clase,
        'clase_origen': label_name, 'caja': caja, 'sha256': sha256_png, 'dhash': dhash_original,
        'licencia': LICENCIA_OI, 'origen_etiqueta': ORIGEN[csv['Source']],
        'privacidad': {'apta': True, 'metodo': 'A5' + ('+efficientdet-lite0' if segunda_opinion else ''),
                       'solape_persona': round(float(solape_persona), 6), 'interseccion_sensible': 0},
        'atribucion': 'atribuciones.jsonl',
    }
    if segunda_opinion:
        f['privacidad']['segunda_opinion'] = segunda_opinion
    if sha256_original:
        f['sha256_original'] = sha256_original
    return f, None


def desde_core50(*, ruta: str, sesion: int, objeto: int, clase: str, categoria: str, sha256: str, dhash: str) -> dict:
    if sesion not in CORE50_ROL:
        raise ValueError(f'sesión {sesion} no admitida en F1 (3, 7, 10 y 11 están selladas)')
    rol = CORE50_ROL[sesion]
    return {
        'conjunto': 'core50', 'id': ruta, 'fuente': 'core50', 'particion': rol, 'particiones_version': part.VERSION,
        'grupo': f'core50:o{objeto}', 'instancia_fisica': f'core50:o{objeto}', 'sesion': sesion, 'objeto': objeto,
        'uso': 'ajuste' if rol == 'entrenamiento' else 'panel_diagnostico', 'clase': clase, 'clase_origen': categoria,
        'caja': [0.0, 1.0, 0.0, 1.0], 'sha256': sha256, 'dhash': dhash, 'licencia': 'CC-BY-4.0',
        'origen_etiqueta': 'humana-core50',
        'privacidad': {'apta': True, 'metodo': 'ficha_conjunto', 'solape_persona': 0.0, 'interseccion_sensible': 0},
    }


def atribucion(*, image_id: str, author: str, author_profile_url: str, original_landing_url: str,
               titulo: str = '') -> dict:
    """Línea de atribuciones.jsonl (CC BY 2.0 exige autor, título si lo hay, fuente y licencia)."""
    return {'imagen': image_id.lower(), 'autor': author, 'perfil': author_profile_url,
            'pagina_original': original_landing_url, 'titulo': titulo, 'licencia': LICENCIA_OI,
            'cambios': 'Recorte de una caja anotada y vector derivado (dinov2s-q8-cls-v1)'}
