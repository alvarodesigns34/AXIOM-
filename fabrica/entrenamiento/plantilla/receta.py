"""Proveniencia y fichas reproducibles para las recetas del carril codex."""
import importlib.metadata
import json
import platform
import subprocess
import sys
from pathlib import Path

from jsonschema import Draft202012Validator

RAIZ = Path(__file__).resolve().parents[3]
FABRICA = RAIZ / "fabrica"
ENTRENAMIENTO = FABRICA / "entrenamiento"
LOCAL = ENTRENAMIENTO / "local"
SALIDA = ENTRENAMIENTO / "salida"
REGISTRO = RAIZ / "coordinacion" / "registro" / "modelos"
SEMILLAS = (17, 29, 43, 61, 89)
OPSET = 17
ORT_WEB = "1.31.1"

sys.path.insert(0, str(FABRICA / "comun"))
import axiom3


def leer_json(ruta):
    return json.loads(Path(ruta).read_text(encoding="utf-8"))


def escribir_json(ruta, contenido):
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    temporal = ruta.with_suffix(ruta.suffix + ".tmp")
    temporal.write_text(
        json.dumps(contenido, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    temporal.replace(ruta)


def exigir_ruta(ruta, directorio):
    ruta = Path(ruta).resolve()
    if not ruta.is_relative_to(directorio.resolve()) or ruta == directorio.resolve():
        raise ValueError(f"{ruta}: se esperaba una ruta dentro de {directorio}")
    return ruta


def entorno(paquetes, semillas=SEMILLAS):
    def git(*args):
        return subprocess.check_output(["git", "-C", str(RAIZ), *args], text=True).strip()

    return {
        "commit": git("rev-parse", "HEAD"),
        "cambios_locales": bool(git("status", "--porcelain", "--untracked-files=normal")),
        "plataforma": platform.platform(),
        "arquitectura": platform.machine(),
        "python": platform.python_version(),
        "paquetes": {nombre: importlib.metadata.version(nombre) for nombre in paquetes},
        "semillas": list(semillas),
        "dispositivo": "cpu",
    }


def artefacto(ruta, formato, precision=None):
    ruta = Path(ruta).resolve()
    ficha = {
        "ruta": ruta.relative_to(RAIZ).as_posix(),
        "formato": formato,
        "bytes": ruta.stat().st_size,
        "sha256": axiom3.sha256_archivo(ruta),
    }
    if precision is not None:
        ficha["precision"] = precision
    return ficha


def verificar_archivo(ruta, ficha):
    if ruta.stat().st_size != ficha["bytes"] or axiom3.sha256_archivo(ruta) != ficha["sha256"]:
        raise ValueError(f"{ruta}: tamaño o SHA-256 distinto del registrado")


def escribir_ficha(ficha, publicar=False, directorio_local=SALIDA):
    """Valida antes de escribir. Las simulaciones se guardan fuera del registro."""
    esquema = leer_json(RAIZ / "coordinacion/contratos/modelo.schema.json")
    Draft202012Validator(esquema).validate(ficha)
    if ficha["carril"] != "codex" or ficha["estado"] not in {"experimento", "candidato"}:
        raise ValueError("Solo se pueden registrar experimentos o candidatos del carril codex")
    if (publicar or ficha["estado"] == "candidato") and not ficha["licencias"]["pesos"]["verificada"]:
        raise PermissionError("Verifica la licencia de los pesos en la fuente primaria")
    if ficha["estado"] == "candidato" and not ficha["artefactos"]:
        raise ValueError("Un candidato necesita artefactos identificados por SHA-256")
    for conjunto in ficha["licencias"]["datos"]:
        axiom3.exigir_uso(conjunto, "entrenamiento")
    nombre = f'codex-{ficha["id"]}-{ficha["version"]}.json'
    destino = REGISTRO / nombre if publicar else exigir_ruta(directorio_local / nombre, SALIDA)
    if publicar and destino.exists() and leer_json(destino) != ficha:
        raise FileExistsError(f"{destino}: versiona el modelo antes de cambiar una ficha existente")
    escribir_json(destino, ficha)
    return destino


def sesion_cpu(ruta):
    import onnxruntime as ort

    opciones = ort.SessionOptions()
    opciones.intra_op_num_threads = 1
    opciones.inter_op_num_threads = 1
    return ort.InferenceSession(str(ruta), opciones, providers=["CPUExecutionProvider"])
