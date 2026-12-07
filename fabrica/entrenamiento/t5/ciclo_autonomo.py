"""Ciclo repetible y autónomo de mejora visual de AXIOM (sin etiquetado manual del usuario).

Fases orquestadas:
  1) seleccionar : evalúa el modelo activo sobre el pool real, detecta errores repetidos y elige casos informativos.
  2) entrenar    : prepara/actualiza datos certificados (Open Images T2-X + Wikimedia pool), contrasta etiquetas
                   de Mistral contra fuentes independientes (Commons + SigLIP 2), entrena y evalúa en escenas reservadas.
  3) aplicar     : comprueba compuerta de calidad (ganancia clara sin regresión) + SHA-256 + paridad 64/64,
                   guarda respaldo exacto de la versión previa y activa el candidato ganador en `public/models/`.
  4) revertir    : restaura byte a byte la versión previa desde el respaldo verificando SHA-256.
  5) estado      : muestra la versión activa, el historial de ciclos y si hay reversión disponible.

Reglas inviolables:
- Nunca toca `fabrica/evaluacion/sellado/`, `fabrica/evaluacion/local/`, CORe50 3/7/10/11 ni Open Images test.
- Nunca entrena ni calibra con `commons_reservado` ni `desarrollo_final`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[3]
T5_DIR = RAIZ / "fabrica" / "entrenamiento" / "t5"
LOCAL_T5 = RAIZ / "local" / "t5"
RESULTADOS_T5 = T5_DIR / "resultados"
RESPALDO_DIR = LOCAL_T5 / "respaldo_activo"
ESTADO_PATH = RESULTADOS_T5 / "estado_ciclo.json"
MANIFEST_ACTIVO = RAIZ / "public" / "models" / "cabeza-activa.json"
SRC_EXPERIMENTAL = RAIZ / "src" / "perception" / "experimental.ts"


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def cargar_estado() -> dict:
    if ESTADO_PATH.exists():
        return json.loads(ESTADO_PATH.read_text(encoding="utf-8"))
    return {"version_activa": "t4-cabeza-v2@2.0.0", "historial": [], "respaldo": None}


def guardar_estado(est: dict) -> None:
    RESULTADOS_T5.mkdir(parents=True, exist_ok=True)
    ESTADO_PATH.write_text(json.dumps(est, indent=2, ensure_ascii=False), encoding="utf-8")


def actualizar_published_ts(modelo_id: str, version: str, archivo: str) -> None:
    """Sincroniza la constante PUBLISHED de src/perception/experimental.ts con la cabeza activa."""
    import re
    contenido = SRC_EXPERIMENTAL.read_text(encoding="utf-8")
    nuevo_bloque = (
        f"export const PUBLISHED: {{url: string; names: string; id: string}} | null = {{\n"
        f"  url: 'models/cabezas/{archivo}',\n"
        f"  names: 'models/t4-clases-es.json',\n"
        f"  id: '{modelo_id}@{version}',\n"
        f"}};"
    )
    actualizado, n = re.subn(
        r"export const PUBLISHED: \{url: string; names: string; id: string\} \| null = \{[\s\S]*?\};",
        nuevo_bloque,
        contenido,
        count=1,
    )
    if n != 1:
        raise RuntimeError("No se encontró el bloque PUBLISHED en src/perception/experimental.ts.")
    SRC_EXPERIMENTAL.write_text(actualizado, encoding="utf-8")


def verificar_paridad_ts(cabeza_path: Path, paridad_path: Path) -> dict:
    """Verifica con Node y src/perception/prior.ts que TypeScript reproduce Python en los 64 vectores."""
    script = f"""
