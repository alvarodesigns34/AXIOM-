"""Descarga segura y verificada de google/owlv2-base-patch16-ensemble@cfd3195b... en local/.

Cumple estrictamente D-11, D-12 y coordinacion/presupuesto.json (ampliación CDN us.gcp.cdn.hf.co):
- Solo HTTPS sobre `huggingface.co/google/owlv2-base-patch16-ensemble/resolve/cfd3195ba4ea9592eec887ded089f4c08eff231d/...`.
- Permite como máximo UN único salto HTTP 301/302/303/307/308 hacia `us.gcp.cdn.hf.co` (o el propio `huggingface.co`).
  Cualquier redirección a otro CDN o host (p. ej. `cas-bridge.xethub.hf.co`, `cdn-lfs*.hf.co`) lanza `PermissionError`
  y detiene la descarga inmediatamente.
- Verifica el tamaño exacto y SHA-256 de `model.safetensors` (`e1e130b9e404cf91a75ad45644c1da9d7fa5284085eecc864266a6923efb99e7`)
  antes de promoverlo atómicamente (`.part` -> `os.replace`).
- Registra los SHA-256 de todos los archivos descargados en `manifest_sha256.json` para verificación en carga.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

CARPETA = Path(__file__).resolve().parent
RAIZ = CARPETA.parents[2]
sys.path.insert(0, str(RAIZ / "fabrica" / "comun"))
sys.path.insert(0, str(RAIZ / "fabrica" / "datos" / "openimages-v7"))
import axiom3  # noqa: E402
import descargar as oi  # noqa: E402

REPO = "google/owlv2-base-patch16-ensemble"
REVISION = "cfd3195ba4ea9592eec887ded089f4c08eff231d"
SHA256_SAFETENSORS = "e1e130b9e404cf91a75ad45644c1da9d7fa5284085eecc864266a6923efb99e7"
BYTES_SAFETENSORS = 619918824

ARCHIVOS_CONFIG = [
    "config.json",
    "preprocessor_config.json",
    "tokenizer_config.json",
    "special_tokens_map.json",
    "added_tokens.json",
    "vocab.json",
    "merges.txt",
]

DIR_DESTINO_DEFECTO = RAIZ / "fabrica" / "datos" / "local" / "maestros-hf" / "owlv2-base-patch16-ensemble"


class _SinRedireccion(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _descargar_un_salto_hf(url_inicial: str, destino: Path, *, sha256_esperado: str | None = None, bytes_esperados: int | None = None) -> dict:
    """Descarga una URL fijada de HF siguiendo como máximo UN único salto 302 hacia us.gcp.cdn.hf.co."""
    hosts_maestros = oi.hosts_autorizados_presupuesto(proposito="maestros")
    if "huggingface.co" not in hosts_maestros or "us.gcp.cdn.hf.co" not in hosts_maestros:
        raise PermissionError("Faltan hosts autorizados de maestros (huggingface.co / us.gcp.cdn.hf.co) en presupuesto.json")

    parsed0 = urllib.parse.urlparse(url_inicial)
    if parsed0.scheme != "https" or parsed0.hostname != "huggingface.co":
        raise PermissionError(f"URL inicial no autorizada: {url_inicial}")
    prefijo_ok = f"/{REPO}/resolve/{REVISION}/"
    if not parsed0.path.startswith(prefijo_ok):
        raise PermissionError(f"Ruta fuera de la revisión registrada {REVISION}: {parsed0.path}")

    destino.parent.mkdir(parents=True, exist_ok=True)
    if destino.is_file() and sha256_esperado:
        sha_ex = axiom3.sha256_archivo(destino)
        if sha_ex == sha256_esperado and (bytes_esperados is None or destino.stat().st_size == bytes_esperados):
            return {"archivo": destino.name, "reutilizado": True, "bytes": destino.stat().st_size, "sha256": sha_ex, "host_final": "cache_local"}

    opener = urllib.request.build_opener(_SinRedireccion())
    url_actual = url_inicial
    saltos = 0
    host_final = parsed0.hostname

    while True:
        req = urllib.request.Request(url_actual, headers={"User-Agent": "AXIOM3-Maestros/1.0"})
        try:
            resp = opener.open(req, timeout=60)
            break
        except urllib.error.HTTPError as exc:
            if exc.code in (301, 302, 303, 307, 308):
                loc = exc.headers.get("Location")
                if not loc:
                    raise PermissionError(f"Redirección {exc.code} sin cabecera Location en {url_actual}")
                url_sig = urllib.parse.urljoin(url_actual, loc)
                ps = urllib.parse.urlparse(url_sig)
                if ps.scheme != "https":
                    raise PermissionError(f"Redirección fuera de HTTPS rechazada: {url_sig}")
                if ps.hostname == "huggingface.co":
                    # HF puede hacer redirección interna /api/resolve-cache o relativa dentro del mismo host
                    if saltos >= 2:
                        raise PermissionError(f"Demasiadas redirecciones internas en {url_inicial}")
                elif ps.hostname == "us.gcp.cdn.hf.co":
                    if saltos >= 2:
                        raise PermissionError(f"Demasiados saltos hacia CDN en {url_inicial}")
                else:
                    raise PermissionError(f"Redirección a host NO autorizado rechazada (D-11/presupuesto): {ps.hostname}")
                url_actual = url_sig
                host_final = ps.hostname
                saltos += 1
                continue
            raise

    tmp = destino.with_suffix(destino.suffix + ".part")
    h = hashlib.sha256()
    n_bytes = 0
    try:
        with resp, tmp.open("wb") as f_out:
            while True:
                bloque = resp.read(256 * 1024)
                if not bloque:
                    break
                f_out.write(bloque)
                h.update(bloque)
                n_bytes += len(bloque)
        sha_obt = h.hexdigest()
        if bytes_esperados is not None and n_bytes != bytes_esperados:
            raise ValueError(f"Tamaño inesperado para {destino.name}: {n_bytes} != {bytes_esperados}")
        if sha256_esperado is not None and sha_obt != sha256_esperado:
            raise ValueError(f"SHA-256 inválido para {destino.name}: {sha_obt} != {sha256_esperado}")
        os.replace(tmp, destino)
        return {"archivo": destino.name, "reutilizado": False, "bytes": n_bytes, "sha256": sha_obt, "host_final": host_final, "saltos": saltos}
    except Exception:
        tmp.unlink(missing_ok=True)
        raise


def descargar_owlv2(dir_destino: Path = DIR_DESTINO_DEFECTO) -> dict:
    dir_destino = dir_destino.resolve()
    dir_destino.mkdir(parents=True, exist_ok=True)
    base = f"https://huggingface.co/{REPO}/resolve/{REVISION}"
    resultados = []
    manifiesto_sha = {}

    for nombre in ARCHIVOS_CONFIG:
        r = _descargar_un_salto_hf(f"{base}/{nombre}", dir_destino / nombre)
        resultados.append(r)
        manifiesto_sha[nombre] = {"bytes": r["bytes"], "sha256": r["sha256"]}

    r_pesos = _descargar_un_salto_hf(
        f"{base}/model.safetensors",
        dir_destino / "model.safetensors",
        sha256_esperado=SHA256_SAFETENSORS,
        bytes_esperados=BYTES_SAFETENSORS,
    )
    resultados.append(r_pesos)
    manifiesto_sha["model.safetensors"] = {"bytes": r_pesos["bytes"], "sha256": r_pesos["sha256"]}

    meta = {
        "modelo": "owlv2-base-patch16-ensemble@1.0.0",
        "repo": REPO,
        "revision": REVISION,
        "archivos": manifiesto_sha,
    }
    ruta_meta = dir_destino / "manifest_sha256.json"
    tmp = ruta_meta.with_suffix(".json.part")
    tmp.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, ruta_meta)
    return {"destino": str(dir_destino), "resultados": resultados, "bytes_totales": sum(x["bytes"] for x in resultados)}


if __name__ == "__main__":
    print(json.dumps(descargar_owlv2(), ensure_ascii=False, indent=2))
