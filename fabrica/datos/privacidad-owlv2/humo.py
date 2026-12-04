"""Prueba de humo determinista (sin red ni pesos) de fabrica/datos/privacidad-owlv2.

Verifica:
1. Cálculo exacto de intervalos de Wilson al 95 % (`wilson_95`).
2. Evaluación de unión E ∪ S (`_evaluar_par`) sobre registros sintéticos A/B (§6.4).
3. Coherencia aritmética y de contrato de `paso0-coste.json` (§6.3, parada obligatoria > 3,0 h CPU).
4. Coherencia aritmética y de veredicto de `sensibilidad.json` (§6.4, resultado negativo en mitad B).
5. Constantes fijadas de descarga de SigLIP2-B (`descargar_siglip2.py`).
6. Verificación de fichas primarias y licencias Apache-2.0 de los 3 detectores de Opción C (`opcion_c_mediapipe.py`).
7. Evaluación de unión F ∪ P ∪ M y regla de desempate en A/B sobre datos sintéticos (`opcion_c_paso1.py`).
8. Coherencia aritmética y de veredicto de `opcion-c-paso0.json` y `opcion-c-sensibilidad.json` (§6.5, resultado negativo, 0 imágenes en disco).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

CARPETA = Path(__file__).resolve().parent
sys.path.insert(0, str(CARPETA))
import descargar_siglip2 as dsig  # noqa: E402
import opcion_c_mediapipe as oc  # noqa: E402
import opcion_c_paso1 as ocp1  # noqa: E402
import paso1_sensibilidad as p1  # noqa: E402


def _probar_wilson() -> None:
    li, ls = p1.wilson_95(227, 251)
    assert abs(li - 0.8617) <= 1e-4, f"Wilson LI inesperado: {li}"
    assert abs(ls - 0.9349) <= 1e-4, f"Wilson LS inesperado: {ls}"
    assert p1.wilson_95(0, 0) == (0.0, 1.0)


def _probar_evaluar_par() -> None:
    ceros = [0.0] * len(p1.CONSULTAS_SIGLIP2)
    q_cara = [0.0, 0.2, 0.0, 0.0, 0.0, 0.0, 0.0]
    regs = [
        {"verdad_ref": "positivo_cara_cabeza", "escala_px": "grande", "s_E": 0.05, "s_S": 0.20, "s_S_por_consulta": q_cara},
        {"verdad_ref": "positivo_cuerpo", "escala_px": "medio", "s_E": 0.35, "s_S": 0.00, "s_S_por_consulta": ceros},
        {"verdad_ref": "positivo_cuerpo", "escala_px": "pequeno", "s_E": 0.01, "s_S": 0.00, "s_S_por_consulta": ceros},
        {"verdad_ref": "negativo", "escala_px": "grande", "s_E": 0.02, "s_S": 0.00, "s_S_por_consulta": ceros},
        {"verdad_ref": "intermedio", "escala_px": "medio", "s_E": 0.50, "s_S": 0.00, "s_S_por_consulta": ceros},
    ]
    ev = p1._evaluar_par(regs, t_e=0.10, t_s=0.05)
    assert ev["positivos_total"] == 3
    assert ev["detectados_total"] == 2
    assert ev["detectados_cara_cabeza"] == 1
    assert ev["recall_total_solo_E"] == round(1 / 3, 4)
    assert ev["recall_total_solo_S"] == round(1 / 3, 4)
    assert ev["negativos_descartados"] == 0
    assert ev["intermedios_descartados"] == 1


def _probar_paso0() -> None:
    p0 = json.loads((CARPETA / "paso0-coste.json").read_text(encoding="utf-8"))
    assert p0["decision_paso_0"] == "parada_obligatoria_presupuesto_6_3"
    assert p0["tope_cpu_horas_con_25pct_margen"] == 3.0
    assert p0["originales_en_disco"] == 0


def _probar_sensibilidad() -> None:
    s = json.loads((CARPETA / "sensibilidad.json").read_text(encoding="utf-8"))
    assert s["hito"] == "F1-P1"
    assert s["semilla_referencia"] == 20261209
    assert s["referencia_validation"]["imagenes_seleccionadas"] == 2281
    assert len(s["rejilla"]["t_E"]) == 6
    assert len(s["rejilla"]["t_S"]) == 10
    assert len(s["rejilla_completa_A"]) == 60
    vb = s["verificacion_unica_en_B"]
    mb = vb["metricas_B"]
    li, ls = p1.wilson_95(mb["detectados_total"], mb["positivos_total"])
    assert mb["wilson_95_total"] == [li, ls]
    assert vb["pasa_paso_1_prima"] is False
    assert s["telemetria"]["completo"] is True
    assert s["telemetria"]["originales_en_disco"] == 0
    assert s["telemetria"]["recortes_en_disco"] == 0


def _probar_constantes_descarga() -> None:
    assert dsig.REVISION == "75de2d55ec2d0b4efc50b3e9ad70dba96a7b2fa2"
    assert len(dsig.SHA256_SAFETENSORS) == 64
    assert len(p1.CONSULTAS_SIGLIP2) == 7


def _probar_fichas_opcion_c() -> None:
    lics = oc.verificar_fichas_y_licencias()
    assert set(lics.keys()) == {"F", "P", "M"}
    for info in lics.values():
        assert info["licencia"] == "Apache-2.0"
        assert info["uso_comercial"] is True
        assert len(info["sha256"]) == 64


def _probar_evaluacion_opcion_c_sintetica() -> None:
    regs_a = [
        {"verdad_ref": "positivo_cara_cabeza", "escala_px": "grande", "s_F": 0.80, "s_P": 0.05, "s_M": 0.01},
        {"verdad_ref": "positivo_cuerpo", "escala_px": "medio", "s_F": 0.10, "s_P": 0.45, "s_M": 0.01},
        {"verdad_ref": "positivo_cuerpo", "escala_px": "pequeno", "s_F": 0.10, "s_P": 0.05, "s_M": 0.25},
        {"verdad_ref": "negativo", "escala_px": "grande", "s_F": 0.10, "s_P": 0.05, "s_M": 0.01},
    ]
    res = ocp1.elegir_en_A_y_verificar_en_B(regs_a, regs_a)
    ea = res["eleccion_en_A"]
    assert ea["regla"] == "cumple_097_en_A_min_descarte_negativos"
    # Desempate: umbrales más altos t_M=0.20, t_P=0.40, t_F=0.7
    assert (ea["t_F_elegido"], ea["t_P_elegido"], ea["t_M_elegido"]) == (0.7, 0.40, 0.20)
    assert ea["metricas_A"]["recall_total"] == 1.0
    assert ea["metricas_A"]["tasa_descarte_negativos"] == 0.0


def _probar_informes_opcion_c() -> None:
    p0c = json.loads((CARPETA / "opcion-c-paso0.json").read_text(encoding="utf-8"))
    assert p0c["decision_paso_0_doble_prima"] == "pasa_a_paso_1_doble_prima"
    assert p0c["coste_medido"]["cabe_con_25pct_margen"] is True
    assert p0c["muestra_coste"]["n_muestra"] == 50

    sc = json.loads((CARPETA / "opcion-c-sensibilidad.json").read_text(encoding="utf-8"))
    assert sc["hito"] == "F1-P1"
    assert sc["semilla_referencia"] == 20261209
    assert len(sc["rejilla_completa_A"]) == 125
    vb = sc["verificacion_unica_en_B"]
    mb = vb["metricas_B"]
    li, ls = p1.wilson_95(mb["detectados_total"], mb["positivos_total"])
    assert mb["wilson_95_total"] == [li, ls]
    assert vb["pasa_paso_1_doble_prima"] is False
    assert vb["aplicar_al_paquete_en_este_paso"] is False
    assert sc["telemetria"]["completo"] is True
    assert sc["telemetria"]["originales_en_disco"] == 0
    assert sc["telemetria"]["recortes_en_disco"] == 0


def main() -> int:
    dir_salida = Path(sys.argv[1]) if len(sys.argv) > 1 else CARPETA.parent / "salida" / "receta-privacidad-owlv2-humo"
    dir_salida.mkdir(parents=True, exist_ok=True)
    pruebas = [
        _probar_wilson,
        _probar_evaluar_par,
        _probar_paso0,
        _probar_sensibilidad,
        _probar_constantes_descarga,
        _probar_fichas_opcion_c,
        _probar_evaluacion_opcion_c_sintetica,
        _probar_informes_opcion_c,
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
        "consultas_siglip2": len(p1.CONSULTAS_SIGLIP2),
        "pares_rejilla_ab": len(p1.REJILLA_TE) * len(p1.REJILLA_TS),
        "ternas_rejilla_opcion_c": len(ocp1.REJILLA_TF) * len(ocp1.REJILLA_TP) * len(ocp1.REJILLA_TM),
    }
    (dir_salida / "metricas.json").write_text(
        json.dumps({"metricas": metricas}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return 0 if fallos == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
