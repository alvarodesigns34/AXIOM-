"""Prueba de humo determinista (sin red externa) para F2-T1b-D (fabrica/datos/t1b-negativos).

Verifica:
1. Coherencia aritmética y de contrato de `resumen-volumen.json`, `descartes.json`,
   `manifiesto-t1b-negativos.jsonl`, `atribuciones-t1b-negativos.jsonl` y `auditoria-sin-huellas.json`
   (61 clases >= 60, 5 335 recortes en [5 000, 8 000], <= 120/clase, 0 imágenes en disco, K3 sin huellas
   individual y combinado con registro-t1 en verde).
2. Bloqueo estricto de `presupuesto.json`: si `hosts_d2.antigravity` está vacío en `F2`,
   `descargar_y_ensamblar` lanza `PermissionError` sin abrir ninguna conexión externa.
3. Construcción sintética de cola + descarga simulada vía HTTP local `127.0.0.1` + ensamblaje completo
   `fila-f1/1` (CC BY 2.0, atribución, `xclick`, privacidad A5, PNG sin ICC, `OriginalMD5`, `dhash`)
   y verificación `auditar_f1.auditar(filas, con_huellas=False) == True`.
"""
from __future__ import annotations

import base64
import hashlib
import http.server
import io
import json
import sys
import tempfile
import threading
from pathlib import Path

from PIL import Image

CARPETA = Path(__file__).resolve().parent
RAIZ = CARPETA.parents[2]
sys.path.insert(0, str(CARPETA))
sys.path.insert(0, str(RAIZ / "fabrica" / "comun"))
sys.path.insert(0, str(RAIZ / "fabrica" / "datos" / "openimages-v7"))
sys.path.insert(0, str(RAIZ / "fabrica" / "evaluacion"))
import auditar_f1  # noqa: E402
import axiom3  # noqa: E402
import descargar as oi  # noqa: E402
import particiones_f1 as part  # noqa: E402
import preparar_negativos_t1b as t1b  # noqa: E402


def _probar_entrega_real_y_auditoria() -> None:
    rv = json.loads((CARPETA / "resumen-volumen.json").read_text(encoding="utf-8"))
    dc = json.loads((CARPETA / "descartes.json").read_text(encoding="utf-8"))
    aud = json.loads((CARPETA / "auditoria-sin-huellas.json").read_text(encoding="utf-8"))

    assert rv["hito"] == "F2-T1b-D"
    assert rv["estado"] == "completo"
    assert rv["clases_activas"] >= 60
    assert 5000 <= rv["recortes_totales"] <= 8000
    assert rv["auditoria_k3_sin_huellas_ok"] is True
    assert rv["auditoria_k3_combinada_t1_t1b_sin_huellas_ok"] is True
    assert rv["telemetria"]["originales_en_disco"] == 0
    assert dc["hito"] == "F2-T1b-D"
    assert dc["fase_registro"] == "completo"
    assert aud["ok"] is True

    ruta_man = CARPETA / "manifiesto-t1b-negativos.jsonl"
    ruta_atr = CARPETA / "atribuciones-t1b-negativos.jsonl"
    assert axiom3.sha256_archivo(ruta_man) == rv["manifiesto_sha256"]
    assert axiom3.sha256_archivo(ruta_atr) == rv["atribuciones_sha256"]

    filas = [json.loads(ln) for ln in ruta_man.read_text(encoding="utf-8").splitlines() if ln.strip()]
    atribs = [json.loads(ln) for ln in ruta_atr.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(filas) == rv["recortes_totales"]
    assert {f["imagen"] for f in filas} == {a["imagen"] for a in atribs}
    for cl, info in rv["por_clase"].items():
        assert info["total"] <= 120, f"Clase {cl} supera 120: {info['total']}"
    assert auditar_f1.auditar(filas, con_huellas=False)["ok"] is True


def _probar_bloqueo_presupuesto_f2_vacio() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "presupuesto_f2_vacio.json"
        p.write_text(
            json.dumps(
                {
                    "fase_actual": "F2",
                    "fases": {
                        "F2": {
                            "autorizada": True,
                            "max_datos_gb": 50,
                            "autorizacion_condicionada": {"hosts_d2": {"antigravity": []}},
                        }
                    },
                }
            ),
            encoding="utf-8",
        )
        fallo = False
        try:
            t1b.descargar_y_ensamblar(Path(tmp), Path(tmp), ruta_presupuesto=p)
        except PermissionError:
            fallo = True
        assert fallo, "Debió bloquearse con PermissionError cuando hosts_d2.antigravity está vacío en F2"


def _jpeg_bytes(semilla: int, tam: tuple[int, int] = (160, 120)) -> bytes:
    import numpy as np

    rng = np.random.default_rng(semilla)
    arr = rng.integers(0, 256, (tam[1], tam[0], 3), dtype=np.uint8)
    im = Image.fromarray(arr, mode="RGB")
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=92)
    return buf.getvalue()


