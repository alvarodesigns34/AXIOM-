"""Comprueba el recorte, la separación por autor y K3 con entradas sintéticas."""

import io
import json
import re
from collections import Counter
from pathlib import Path
from unittest.mock import Mock

from PIL import Image

from fabricar_t2x import FILA_F1, Seleccion, auditar, fabricar_imagen, rol_fila_t2x
from preparar_t2x import LOCAL, ROLES, cajas_validas, familias_desconocidas, fila_f1, part, rol_t2x
from receta import escribir_json
from reconstruir_recortes import reconstruir_imagen


def comprobar():
    imagen = "0123456789abcdef"
    for i in range(100):
        perfil = f"https://ejemplo.invalid/autor/{i}"
        grupo = part.resumen(part.clave_autor(imagen, perfil))
        cubeta = part.cubeta_de_resumen(grupo)
        rol = rol_t2x(cubeta, "validation")
        if rol != "sin_uso":
            break
    assert rol_t2x(cubeta, "train") == rol
    assert rol_fila_t2x(cubeta, "validation") == FILA_F1[rol]
    with io.BytesIO() as salida:
        original = Image.new("RGB", (37, 29), "#695670")
        original.putpixel((13, 12), (1, 15, 70))
        original.save(salida, format="PNG")
        datos = salida.getvalue()
    meta = (rol, grupo, cubeta, perfil, "Autor sintético", "https://ejemplo.invalid/foto", "Estudio", None, "")
    cliente = Mock()
    cliente.obtener.return_value = datos
    filas, atribucion, motivo = fabricar_imagen(
        cliente, imagen, [(rol, "taza", "/m/sintetico", [0.1, 0.9, 0.15, 0.83], 0.0, "validation", meta)]
    )
    assert motivo is None and atribucion["licencia"] == fila_f1.LICENCIA_OI and len(filas) == 1
    fila = filas[0]
    assert re.fullmatch(r"[a-f0-9]{64}", fila["sha256"])
    reconstruidas = reconstruir_imagen(datos, imagen, [(fila, Path("sintetico.png"))])
    assert len(reconstruidas) == 1 and reconstruidas[0][2] == fila
    historial_vacio = (set(), set(), set())
    assert auditar(filas, {}, set(), historial_vacio)["ok"]
    assert not auditar(filas, {}, {grupo}, historial_vacio)["ok"]
    seleccion = Seleccion()
    assert seleccion.aceptar(fila) and not seleccion.aceptar(fila)
    caja = {"Source": "xclick", "LabelName": "/m/sintetico", "Confidence": "1", "IsGroupOf": "0",
            "IsDepiction": "0", "XMin": ".1", "XMax": ".9", "YMin": ".15", "YMax": ".83"}
    assert cajas_validas([caja], {"/m/sintetico": "taza"}, set(), {}, Counter())
    cara = {**caja, "LabelName": "/m/cara"}
    assert not cajas_validas([caja, cara], {"/m/sintetico": "taza"}, set(), {"/m/cara": "rostro"}, Counter())
    mids = {f"/m/fixture{i}" for i in range(9)}
    familias = familias_desconocidas({(r, m): 25 for r in ROLES for m in mids}, mids)
    assert all(len(v) == 3 for v in familias.values()) and len(set().union(*familias.values())) == 9
    return {"recorte_exacto": 1, "auditoria_valida": 1, "familias_disjuntas": 3, "rechazos_privacidad": 1}


if __name__ == "__main__":
    metricas = comprobar()
    escribir_json(LOCAL / "t2x" / "humo.json", {"metricas": metricas})
    print(json.dumps({"metricas": metricas}))
