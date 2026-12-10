"""Cliente de la fábrica: llama a la ruta «fabrica» de la Edge Function axiom (Mistral como profesor).

El token se lee de local/t6/.fabrica_token (fuera de git). Cada respuesta queda en caché local por huella para no
volver a pagar la misma consulta, y el servidor impone su propio tope (fabrica_cap_microusd) y el global.
"""
from __future__ import annotations

import hashlib
import json
import os
import ssl
import time
import urllib.error
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[3]
URL = "https://waywemumfoperzdxzmxm.supabase.co/functions/v1/axiom"
CACHE = RAIZ / "local" / "t6" / "profesor_cache"
REGISTRO = RAIZ / "local" / "t6" / "profesor_registro.jsonl"


def _contexto_ssl() -> ssl.SSLContext:
    ca = os.environ.get("SSL_CERT_FILE") or ("/root/.ccr/ca-bundle.crt" if Path("/root/.ccr/ca-bundle.crt").exists() else None)
    return ssl.create_default_context(cafile=ca) if ca else ssl.create_default_context()


def consultar(modo: str, tarea, imagenes: list[str] | None = None, modelo: str = "mistral-small-2603", reintentos: int = 4) -> dict:
    cuerpo = {"modo": modo, "modelo": modelo, "tarea": tarea if isinstance(tarea, str) or modo in ("informe", "agente") else json.dumps(tarea, ensure_ascii=False)}
    if imagenes:
        cuerpo["imagenes"] = imagenes
    datos = json.dumps(cuerpo, ensure_ascii=False).encode("utf-8")
    huella = hashlib.sha256(datos).hexdigest()
    CACHE.mkdir(parents=True, exist_ok=True)
    cache = CACHE / f"{huella}.json"
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))
    token = (RAIZ / "local" / "t6" / ".fabrica_token").read_text().strip()
    ultimo = None
    for intento in range(reintentos):
        peticion = urllib.request.Request(URL, data=datos, method="POST", headers={
            "content-type": "application/json", "x-axiom-action": "fabrica", "x-axiom-fabrica": token})
        try:
            with urllib.request.urlopen(peticion, timeout=180, context=_contexto_ssl()) as r:
                respuesta = json.loads(r.read().decode("utf-8"))
            cache.write_text(json.dumps(respuesta, ensure_ascii=False), encoding="utf-8")
            with REGISTRO.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"t": time.time(), "modo": modo, "modelo": modelo, "coste": respuesta.get("cost"),
                                    "uso": respuesta.get("usage"), "gastado": respuesta.get("spent"), "tope": respuesta.get("cap")}) + "\n")
            return respuesta
        except urllib.error.HTTPError as e:
            cuerpo_error = e.read().decode("utf-8", "replace")
            ultimo = f"HTTP {e.code}: {cuerpo_error[:300]}"
            if e.code == 429 and "agotado" in cuerpo_error:
                raise RuntimeError(ultimo)
            # Deterministas: un corte por longitud o un rechazo del proveedor (4xx) no se arreglan reintentando.
            if '"finish":"length"' in cuerpo_error or '"providerStatus":4' in cuerpo_error or (400 <= e.code < 500 and e.code != 429):
                raise RuntimeError(ultimo)
            time.sleep(8 * (intento + 1))
        except Exception as e:  # red
            ultimo = repr(e)
            time.sleep(5 * (intento + 1))
    raise RuntimeError(f"Fábrica sin respuesta: {ultimo}")


if __name__ == "__main__":
    r = consultar("vocabulario", [{"id": "/m/02jvh9", "en": "Mug"}, {"id": "/m/04yx4", "en": "Man"}])
    print(json.dumps(r, ensure_ascii=False, indent=1))
