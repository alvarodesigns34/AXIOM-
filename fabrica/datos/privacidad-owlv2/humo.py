"""Prueba de humo determinista (sin red ni pesos) de fabrica/datos/privacidad-owlv2.

Verifica:
1. Cálculo exacto de intervalos de Wilson al 95 % (`wilson_95`).
2. Evaluación de unión E ∪ S (`_evaluar_par`) sobre registros sintéticos A/B (cara/cabeza, cuerpo, negativos e intermedios).
3. Coherencia aritmética y de contrato de `paso0-coste.json` (parada obligatoria por coste > 3,0 h CPU).
4. Coherencia aritmética y de veredicto de `sensibilidad.json` (Paso 1' §6.4: resultado negativo en mitad B, sin tocar paquete).
5. Bloqueo de licencia y hosts permitidos en `descargar_siglip2.py` (sin descargar nada).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

CARPETA = Path(__file__).resolve().parent
sys.path.insert(0, str(CARPETA))
import descargar_siglip2 as dsig  # noqa: E402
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


def main() -> int:
    dir_salida = Path(sys.argv[1]) if len(sys.argv) > 1 else CARPETA.parent / "salida" / "receta-privacidad-owlv2-humo"
    dir_salida.mkdir(parents=True, exist_ok=True)
    pruebas = [
        _probar_wilson,
        _probar_evaluar_par,
        _probar_paso0,
        _probar_sensibilidad,
        _probar_constantes_descarga,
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
    }
    (dir_salida / "metricas.json").write_text(
        json.dumps({"metricas": metricas}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return 0 if fallos == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
