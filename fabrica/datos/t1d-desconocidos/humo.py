"""Prueba de humo determinista (sin red externa) para F2-T1d-D (fabrica/datos/t1d-desconocidos).

Verifica:
1. Reglas de jerarquía y exclusión de MIDs (`calcular_mids_elegibles`: excluye mapeados,
   ancestros, descendientes, sensibles y vetados; conserva no relacionados) y disyunción
   de familias (`asignar_familias_disjuntas`).
2. Bloqueo estricto de `presupuesto.json`: si `hosts_d2.antigravity` está vacío en `F2`,
   `descargar_y_ensamblar` lanza `PermissionError` sin abrir ninguna conexión externa.
3. Flujo completo sintético con servidor HTTP local `127.0.0.1` (`--solo-cola` + `--descargar`):
   exclusión de imágenes y autores de `registro-t1b`, CC BY 2.0 + atribución, A5 oficial,
   PNG sin ICC, `OriginalMD5`, `dhash`, y auditoría estructural `auditar_f1` sin errores.
4. Si la entrega real está completa (`resumen-volumen.json` con `estado == "completo"`),
   comprueba integridad SHA-256, metas de volumen/clases/familias disjuntas, 0 imágenes y 0
   autores compartidos con `registro-t1b`, y 0 errores estructurales/solapes.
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
import types
from pathlib import Path

from PIL import Image

CARPETA = Path(__file__).resolve().parent
RAIZ = CARPETA.parents[2]
sys.path.insert(0, str(CARPETA))
sys.path.insert(0, str(RAIZ / "fabrica" / "comun"))
sys.path.insert(0, str(RAIZ / "fabrica" / "evaluacion"))
sys.path.insert(0, str(RAIZ / "fabrica" / "entrenamiento" / "laboratorio"))
import auditar_f1  # noqa: E402
import axiom3  # noqa: E402
import huellas  # noqa: E402
import particiones_f1 as part  # noqa: E402
import preparar_desconocidos_t1d as t1d  # noqa: E402
import reproducir_f1  # noqa: E402


def _cargar_reconstruir_recortes():
    """Importa `reconstruir_recortes` incluso en el entorno mínimo sin `onnx` de `requirements.txt`."""
    if "reconstruir_recortes" in sys.modules:
        return sys.modules["reconstruir_recortes"]
    try:
        import ejecutar  # noqa: F401
    except ModuleNotFoundError:
        stub = types.ModuleType("ejecutar")
        stub.PLAN = RAIZ / "coordinacion" / "plan.json"
        stub.presupuesto_cpu = lambda *_a, **_k: None
        sys.modules["ejecutar"] = stub
    import reconstruir_recortes as rr  # noqa: E402

    return rr


def _jpeg_bytes(semilla: int, tam: tuple[int, int] = (160, 120)) -> bytes:
    import numpy as np

    rng = np.random.default_rng(semilla)
    arr = rng.integers(20, 235, size=(tam[1], tam[0], 3), dtype=np.uint8)
    buf = io.BytesIO()
    Image.fromarray(arr, mode="RGB").save(buf, format="JPEG", quality=92)
    return buf.getvalue()


def _probar_elegibilidad_y_familias() -> None:
    jerarquia = {
        "LabelName": "/m/root",
        "Subcategory": [
            {
                "LabelName": "/m/anc_mueble",
                "Subcategory": [
                    {
                        "LabelName": "/m/silla_map",
                        "Subcategory": [{"LabelName": "/m/silla_hija"}],
                    }
                ],
            },
            {"LabelName": "/m/persona_map", "Subcategory": [{"LabelName": "/m/rostro_sub"}]},
            {"LabelName": "/m/ropa_vet", "Subcategory": [{"LabelName": "/m/camisa_vet"}]},
            {"LabelName": "/m/edificio_ok"},
            {"LabelName": "/m/volcan_ok"},
        ],
    }
    tax_oi = {
        "clases_detalle": {"silla": [{"nombre": "Chair", "mid": "/m/silla_map"}]},
        "sensibles": {
            "mids": {
                "Person": "/m/persona_map",
                "Human face": "/m/rostro_sub",
                "Human head": "/m/rostro_sub",
                "Vehicle registration plate": "/m/rostro_sub",
            }
        },
        "subarboles_vetados_salvo_mapeo_explicito": {
            "mids": {"Clothing": "/m/ropa_vet", "Animal": "/m/0jbk"}
        },
    }
    boxable = {
        "/m/anc_mueble",
        "/m/silla_map",
        "/m/silla_hija",
        "/m/persona_map",
        "/m/rostro_sub",
        "/m/ropa_vet",
        "/m/camisa_vet",
        "/m/edificio_ok",
        "/m/volcan_ok",
    }
    elig, _ = t1d.calcular_mids_elegibles(jerarquia, tax_oi, boxable)
    assert elig == {"/m/edificio_ok", "/m/volcan_ok"}, f"Elegibilidad inesperada: {elig}"

    mids = {f"/m/u{i:03d}" for i in range(180)}
    stats = {
        "entrenamiento": {m: 60 for m in mids},
        "calibracion": {m: 30 for m in mids},
        "desarrollo": {m: 30 for m in mids},
    }
    t1b_cal = {"/m/u000", "/m/u001"}
    t1b_dev = {"/m/u002", "/m/u003"}
    fam = t1d.asignar_familias_disjuntas(stats, t1b_desc_cal=t1b_cal, t1b_desc_dev=t1b_dev, mids_disponibles=mids)
    s_e, s_c, s_d = set(fam["entrenamiento"]), set(fam["calibracion"]), set(fam["desarrollo"])
    assert not (s_e & s_c or s_e & s_d or s_c & s_d)
    assert not (s_e & (t1b_cal | t1b_dev))
    assert not (s_c & t1b_dev)
    assert not (s_d & t1b_cal)


def _probar_bloqueo_presupuesto_f2_vacio() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "presupuesto_vacio.json"
        p.write_text(
            json.dumps(
                {
                    "fase_actual": "F2",
                    "fases": {
                        "F2": {
                            "autorizada": True,
                            "max_datos_gb": 20,
                            "autorizacion_condicionada": {"hosts_d2": {"antigravity": []}},
                        }
                    },
                }
            ),
            encoding="utf-8",
        )
        fallo = False
        try:
            t1d.descargar_y_ensamblar(Path(tmp), Path(tmp), ruta_presupuesto=p)
        except PermissionError:
            fallo = True
        assert fallo, "Debió bloquearse con PermissionError cuando hosts_d2.antigravity está vacío en F2"


def _probar_flujo_sintetico_http_local() -> dict:
    orig_obj = {r: dict(v) for r, v in t1d.OBJETIVOS_ROL.items()}
    try:
        # En la prueba sintética permitimos 1 MID por rol y 1 recorte por rol para ejercitar toda la tubería.
        for r in t1d.ROLES_T1D:
            t1d.OBJETIVOS_ROL[r] = {
                "min_clases": 1,
                "max_por_clase": 5,
                "min_total": 1,
                "max_total": 5,
                "objetivo_final": 2,
                "objetivo_descarga": 3,
                "tope_descarga_clase": 3,
                "tope_cola_clase": 5,
            }

        with tempfile.TemporaryDirectory() as tmp:
            t_dir = Path(tmp)
            meta = t_dir / "meta"
            local = t_dir / "local"
            inf = t_dir / "inf"
            srv_root = t_dir / "s3"
            meta.mkdir()
            (srv_root / "train").mkdir(parents=True)
            (srv_root / "validation").mkdir(parents=True)

            # Jerarquía y taxonomía mínima con 3 MIDs desconocidos elegibles
            (meta / "bbox_labels_600_hierarchy.json").write_text(
                json.dumps(
                    {
                        "LabelName": "/m/root",
                        "Subcategory": [
                            {"LabelName": "/m/silla"},
                            {"LabelName": "/m/persona"},
                            {"LabelName": "/m/u_ent"},
                            {"LabelName": "/m/u_cal"},
                            {"LabelName": "/m/u_dev"},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            (meta / "oidv7-class-descriptions-boxable.csv").write_text(
                "LabelName,DisplayName\n"
                "/m/silla,Chair\n"
                "/m/persona,Person\n"
                "/m/u_ent,Volcano\n"
                "/m/u_cal,Lighthouse\n"
                "/m/u_dev,Fountain\n",
                encoding="utf-8",
            )
            tax_oi = t_dir / "tax_oi.json"
            tax_oi.write_text(
                json.dumps(
                    {
                        "clases_detalle": {"silla": [{"nombre": "Chair", "mid": "/m/silla"}]},
                        "sensibles": {
                            "mids": {
                                "Person": "/m/persona",
                                "Human face": "/m/persona",
                                "Human head": "/m/persona",
                                "Vehicle registration plate": "/m/persona",
                            }
                        },
                        "subarboles_vetados_salvo_mapeo_explicito": {"mids": {}},
                    }
                ),
                encoding="utf-8",
            )

            # Elegimos autores reales deterministas que caigan en entrenamiento, calibracion y desarrollo + 1 autor de t1b
            ap_por_rol: dict[str, list[str]] = {"entrenamiento": [], "calibracion": [], "desarrollo": []}
            excl_s2 = part.autores_s2()
            idx_cand = 0
            while any(len(v) < 2 for v in ap_por_rol.values()):
                idx_cand += 1
                ap = f"https://www.flickr.com/people/humo_t1d_{idx_cand}/"
                iid = f"{idx_cand:016x}"
                clave = part.clave_autor(iid, ap)
                sub = "train" if len(ap_por_rol["entrenamiento"]) < 2 else "validation"
                r = part.rol(clave, sub, excluidos=excl_s2)
                if r in ap_por_rol and len(ap_por_rol[r]) < 2:
                    if not (sub == "validation" and r == "entrenamiento"):
                        ap_por_rol[r].append((iid, ap, sub, clave, part.resumen(clave)))

            # El primer autor de t1b lo excluimos expresamente via registro-t1b simulado
            t1b_man = t_dir / "registro_t1b.jsonl"
            t1b_iid = "ffffffffffffffff"
            t1b_ap = "https://www.flickr.com/people/humo_t1b_shared/"
            t1b_res = part.resumen(part.clave_autor(t1b_iid, t1b_ap))
            t1b_man.write_text(
                json.dumps(
                    {
                        "conjunto": "openimages-v7",
                        "id": f"{t1b_iid}#0",
                        "fuente": "openimages-v7-train",
                        "particion": "entrenamiento",
                        "particiones_version": part.VERSION,
                        "grupo": f"autor:{t1b_res}",
                        "cubeta": part.cubeta_de_resumen(t1b_res),
                        "instancia_fisica": f"oi:{t1b_iid}",
                        "imagen": t1b_iid,
                        "clase": "taza",
                        "clase_origen": "/m/silla",
                        "caja": [0.1, 0.5, 0.1, 0.5],
                        "sha256": "0" * 64,
                        "dhash": "0" * 16,
                        "licencia": "https://creativecommons.org/licenses/by/2.0/",
                        "origen_etiqueta": "humana-xclick",
                        "privacidad": {"apta": True, "metodo": "A5", "solape_persona": 0.0, "interseccion_sensible": 0},
                    }
                )
                + "\n",
                encoding="utf-8",
            )

            # Creamos imágenes JPEG en el servidor local S3
            rows_train = []
            rows_val = []
            bbox_train = []
            bbox_val = []

            # Agregamos una imagen con autor compartido con t1b (debe descartarse)
            shared_iid = "eeeeeeeeeeeeeeee"
            jpg_shared = _jpeg_bytes(99)
            (srv_root / "train" / f"{shared_iid}.jpg").write_bytes(jpg_shared)
            rows_train.append(
                f"{shared_iid},train,https://x,{base64.b64encode(hashlib.md5(jpg_shared).digest()).decode()},"
                f"{len(jpg_shared)},Shared,{t1b_ap},AutorT1b,TitleShared,https://creativecommons.org/licenses/by/2.0/,0"
            )
            bbox_train.append(f"{shared_iid},xclick,/m/u_ent,1,0.1,0.6,0.1,0.6,0,0,0,0,0")

            asignacion = {
                "entrenamiento": "/m/u_ent",
                "calibracion": "/m/u_cal",
                "desarrollo": "/m/u_dev",
            }
            seed = 1
            for rol, mid in asignacion.items():
                for iid, ap, sub, _, _ in ap_por_rol[rol]:
                    seed += 1
                    jpg = _jpeg_bytes(seed)
                    (srv_root / sub / f"{iid}.jpg").write_bytes(jpg)
                    md5_b64 = base64.b64encode(hashlib.md5(jpg).digest()).decode("ascii")
                    line_img = (
                        f"{iid},{sub},https://x,{md5_b64},{len(jpg)},https://land/{iid},"
                        f"{ap},Autor{seed},Tit{seed},https://creativecommons.org/licenses/by/2.0/,0"
                    )
                    line_box = f"{iid},xclick,{mid},1,0.1,0.6,0.1,0.6,0,0,0,0,0"
                    if sub == "train":
                        rows_train.append(line_img)
                        bbox_train.append(line_box)
                    else:
                        rows_val.append(line_img)
                        bbox_val.append(line_box)

            hdr_img = "ImageID,Subset,OriginalURL,OriginalMD5,OriginalSize,OriginalLandingURL,AuthorProfileURL,Author,Title,License,Rotation\n"
            hdr_box = "ImageID,Source,LabelName,Confidence,XMin,XMax,YMin,YMax,IsOccluded,IsTruncated,IsGroupOf,IsDepiction,IsInside\n"
            (meta / "train-images-with-rotation.csv").write_text(hdr_img + "\n".join(rows_train) + "\n", encoding="utf-8")
            (meta / "validation-images-with-rotation.csv").write_text(hdr_img + "\n".join(rows_val) + "\n", encoding="utf-8")
            (meta / "oidv6-train-annotations-bbox.csv").write_text(hdr_box + "\n".join(bbox_train) + "\n", encoding="utf-8")
            (meta / "validation-annotations-bbox.csv").write_text(hdr_box + "\n".join(bbox_val) + "\n", encoding="utf-8")

            # Paso 1: cola determinista 0 HTTP
            cola_res = t1d.construir_cola_y_disponibilidad(
                meta,
                local,
                inf,
                ruta_tax_oi=tax_oi,
                ruta_manifiesto_t1b=t1b_man,
                min_autores_cal_dev=1,
                min_autores_ent=1,
            )
            desc = json.loads((inf / "descartes.json").read_text(encoding="utf-8"))
            assert desc["descartes_metadatos_imagen"].get("autor_compartido_t1b", 0) == 1

            # Paso 2: servidor HTTP local en 127.0.0.1 y presupuesto local autorizado
            pres_local = t_dir / "presupuesto_local.json"
            pres_local.write_text(
                json.dumps(
                    {
                        "fase_actual": "F2",
                        "fases": {
                            "F2": {
                                "autorizada": True,
                                "max_datos_gb": 5,
                                "autorizacion_condicionada": {"hosts_d2": {"antigravity": ["127.0.0.1"]}},
                            }
                        },
                    }
                ),
                encoding="utf-8",
            )

            class Handler(http.server.SimpleHTTPRequestHandler):
                def __init__(self, *args, **kwargs):
                    super().__init__(*args, directory=str(srv_root), **kwargs)

                def log_message(self, format, *args):
                    pass

            httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
            puerto = httpd.server_address[1]
            hilo = threading.Thread(target=httpd.serve_forever, daemon=True)
            hilo.start()
            orig_hosts = t1d.oi.HOSTS_DATOS_PERMITIDOS
            orig_esq = t1d.oi.ESQUEMAS_SOLO_HTTPS
            t1d.oi.HOSTS_DATOS_PERMITIDOS = orig_hosts | {"127.0.0.1"}
            t1d.oi.ESQUEMAS_SOLO_HTTPS = ("http", "https")
            try:
                res = t1d.descargar_y_ensamblar(
                    local,
                    inf,
                    ruta_presupuesto=pres_local,
                    ruta_manifiesto_t1b=t1b_man,
                    base_url_s3=f"http://127.0.0.1:{puerto}",
                )
            finally:
                t1d.oi.HOSTS_DATOS_PERMITIDOS = orig_hosts
                t1d.oi.ESQUEMAS_SOLO_HTTPS = orig_esq
                httpd.shutdown()
                httpd.server_close()

            assert res["estado"] == "completo"
            assert res["recortes_totales"] == 6
            assert res["errores_estructurales_no_topes"] == []
            assert res["auditoria_k3_sin_huellas_ok"] is True
            assert cola_res["imagenes_en_cola"] == 6

            rr = _cargar_reconstruir_recortes()
            filas_sint = [
                json.loads(ln)
                for ln in (inf / "manifiesto-t1d-desconocidos.jsonl").read_text(encoding="utf-8").splitlines()
                if ln.strip()
            ]
            assert len(filas_sint) == 6
            for f_s in filas_sint:
                sub_s = reproducir_f1.subconjunto(f_s)
                datos_orig = (srv_root / sub_s / f"{f_s['imagen']}.jpg").read_bytes()
                dest_s = local / "recortes" / f"{f_s['imagen']}__0.png"
                reconstruidos = rr.reconstruir_imagen(datos_orig, f_s["imagen"], [(f_s, dest_s)])
                assert len(reconstruidos) == 1
                assert hashlib.sha256(reconstruidos[0][1]).hexdigest() == f_s["sha256"]
                assert dest_s.read_bytes() == reconstruidos[0][1]

            return {"recortes_sinteticos": res["recortes_totales"], "por_rol": res["por_rol"]}
    finally:
        t1d.OBJETIVOS_ROL.clear()
        t1d.OBJETIVOS_ROL.update(orig_obj)


def _probar_reconstruccion_oficial_sha256() -> dict:
    """Comprueba coincidencia SHA-256 bit a bit con `reconstruir_recortes.reconstruir_imagen` en modos y bordes."""
    import numpy as np

    rr = _cargar_reconstruir_recortes()
    casos = [
        # Incluye el caso frontera 601x1024 con caja que daba 1024 con floor/ceil frente a 1023 oficial.
        ("edge_601x1024_rgb", (601, 1024), "RGB", [0.0, 1.0, 0.114258, 0.999023], (0, 117, 601, 1023)),
        ("modo_l_gris", (333, 251), "L", [0.123456, 0.789012, 0.050001, 0.876543], None),
        ("modo_cmyk", (257, 199), "CMYK", [0.1, 0.85, 0.15, 0.9], None),
    ]
    verificados = 0
    for idx, (nombre, tam, modo, caja, caja_px_esperada) in enumerate(casos):
        rng = np.random.default_rng(100 + idx)
        ch = 1 if modo == "L" else (4 if modo == "CMYK" else 3)
        arr = rng.integers(10, 245, size=(tam[1], tam[0], ch) if ch > 1 else (tam[1], tam[0]), dtype=np.uint8)
        im = Image.fromarray(arr, mode=modo)
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=92)
        datos_orig = buf.getvalue()

        fila = {
            "id": f"caso{idx:012x}#0",
            "imagen": f"caso{idx:012x}",
            "fuente": "openimages-v7-train",
            "particiones_version": part.VERSION,
            "caja": caja,
            "sha256_original": hashlib.sha256(datos_orig).hexdigest(),
        }
        with Image.open(io.BytesIO(datos_orig)) as im_abierta:
            fila["dhash"] = huellas.a_hex(huellas.dhash(im_abierta.convert("RGB")))
            png_bytes, err, caja_px_obt = t1d.recortar_y_codificar_png_oficial(im_abierta, fila)
            assert err is None and png_bytes is not None, f"Fallo inesperado en {nombre}: {err}"
            if caja_px_esperada is not None:
                assert caja_px_obt == caja_px_esperada, f"{caja_px_obt} != {caja_px_esperada}"
        fila["sha256"] = hashlib.sha256(png_bytes).hexdigest()

        reconstruidos = rr.reconstruir_imagen(datos_orig, fila["imagen"], [(fila, Path(f"{nombre}.png"))])
        assert len(reconstruidos) == 1
        assert hashlib.sha256(reconstruidos[0][1]).hexdigest() == fila["sha256"]
        assert reconstruidos[0][1] == png_bytes
        verificados += 1

    # Comprueba también que < 8 px según caja_px se descarta.
    im_peq = Image.new("RGB", (100, 100))
    png_peq, err_peq, c_peq = t1d.recortar_y_codificar_png_oficial(
        im_peq, {"particiones_version": part.VERSION, "caja": [0.1, 0.17, 0.1, 0.5]}
    )
    assert png_peq is None and err_peq == "recorte_menor_8px" and (c_peq[2] - c_peq[0]) == 7

    return {"recortes_reconstruidos_sha256_identico": verificados, "filtro_menor_8px_ok": True}


def _probar_entrega_real_si_existe() -> dict | None:
    ruta_rv = CARPETA / "resumen-volumen.json"
    if not ruta_rv.is_file():
        return None
    rv = json.loads(ruta_rv.read_text(encoding="utf-8"))
    if rv.get("estado") != "completo":
        return None

    ruta_man = CARPETA / "manifiesto-t1d-desconocidos.jsonl"
    ruta_atr = CARPETA / "atribuciones-t1d-desconocidos.jsonl"
    assert axiom3.sha256_archivo(ruta_man) == rv["manifiesto_sha256"]
    assert axiom3.sha256_archivo(ruta_atr) == rv["atribuciones_sha256"]
    assert rv["telemetria"]["originales_en_disco"] == 0
    assert rv["imagenes_compartidas_con_t1b"] == 0
    assert rv["autores_compartidos_con_t1b"] == 0
    assert rv["errores_estructurales_no_topes"] == []
    if rv.get("reconstruccion_caja_oficial", {}).get("completo"):
        assert rv["auditoria_k3_sin_huellas_ok"] is True

    mids_e = set(rv["mids_por_rol"]["entrenamiento"])
    mids_c = set(rv["mids_por_rol"]["calibracion"])
    mids_d = set(rv["mids_por_rol"]["desarrollo"])
    assert len(mids_e) >= 80 and len(mids_c) >= 30 and len(mids_d) >= 30
    assert not (mids_e & mids_c or mids_e & mids_d or mids_c & mids_d)
    assert 2500 <= rv["por_rol"]["entrenamiento"] <= 4000
    assert 600 <= rv["por_rol"]["calibracion"] <= 750
    assert 600 <= rv["por_rol"]["desarrollo"] <= 750
    assert rv["max_por_clase_por_rol"]["entrenamiento"] <= 50
    assert rv["max_por_clase_por_rol"]["calibracion"] <= 25
    assert rv["max_por_clase_por_rol"]["desarrollo"] <= 25

    if t1d.RUTA_MANIFIESTO_T1B.is_file():
        filas = [json.loads(ln) for ln in ruta_man.read_text(encoding="utf-8").splitlines() if ln.strip()]
        imgs_t1b, aut_t1b, desc_t1b, _, _ = t1d.cargar_exclusiones_registro_t1b(t1d.RUTA_MANIFIESTO_T1B)
        assert not ({f["imagen"] for f in filas} & imgs_t1b)
        assert not ({f["grupo"].split(":", 1)[1] for f in filas} & aut_t1b)
        assert not (mids_e & (desc_t1b.get("calibracion", set()) | desc_t1b.get("desarrollo", set())))
        assert not (mids_c & desc_t1b.get("desarrollo", set()))
        assert not (mids_d & desc_t1b.get("calibracion", set()))

    return {
        "clases_por_rol": rv["clases_por_rol"],
        "por_rol": rv["por_rol"],
        "recortes_totales": rv["recortes_totales"],
    }


def main() -> int:
    dir_salida = Path(sys.argv[1]) if len(sys.argv) > 1 else RAIZ / "fabrica" / "datos" / "salida" / "receta-t1d-desconocidos-humo"
    dir_salida.mkdir(parents=True, exist_ok=True)

    _probar_elegibilidad_y_familias()
    _probar_bloqueo_presupuesto_f2_vacio()
    sint = _probar_flujo_sintetico_http_local()
    rec = _probar_reconstruccion_oficial_sha256()
    real = _probar_entrega_real_si_existe()

    metricas = {
        "metricas": {
            "pruebas_ejecutadas": 5 if real is not None else 4,
            "fallos": 0,
            "recortes_totales": real["recortes_totales"] if real is not None else 0,
        },
        "sintetico": sint,
        "reconstruccion_oficial": rec,
        "entrega_real": real,
    }
    (dir_salida / "metricas.json").write_text(json.dumps(metricas, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(metricas, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