def _autor_para_rol(rol_objetivo: str, subset: str) -> tuple[str, str]:
    for i in range(1, 5000):
        url = f"https://www.flickr.com/people/t1b_humo_{i}/"
        iid = f"{i:016x}"
        if part.rol(part.clave_autor(iid, url), subset) == rol_objetivo:
            return iid, url
    raise RuntimeError(f"No se encontró autor sintético para {rol_objetivo}/{subset}")


def _probar_flujo_sintetico_completo_local() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        raiz_t = Path(tmp)
        dir_meta = raiz_t / "meta"
        dir_local = raiz_t / "local"
        dir_inf = raiz_t / "informes"
        dir_meta.mkdir()

        jer = {
            "LabelName": "/m/root",
            "Subcategory": [
                {"LabelName": "/m/01mzpv"},  # silla (vocab32)
                {"LabelName": "/m/0cmx8"},   # cuchara (OOV)
                {"LabelName": "/m/01g317"},  # Person
                {"LabelName": "/m/0dzct"},   # Human face
                {"LabelName": "/m/04hgtk"},  # Human head
                {"LabelName": "/m/01jfm_"},  # Vehicle registration plate
            ],
        }
        (dir_meta / "bbox_labels_600_hierarchy.json").write_text(json.dumps(jer), encoding="utf-8")

        id_ent, url_ent = _autor_para_rol("entrenamiento", "train")
        id_cal, url_cal = _autor_para_rol("calibracion", "validation")
        id_dev, url_dev = _autor_para_rol("desarrollo", "validation")
        id_priv, url_priv = _autor_para_rol("entrenamiento", "train")
        while id_priv == id_ent:
            id_priv = f"f{id_priv[1:]}"

        jpgs = {
            f"/train/{id_ent}.jpg": _jpeg_bytes(101),
            f"/train/{id_priv}.jpg": _jpeg_bytes(202),
            f"/validation/{id_cal}.jpg": _jpeg_bytes(303),
            f"/validation/{id_dev}.jpg": _jpeg_bytes(404),
        }

        def md5_b64(b: bytes) -> str:
            return base64.b64encode(hashlib.md5(b).digest()).decode("ascii")

        cab_img = "ImageID,Subset,OriginalURL,OriginalLandingURL,License,AuthorProfileURL,Author,Title,OriginalSize,OriginalMD5,Thumbnail300KURL,Rotation\n"
        val_rows = cab_img + "\n".join(
            [
                f"{id_cal},validation,https://example/1,https://flickr/1,{oi.LICENCIA_CC_BY_2},{url_cal},Autor Cal,Titulo Cal,{len(jpgs[f'/validation/{id_cal}.jpg'])},{md5_b64(jpgs[f'/validation/{id_cal}.jpg'])},,0",
                f"{id_dev},validation,https://example/2,https://flickr/2,{oi.LICENCIA_CC_BY_2},{url_dev},Autor Dev,Titulo Dev,{len(jpgs[f'/validation/{id_dev}.jpg'])},{md5_b64(jpgs[f'/validation/{id_dev}.jpg'])},,0.0",
            ]
        ) + "\n"
        train_rows = cab_img + "\n".join(
            [
                f"{id_ent},train,https://example/3,https://flickr/3,{oi.LICENCIA_CC_BY_2},{url_ent},Autor Ent,Titulo Ent,{len(jpgs[f'/train/{id_ent}.jpg'])},{md5_b64(jpgs[f'/train/{id_ent}.jpg'])},,0",
                f"{id_priv},train,https://example/4,https://flickr/4,{oi.LICENCIA_CC_BY_2},{url_priv},Autor Priv,Titulo Priv,{len(jpgs[f'/train/{id_priv}.jpg'])},{md5_b64(jpgs[f'/train/{id_priv}.jpg'])},,0",
            ]
        ) + "\n"
        (dir_meta / "validation-images-with-rotation.csv").write_text(val_rows, encoding="utf-8")
        (dir_meta / "train-images-with-rotation.csv").write_text(train_rows, encoding="utf-8")

        cab_box = "ImageID,Source,LabelName,Confidence,XMin,XMax,YMin,YMax,IsOccluded,IsTruncated,IsGroupOf,IsDepiction,IsInside\n"
        (dir_meta / "validation-annotations-bbox.csv").write_text(
            cab_box
            + f"{id_cal},xclick,/m/0cmx8,1,0.1,0.6,0.1,0.6,0,0,0,0,0\n"
            + f"{id_dev},xclick,/m/0cmx8,1,0.2,0.7,0.2,0.7,0,0,0,0,0\n",
            encoding="utf-8",
        )
        (dir_meta / "oidv6-train-annotations-bbox.csv").write_text(
            cab_box
            + f"{id_ent},xclick,/m/0cmx8,1,0.1,0.5,0.1,0.5,0,0,0,0,0\n"
            + f"{id_ent},xclick,/m/01mzpv,1,0.5,0.9,0.5,0.9,0,0,0,0,0\n"
            + f"{id_priv},xclick,/m/0cmx8,1,0.1,0.6,0.1,0.6,0,0,0,0,0\n"
            + f"{id_priv},xclick,/m/0dzct,1,0.2,0.4,0.2,0.4,0,0,0,0,0\n",
            encoding="utf-8",
        )

        rec_t1 = raiz_t / "recepcion.json"
        rec_t1.write_text(json.dumps({"vocabulario": ["silla"]}), encoding="utf-8")
        tax_oi = {
            "clases_detalle": {"silla": [{"mid": "/m/01mzpv"}], "cuchara": [{"mid": "/m/0cmx8"}]},
            "sensibles": {"mids": {"Person": "/m/01g317", "Human face": "/m/0dzct", "Human head": "/m/04hgtk", "Vehicle registration plate": "/m/01jfm_"}},
        }
        r_tax = raiz_t / "tax.json"
        r_tax.write_text(json.dumps(tax_oi), encoding="utf-8")
        man_t1 = raiz_t / "man_t1.jsonl"
        man_t1.write_text("", encoding="utf-8")

        res_cola = t1b.construir_cola_y_disponibilidad(
            dir_meta, dir_local, dir_inf, ruta_recepcion_t1=rec_t1, ruta_manifiesto_t1=man_t1, ruta_tax_oi=r_tax
        )
        assert res_cola["recortes_objetivo_totales"] == 3

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                body = jpgs.get(self.path)
                if body is None:
                    self.send_response(404)
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                return

        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            pres_ok = raiz_t / "pres_ok.json"
            pres_ok.write_text(
                json.dumps(
                    {
                        "fase_actual": "F2",
                        "fases": {
                            "F2": {
                                "autorizada": True,
                                "max_datos_gb": 1,
                                "autorizacion_condicionada": {"hosts_d2": {"antigravity": ["open-images-dataset.s3.amazonaws.com", "127.0.0.1"]}},
                            }
                        },
                    }
                ),
                encoding="utf-8",
            )
            orig_hosts = oi.HOSTS_DATOS_PERMITIDOS
            orig_esq = oi.ESQUEMAS_SOLO_HTTPS
            oi.HOSTS_DATOS_PERMITIDOS = orig_hosts | {"127.0.0.1"}
            oi.ESQUEMAS_SOLO_HTTPS = ("http", "https")
            try:
                res_fin = t1b.descargar_y_ensamblar(
                    dir_local,
                    dir_inf,
                    ruta_presupuesto=pres_ok,
                    ruta_manifiesto_t1=man_t1,
                    base_url_s3=f"http://127.0.0.1:{srv.server_port}",
                )
            finally:
                oi.HOSTS_DATOS_PERMITIDOS = orig_hosts
                oi.ESQUEMAS_SOLO_HTTPS = orig_esq
        finally:
            srv.shutdown()
            srv.server_close()

        assert res_fin["recortes_totales"] == 3
        assert res_fin["auditoria_k3_sin_huellas_ok"] is True
        filas = [json.loads(l) for l in (dir_inf / "manifiesto-t1b-negativos.jsonl").read_text().splitlines() if l.strip()]
        assert len(filas) == 3
        assert all(f["clase"] == "cuchara" for f in filas)
        assert auditar_f1.auditar(filas, con_huellas=False)["ok"] is True


def main() -> int:
    dir_salida = Path(sys.argv[1]) if len(sys.argv) > 1 else CARPETA.parent / "salida" / "receta-t1b-negativos-humo"
    dir_salida.mkdir(parents=True, exist_ok=True)
    rv = json.loads((CARPETA / "resumen-volumen.json").read_text(encoding="utf-8"))
    pruebas = [
        _probar_entrega_real_y_auditoria,
        _probar_bloqueo_presupuesto_f2_vacio,
        _probar_flujo_sintetico_completo_local,
    ]
    fallos = 0
    for fn in pruebas:
        try:
            fn()
        except Exception as exc:
            fallos += 1
            print(f"FALLO en {fn.__name__}: {exc}", file=sys.stderr)
    metricas = {
        "pruebas_ejecutadas": len(pruebas),
        "fallos": fallos,
        "clases_activas": rv["clases_activas"],
        "recortes_totales": rv["recortes_totales"],
    }
    (dir_salida / "metricas.json").write_text(
        json.dumps({"metricas": metricas}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return 0 if fallos == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
