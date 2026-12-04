"""Pruebas del estudio estratificado de consenso entre maestros locales (B6 / F1-D4, sin red ni pesos)."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

CARPETA = Path(__file__).resolve().parent
sys.path.insert(0, str(CARPETA))
sys.path.insert(0, str(CARPETA.parent / "pipeline"))
import consenso  # noqa: E402
import motor  # noqa: E402


class PruebasConsensoMaestrosB6(unittest.TestCase):
    def test_puerta_f1_bloquea_sin_autorizacion_y_rechaza_cdn_no_autorizado(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            # 1. Con presupuesto donde F1 no está autorizada -> ErrorFaseNoAutorizada.
            p_f0 = p / "pres_f0.json"
            p_f0.write_text(
                json.dumps(
                    {
                        "fase_actual": "F0",
                        "fases": {
                            "F0": {"autorizada": True, "max_datos_gb": 2, "max_cpu_horas_por_trabajo": 0.25},
                            "F1": {"autorizada": False, "max_datos_gb": 20, "max_cpu_horas_por_trabajo": 4},
                        },
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaises(motor.ErrorFaseNoAutorizada):
                consenso.exigir_autorizacion_maestros_f1(p_f0)

            # 2. En F1 autorizada, las fichas oficiales del registro pasan validación.
            auth = consenso.exigir_autorizacion_maestros_f1()
            self.assertIn(consenso.MAESTRO_OWLV2, auth["maestros_verificados"])
            self.assertIn(consenso.MAESTRO_SIGLIP2, auth["maestros_verificados"])

            # 3. Una redirección 302 a us.gcp.cdn.hf.co sin estar autorizado en hosts_d2 lanza ErrorHostMaestroNoAutorizado.
            resp_falsa = mock.MagicMock()
            resp_falsa.status = 302
            resp_falsa.getheader.return_value = "https://us.gcp.cdn.hf.co/blob/xyz"
            conn_falsa = mock.MagicMock()
            conn_falsa.getresponse.return_value = resp_falsa
            url_reg = auth["maestros_verificados"][consenso.MAESTRO_OWLV2]["url_pesos"]
            with mock.patch("http.client.HTTPSConnection", return_value=conn_falsa):
                with self.assertRaises(consenso.ErrorHostMaestroNoAutorizado) as ctx:
                    consenso.inspeccionar_destino_head_sin_seguir(
                        url_reg,
                        frozenset({"huggingface.co"}),
                        modelo=consenso.MAESTRO_OWLV2,
                        urls_registradas={url_reg},
                    )
                self.assertEqual(ctx.exception.host_detectado, "us.gcp.cdn.hf.co")

                # 4. Con us.gcp.cdn.hf.co autorizado en maestros, admite SOLO URL registrada y rechaza otro CDN o URL ajena.
                ok_cdn = consenso.inspeccionar_destino_head_sin_seguir(
                    url_reg,
                    frozenset({"huggingface.co", "us.gcp.cdn.hf.co"}),
                    modelo=consenso.MAESTRO_OWLV2,
                    urls_registradas={url_reg},
                )
                self.assertTrue(ok_cdn["autorizado"] and ok_cdn["salto_unico_cdn"])
                with self.assertRaises(consenso.ErrorHostMaestroNoAutorizado):
                    consenso.inspeccionar_destino_head_sin_seguir(
                        "https://huggingface.co/otro/repo/resolve/main/model.safetensors",
                        frozenset({"huggingface.co", "us.gcp.cdn.hf.co"}),
                        modelo=consenso.MAESTRO_OWLV2,
                        urls_registradas={url_reg},
                    )
                resp_falsa.getheader.return_value = "https://us.aws.cdn.hf.co/blob/xyz"
                with self.assertRaises(consenso.ErrorHostMaestroNoAutorizado):
                    consenso.inspeccionar_destino_head_sin_seguir(
                        url_reg,
                        frozenset({"huggingface.co", "us.gcp.cdn.hf.co"}),
                        modelo=consenso.MAESTRO_OWLV2,
                        urls_registradas={url_reg},
                    )

    def test_wilson_y_ejecutor_piloto_completo(self) -> None:
        entradas: list[dict] = []
        for i in range(110):
            entradas.append({"image_id": f"img_taza_{i:04d}", "clase_gt": "taza", "idx": i})
        for i in range(100):
            entradas.append({"image_id": f"img_libro_{i:04d}", "clase_gt": "libro", "idx": i})
        for i in range(50):
            entradas.append({"image_id": f"img_silla_{i:04d}", "clase_gt": "silla", "idx": i})

        def backend_sintetico(item: dict) -> consenso.EvaluacionMuestraMaestros:
            cl = item["clase_gt"]
            i = item["idx"]
            if cl == "taza":
                if i < 102:
                    po, ps, so, ss = "taza", "taza", 0.8, 0.85
                elif i < 105:
                    po, ps, so, ss = "vaso", "vaso", 0.7, 0.7
                elif i < 108:
                    po, ps, so, ss = "taza", "cuenco", 0.6, 0.6
                else:
                    po, ps, so, ss = "taza", None, 0.5, 0.1
            elif cl == "libro":
                pred = "libro" if i < 90 else "cuaderno"
                po, ps, so, ss = pred, pred, 0.8, 0.8
            else:
                po, ps, so, ss = "silla", "silla", 0.9, 0.9
            return consenso.EvaluacionMuestraMaestros(
                image_id=item["image_id"],
                particion="piloto_maestros",
                clase_gt=cl,
                pred_owlv2=po,
                score_owlv2=so,
                pred_siglip2=ps,
                score_siglip2=ss,
                escala="medio",
                contexto="interior",
                segundos_owlv2=1.2,
                segundos_siglip2=0.3,
            )

        with tempfile.TemporaryDirectory() as tmp:
            res = consenso.ejecutar_piloto_maestros_f1(
                entradas, Path(tmp) / "out", motor_inferencia=backend_sintetico, piloto_rendimiento_n=50
            )
            self.assertEqual(res["clases_aptas_etiquetado_automatico"], ["taza"])
            self.assertEqual(len(res["clases_no_aptas"]), 2)
            self.assertGreaterEqual(res["por_clase"]["taza"]["wilson_lb_95"], 0.90)
            self.assertEqual(res["piloto_rendimiento"]["imagenes_piloto"], 50)
            self.assertTrue((Path(tmp) / "out" / "piloto_maestros_f1_d4.json").is_file())

    def test_rechazo_contaminacion_particiones_duplicados_y_clases_prohibidas(self) -> None:
        with self.assertRaises(PermissionError):
            consenso.evaluar_consenso_estratificado(
                [
                    consenso.EvaluacionMuestraMaestros(
                        image_id="x1", particion="desarrollo", clase_gt="taza",
                        pred_owlv2="taza", score_owlv2=0.9, pred_siglip2="taza", score_siglip2=0.9,
                    )
                ]
            )
        with self.assertRaises(PermissionError):
            consenso.evaluar_consenso_estratificado(
                [
                    consenso.EvaluacionMuestraMaestros(
                        image_id="x2", particion="piloto_maestros", clase_gt="persona",
                        pred_owlv2="persona", score_owlv2=0.9, pred_siglip2="persona", score_siglip2=0.9,
                    )
                ]
            )
        m = consenso.EvaluacionMuestraMaestros(
            image_id="dup1", particion="piloto_maestros", clase_gt="taza",
            pred_owlv2="taza", score_owlv2=0.9, pred_siglip2="taza", score_siglip2=0.9,
        )
        with self.assertRaises(ValueError):
            consenso.evaluar_consenso_estratificado([m, m])

    def test_parada_temprana_presupuestaria_reduce_clases_nunca_n100(self) -> None:
        disp = {f"c_{i:02d}": 150 for i in range(10)}
        disp["c_poca"] = 40
        plan = consenso.seleccionar_clases_bajo_presupuesto(
            disp, presupuesto_cpu_segundos=450.0, segundos_por_imagen=1.5, n_min_por_clase=100
        )
        self.assertEqual(plan["n_por_clase_fijo"], 100)
        self.assertEqual(len(plan["clases_seleccionadas"]), 3)
        self.assertEqual(len(plan["clases_recortadas_por_presupuesto"]), 7)
        self.assertEqual(plan["clases_insuficientes_en_piloto"], ["c_poca"])

        with self.assertRaises(ValueError):
            consenso.seleccionar_clases_bajo_presupuesto(
                disp, presupuesto_cpu_segundos=450.0, segundos_por_imagen=1.5, n_min_por_clase=50
            )


if __name__ == "__main__":
    unittest.main()
