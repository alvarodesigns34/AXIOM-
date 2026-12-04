"""Prueba de ida y vuelta del registro T1 con PNG sintéticos y el extractor registrado."""
from collections import Counter
import json
from unittest.mock import patch

import numpy as np
from PIL import Image

import paquetes
from paquetes import DESCONOCIDO, particiones_f1 as part
from receta import axiom3, escribir_json, leer_json
from regenerar import ruta_recorte
import fila_f1


def fixture(destino, casos=None, vocabulario=("taza", "lata")):
    filas, atribuciones = [], []
    nombre_atribuciones = "atribuciones-fixture.jsonl"
    casos = casos or {
        "entrenamiento": ("taza", "lata"),
        "calibracion": ("taza", DESCONOCIDO, DESCONOCIDO),
        "desarrollo": ("mando", "lata", DESCONOCIDO, DESCONOCIDO),
    }
    recortes = destino.parent / "recortes"
    for rol, clases in casos.items():
        subset = "train" if rol == "entrenamiento" else "validation"
        autores = (f"https://example.invalid/sintetico/{rol}/{i}" for i in range(40_000))
        for clase in clases:
            imagen = f"{len(filas):016x}"
            perfil = next(p for p in autores if part.rol(p, subset, set()) == rol)
            a = fila_f1.atribucion(image_id=imagen, author="Fixture", author_profile_url=perfil,
                                   original_landing_url=f"https://example.invalid/fixture/{imagen}")
            fila, motivo = fila_f1.desde_openimages(
                image_id=imagen, n_caja=0, subset=subset, author_profile_url=perfil,
                clase=clase, label_name=f"fixture-{imagen}", caja=[0, 1, 0, 1],
                csv={"Source": "xclick", "IsGroupOf": 0, "IsDepiction": 0},
                sha256_png="0" * 64, dhash_original=imagen, solape_persona=0,
            )
            assert motivo is None
            filas.append({**fila, "atribucion": nombre_atribuciones})
            atribuciones.append(a)

    filas.append(fila_f1.desde_core50(
        ruta="s1/o17/C_fixture.png", sesion=1, objeto=17, clase="mando",
        categoria="fixture", sha256="0" * 64, dhash="9" * 16,
    ))
    for i, fila in enumerate(filas):
        ruta = ruta_recorte(recortes, fila)
        ruta.parent.mkdir(parents=True, exist_ok=True)
        c = sorted({f["clase"] for f in filas}).index(fila["clase"])
        im = Image.new("RGB", (20, 20), (c, i % 256, i // 256))
        im.paste((50, 200, 30), (2, 2, 12, 15))
        im.save(ruta, format="PNG")
        fila["sha256"] = axiom3.sha256_archivo(ruta)

    destino.mkdir()
    for nombre, contenido in (("manifiesto.jsonl", filas), (nombre_atribuciones, atribuciones)):
        (destino / nombre).write_text("".join(json.dumps(f) + "\n" for f in contenido), encoding="utf-8")
    auditoria = paquetes.auditar_f1.auditar(filas, con_huellas=False)
    assert auditoria["ok"], auditoria["errores"]
    auditoria.update({
        "manifiesto_sha256": axiom3.sha256_archivo(destino / "manifiesto.jsonl"),
        "exclusiones": {"excluir": [], "n_manifiesto": len(filas), "sin_dhash": 0,
                        "coincidencias_por_capa": {"exacto": 0, "dhash": 0}},
    })
    escribir_json(destino / "auditoria.json", auditoria)
    evidencia = {
        "formato": "axiom-codex-registro-f2-v1", "objetivo": "F2-T1", "version": "0.0.1",
        "particiones_version": part.VERSION, "taxonomia": axiom3.taxonomia()["version"],
        "vocabulario": list(vocabulario), "archivo_atribuciones": nombre_atribuciones,
        "openimages_entrenamiento_condicionado_verificado": True,
        "digests": {n: axiom3.sha256_archivo(destino / n)
                    for n in ("manifiesto.jsonl", "auditoria.json", nombre_atribuciones)},
    }
    return filas, atribuciones, evidencia, recortes


def comprobar(destino, falla):
    carpeta = destino / "registro"
    filas, atribuciones, evidencia, recortes = fixture(carpeta)
    assert paquetes.registro(carpeta, evidencia, 2)[0] == filas
    falla(lambda: paquetes.registro(carpeta, evidencia, 3))
    falla(lambda: paquetes.registro(carpeta, {**evidencia, "vocabulario": ["taza", "pelota"]}, 2))
    falla(lambda: paquetes.comprobar_atribuciones(
        filas, [{**atribuciones[0], "perfil": "https://example.invalid/otro"}, *atribuciones[1:]],
        evidencia["archivo_atribuciones"]
    ))
    if axiom3.conjunto("openimages-v7")["usos"]["entrenamiento"] == "condicionado":
        falla(lambda: paquetes.validar_uso({}), PermissionError)

    # La simulación de recepción solo se activa para este juego de PNG generado en el humo.
    with patch.object(paquetes, "LOCAL", destino), \
         patch.object(paquetes, "exigir_fase", return_value={"max_datos_gb": 1}), \
         patch.object(paquetes, "recepcion_integrada", return_value=evidencia):
        ruta = ruta_recorte(recortes, filas[-1])
        datos = ruta.read_bytes()
        ruta.write_bytes(b"recorte alterado")
        falla(lambda: paquetes.cargar(carpeta, pliegues=2, recepcion="fixture", recortes=recortes))
        assert not (carpeta / "regenerado").exists()
        ruta.write_bytes(datos)
        paquete = paquetes.cargar(carpeta, pliegues=2, recepcion="fixture", recortes=recortes)
        assert paquete.vectores.shape == (len(filas), 384) and not paquete.vectores.flags.writeable
        assert paquete.identidad["vocabulario"] == ["taza", "lata"]
        assert Counter(f["clase"] for f in paquete.filas)["mando"] == 2
        recarga = paquetes.cargar(carpeta, pliegues=2, recepcion="fixture")
        np.testing.assert_array_equal(paquete.vectores, recarga.vectores)
        informe = carpeta / "regenerado/regeneracion.json"
        escribir_json(informe, {**leer_json(informe), "lote": 8})
        falla(lambda: paquetes.cargar(carpeta, pliegues=2, recepcion="fixture"))