import {{readFileSync}} from 'node:fs';
import {{loadHead, suggest}} from './src/perception/prior.ts';
const headFile = JSON.parse(readFileSync({json.dumps(str(cabeza_path))}, 'utf8'));
const casos = JSON.parse(readFileSync({json.dumps(str(paridad_path))}, 'utf8'));
const head = await loadHead(headFile, {{espacio: headFile.espacio, taxonomia: '1.0.0'}});
let maxDiff = 0, exact = 0;
for (const c of casos) {{
  const out = suggest(head, new Float32Array(c.vector));
  const diff = Math.abs(out.score - c.score);
  if (diff > maxDiff) maxDiff = diff;
  if (out.best === c.best && out.classId === c.classId && diff < 1e-3) exact++;
}}
console.log(JSON.stringify({{total: casos.length, exactos: exact, maxDiff: Number(maxDiff.toExponential(3))}}));
if (exact !== casos.length) process.exit(2);
"""
    res = subprocess.run(["node", "-e", script], cwd=str(RAIZ), capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"Paridad Python<->TS falló: {res.stderr or res.stdout}")
    return json.loads(res.stdout.strip().splitlines()[-1])


def cmd_seleccionar() -> None:
    subprocess.run([sys.executable, str(T5_DIR / "diagnostico_y_vectorizacion.py")], cwd=str(RAIZ), check=True)


def cmd_entrenar() -> None:
    subprocess.run([sys.executable, str(T5_DIR / "entrenar_y_comparar.py")], cwd=str(RAIZ), check=True)


def cmd_aplicar(candidato_clave: str, forzar: bool = False) -> None:
    comp_path = RESULTADOS_T5 / "comparativa_candidatos_t5.json"
    if not comp_path.exists():
        raise FileNotFoundError("Primero ejecuta `entrenar` para generar comparativa_candidatos_t5.json.")
    comp = json.loads(comp_path.read_text(encoding="utf-8"))

    if candidato_clave != "t4_v3_con_mistral":
        raise ValueError("Solo se admite aplicar cabezas compatibles con el extractor publicado (`t4_v3_con_mistral`) mediante este comando seguro; los cambios de extractor requieren integración explícita.")

    variante = comp.get("t4_v3_variante_seleccionada_en_calibracion", "1B_t4_v3_con_mistral")
    base_res = comp["evaluacion_escenas_reservadas_wikimedia_208"]["0_t4_v2_actual"]
    cand_res = comp["evaluacion_escenas_reservadas_wikimedia_208"][variante]
    base_dev = comp["evaluacion_openimages_desarrollo_final_917"]["0_t4_v2_actual"]
    cand_dev = comp["evaluacion_openimages_desarrollo_final_917"][variante]

    # Compuerta de calidad automática (sin intervención del usuario)
    ganancia_reservado = cand_res["cobertura_fuerte"] - base_res["cobertura_fuerte"]
    delta_dev = cand_dev["cobertura_fuerte"] - base_dev["cobertura_fuerte"]
    pasa_compuerta = (
        ganancia_reservado >= 0.05
        and cand_res["precision_fuerte"] >= base_res["precision_fuerte"] - 0.02
        and cand_dev["precision_fuerte"] >= 0.88
        and delta_dev >= -0.04
    )
    if not pasa_compuerta and not forzar:
        raise RuntimeError(
            f"Compuerta de calidad rechazada ({variante}): ganancia_reservado={ganancia_reservado:+.4f}, "
            f"prec_res={cand_res['precision_fuerte']:.4f} (base {base_res['precision_fuerte']:.4f}), "
            f"prec_dev={cand_dev['precision_fuerte']:.4f}, delta_dev={delta_dev:+.4f}"
        )

    art = comp["artefactos"]["t4_v3_con_mistral"]
    src_head = RAIZ / art["ruta"]
    if sha256_file(src_head) != art["sha256"]:
        raise RuntimeError("SHA-256 del artefacto candidato no coincide con el registro.")

    paridad = verificar_paridad_ts(src_head, LOCAL_T5 / "paridad_t4v3_64.json")

    dst_head = RAIZ / "public" / "models" / "cabezas" / "t4-cabeza-v3-3.0.0.json"
    prev_head = RAIZ / "public" / "models" / "cabezas" / "t4-cabeza-v2-2.0.0.json"

    # Guardar respaldo exacto para reversión instantánea
    RESPALDO_DIR.mkdir(parents=True, exist_ok=True)
    respaldo_info = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "prev_head_ruta": str(prev_head.relative_to(RAIZ)),
        "prev_head_sha256": sha256_file(prev_head),
        "prev_modelo_id": "t4-cabeza-v2",
        "prev_version": "2.0.0",
        "prev_archivo": "t4-cabeza-v2-2.0.0.json",
        "prev_activa": json.loads(MANIFEST_ACTIVO.read_text(encoding="utf-8")) if MANIFEST_ACTIVO.exists() else None,
    }
    shutil.copy2(prev_head, RESPALDO_DIR / prev_head.name)
    shutil.copy2(src_head, dst_head)
    actualizar_published_ts("t4-cabeza-v3", "3.0.0", "t4-cabeza-v3-3.0.0.json")

    activa_doc = {
        "modelo_id": "t4-cabeza-v3",
        "version": "3.0.0",
        "variante": variante,
        "archivo": "t4-cabeza-v3-3.0.0.json",
        "sha256": art["sha256"],
        "espacio": "t3-dinov2s-q8-media-v1",
        "aplicada_en": respaldo_info["timestamp"],
        "paridad_ts": paridad,
        "metricas_reservado": cand_res,
        "metricas_desarrollo": cand_dev,
    }
    MANIFEST_ACTIVO.write_text(json.dumps(activa_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    est = cargar_estado()
    est["version_activa"] = "t4-cabeza-v3@3.0.0"
    est["respaldo"] = respaldo_info
    est["historial"].append({
        "accion": "aplicar",
        "en": respaldo_info["timestamp"],
        "version": "t4-cabeza-v3@3.0.0",
        "variante": variante,
        "sha256": art["sha256"],
        "paridad_ts": paridad,
        "ganancia_cobertura_reservado": round(ganancia_reservado, 4),
    })
    guardar_estado(est)
    print(json.dumps({"ok": True, "accion": "aplicar", "activa": activa_doc}, indent=2, ensure_ascii=False))


def cmd_revertir() -> None:
    est = cargar_estado()
    resp = est.get("respaldo")
    if not resp:
        raise RuntimeError("No hay ningún respaldo previo registrado para revertir.")
    backup_file = RESPALDO_DIR / Path(resp["prev_head_ruta"]).name
    if not backup_file.exists():
        raise FileNotFoundError(f"Falta archivo de respaldo: {backup_file}")
    if sha256_file(backup_file) != resp["prev_head_sha256"]:
        raise RuntimeError("El archivo de respaldo no supera la verificación SHA-256.")

    dst_prev = RAIZ / resp["prev_head_ruta"]
    shutil.copy2(backup_file, dst_prev)
    prev_id = resp.get("prev_modelo_id", "t4-cabeza-v2")
    prev_ver = resp.get("prev_version", "2.0.0")
    prev_file = resp.get("prev_archivo", "t4-cabeza-v2-2.0.0.json")
    actualizar_published_ts(prev_id, prev_ver, prev_file)
    if resp.get("prev_activa") is not None:
        MANIFEST_ACTIVO.write_text(json.dumps(resp["prev_activa"], indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    else:
        MANIFEST_ACTIVO.write_text(json.dumps({
            "modelo_id": prev_id,
            "version": prev_ver,
            "archivo": prev_file,
            "sha256": resp["prev_head_sha256"],
            "espacio": "t3-dinov2s-q8-media-v1",
            "revertida_en": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    est["version_activa"] = f"{prev_id}@{prev_ver}"
    est["historial"].append({
        "accion": "revertir",
        "en": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "restaurada": f"{prev_id}@{prev_ver}",
        "sha256": resp["prev_head_sha256"],
    })
    guardar_estado(est)
    print(json.dumps({"ok": True, "accion": "revertir", "version_activa": est["version_activa"]}, indent=2, ensure_ascii=False))


def main() -> None:
    p = argparse.ArgumentParser(description="Ciclo autónomo repetible de mejora visual AXIOM.")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("seleccionar")
    sub.add_parser("entrenar")
    ap = sub.add_parser("aplicar")
    ap.add_argument("candidato", nargs="?", default="t4_v3_con_mistral")
    ap.add_argument("--forzar", action="store_true")
    sub.add_parser("revertir")
    sub.add_parser("estado")
    args = p.parse_args()

    if args.cmd == "seleccionar":
        cmd_seleccionar()
    elif args.cmd == "entrenar":
        cmd_entrenar()
    elif args.cmd == "aplicar":
        cmd_aplicar(args.candidato, forzar=args.forzar)
    elif args.cmd == "revertir":
        cmd_revertir()
    elif args.cmd == "estado":
        print(json.dumps(cargar_estado(), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
