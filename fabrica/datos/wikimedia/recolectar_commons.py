"""Recolector verificable de fotos y vídeos reales públicos de Wikimedia Commons.

Reglas estrictas:
- Consulta la API primaria oficial de Wikimedia Commons (`commons.wikimedia.org/w/api.php`).
- Acepta únicamente licencias comerciales abiertas leídas en `extmetadata.LicenseShortName`:
  CC0, Public domain, CC BY 2.0, CC BY 3.0, CC BY 4.0, CC BY-SA 2.0/3.0/4.0.
- Rechaza explícitamente NC, ND, Fair use, Copyrighted y cualquier título/descripción con personas,
  rostros, matrículas, documentos o armas.
- Guarda todos los binarios únicamente en `local/commons/` (ignorado por git) y genera manifiestos
  reproducibles con SHA-256, dHash, autor, URL primaria y licencia verificada.
- Separa `pool` (entrenamiento/revisión) y `reservado` (evaluación ciega) por archivo y dHash sin fuga.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from io import BytesIO
from pathlib import Path

from PIL import Image

RAIZ = Path(__file__).resolve().parents[3]
SALIDA_LOCAL = RAIZ / "local" / "commons"
FOTOS_DIR = SALIDA_LOCAL / "fotos"
VIDEOS_DIR = SALIDA_LOCAL / "videos"
MANIFIESTO_FOTOS = SALIDA_LOCAL / "manifiesto_fotos.json"
MANIFIESTO_VIDEOS = SALIDA_LOCAL / "manifiesto_videos.json"

UA = "AXIOM-ResearchBot/1.0 (https://github.com/alvarodesigns34/AXIOM-; contacto-investigacion-civil)"

LICENCIAS_PERMITIDAS = {
    "cc0",
    "public domain",
    "cc by 2.0",
    "cc by 3.0",
    "cc by 4.0",
    "cc by-sa 2.0",
    "cc by-sa 3.0",
    "cc by-sa 4.0",
    "cc-by-2.0",
    "cc-by-3.0",
    "cc-by-4.0",
    "cc-by-sa-2.0",
    "cc-by-sa-3.0",
    "cc-by-sa-4.0",
    "pd",
}

PALABRAS_PROHIBIDAS = re.compile(
    r"\b(person|people|man|woman|boy|girl|child|face|portrait|selfie|crowd|human|actor|actress|"
    r"passport|id card|credit card|license plate|number plate|gun|rifle|pistol|weapon|military|"
    r"army|soldier|police|nude|naked|wedding|couple|family|singer|player|politician)\b",
    re.IGNORECASE,
)

# Clases prioritarias: incluye los pares más confusos de T4 v2 + objetos cotidianos clave + desconocidos/fondos reales.
CONSULTAS_CLASES: list[tuple[str, list[str]]] = [
    ("horno", ["kitchen oven appliance door", "built-in electric oven kitchen"]),
    ("microondas", ["microwave oven kitchen counter", "microwave oven appliance"]),
    ("hervidor", ["electric kettle water boiler", "stainless steel electric kettle"]),
    ("tetera", ["ceramic teapot tea pot", "cast iron teapot"]),
    ("jarra", ["glass water pitcher carafe", "ceramic pitcher jug"]),
    ("naranja", ["fresh orange fruit citrus", "ripe orange fruit table"]),
    ("limon", ["fresh yellow lemon fruit", "lemon citrus fruit"]),
    ("mesa", ["wooden dining table furniture", "coffee table interior"]),
    ("mando", ["television remote control", "tv remote control buttons"]),
    ("cuenco", ["ceramic bowl kitchen", "wooden salad bowl"]),
    ("taza", ["ceramic coffee mug cup", "porcelain tea cup saucer"]),
    ("botella", ["glass water bottle table", "plastic drinking bottle"]),
    ("copa", ["empty wine glass goblet", "crystal wine glass"]),
    ("teclado", ["computer keyboard desk", "mechanical keyboard keys"]),
    ("raton", ["computer mouse desk", "wireless optical computer mouse"]),
    ("portatil", ["laptop computer open desk", "notebook laptop computer"]),
    ("monitor", ["computer monitor screen desk", "desktop lcd monitor"]),
    ("televisor", ["flat screen television living room", "smart tv living room"]),
    ("silla", ["wooden chair furniture", "office chair furniture"]),
    ("sofa", ["living room sofa couch", "fabric sofa furniture"]),
    ("lampara", ["desk lamp lighting", "table lamp shade"]),
    ("plato", ["ceramic dinner plate empty", "white porcelain plate"]),
    ("libro", ["hardcover book table", "stack of books library"]),
    ("reloj", ["wall clock analog round", "alarm clock desk"]),
    ("gafas", ["eyeglasses spectacles frame", "reading glasses table"]),
    ("boligrafo", ["ballpoint pen desk", "fountain pen writing"]),
    ("tijeras", ["metal scissors shears", "office scissors tool"]),
    ("martillo", ["claw hammer tool wood", "carpenter hammer tool"]),
    ("taladro", ["cordless electric drill tool", "power drill workshop"]),
    ("guitarra", ["acoustic guitar wood", "electric guitar instrument"]),
    ("planta", ["potted houseplant indoor plant", "succulent flower pot"]),
    ("mochila", ["backpack bag fabric", "school backpack"]),
    ("zapato", ["leather dress shoe", "running sneaker shoe"]),
    ("paraguas", ["open umbrella rain", "folding umbrella"]),
    ("manzana", ["red apple fruit", "green apple fruit"]),
    ("platano", ["yellow banana fruit", "bunch of bananas"]),
    ("pan", ["loaf of bread bakery", "sliced bread loaf"]),
    ("sarten", ["frying pan skillet kitchen", "cast iron skillet pan"]),
    ("cuchara", ["metal tablespoon spoon", "wooden kitchen spoon"]),
    ("tenedor", ["stainless steel dinner fork", "metal fork cutlery"]),
    ("cuchillo_cocina", ["chef kitchen knife blade", "kitchen knife cutting"]),
    ("cafetera", ["espresso coffee maker machine", "moka pot coffee maker"]),
    ("batidora", ["kitchen blender appliance", "stand mixer kitchen"]),
    ("ventilador", ["electric desk fan blades", "standing electric fan"]),
    ("snowboard", ["snowboard winter sport board", "snowboard equipment snow"]),
    ("esquis", ["pair of alpine skis", "downhill skis equipment"]),
    ("sandwich", ["club sandwich plate", "cheese sandwich bread"]),
    ("perrito_caliente", ["hot dog bun sausage", "hot dog mustard"]),
    # Negativos reales (fuera de las 90 clases: sombras, reflejos, superficies, objetos OOV)
    ("desconocido", [
        "shadow on white wall sunlight",
        "empty wooden table surface",
        "sunlight reflection floor window",
        "metal house keys keyring",
        "electrical wall outlet socket",
        "wooden door handle knob",
        "metal padlock lock",
        "ceramic floor tiles texture",
        "stapler office desk",
        "usb flash drive stick",
        "light switch wall",
        "eyeglasses case closed",
    ]),
]

CONSULTAS_VIDEOS: list[tuple[str, str]] = [
    ("pendulo", "simple pendulum oscillation motion"),
    ("rampa_bola", "inclined plane ball rolling physics"),
    ("mesa_objetos", "stop motion objects table"),
    ("luz_sombras", "shadow moving sunlight timelapse wall"),
    ("engranajes_movimiento", "mechanical gears clockwork motion"),
    ("trafico_lejano", "street traffic intersection timelapse"),
]


def api_get(params: dict[str, str]) -> dict:
    url = "https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def licencia_valida(meta: dict) -> tuple[bool, str, str]:
    short = (meta.get("LicenseShortName", {}) or {}).get("value", "").strip()
    lurl = (meta.get("LicenseUrl", {}) or {}).get("value", "").strip()
    norm = short.lower().replace("_", " ").strip()
    if "nc" in norm or "nd" in norm or "copyright" in norm or "fair" in norm:
        return False, short, lurl
    ok = norm in LICENCIAS_PERMITIDAS or norm.startswith("cc0") or norm.startswith("cc by ") or norm.startswith("cc by-sa ") or norm.startswith("public domain")
    return ok, short, lurl


def dhash_hex(im: Image.Image) -> str:
    g = im.convert("L").resize((9, 8), Image.Resampling.BILINEAR)
    px = list(g.getdata())
    bits = 0
    for y in range(8):
        row = y * 9
        for x in range(8):
            bits = (bits << 1) | (1 if px[row + x] > px[row + x + 1] else 0)
    return f"{bits:016x}"


def descargar_bytes(url: str, max_bytes: int) -> bytes | None:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            cl = resp.headers.get("Content-Length")
            if cl and int(cl) > max_bytes:
                return None
            data = resp.read(max_bytes + 1)
            if len(data) > max_bytes or len(data) < 2000:
                return None
            return data
    except Exception:
        return None


def buscar_fotos_clase(clase: str, queries: list[str], objetivo: int, vistos_sha: set[str], vistos_dhash: set[str]) -> list[dict]:
    encontradas: list[dict] = []
    vistos_titulos: set[str] = set()
    for q in queries:
        if len(encontradas) >= objetivo:
            break
        try:
            data = api_get({
                "action": "query",
                "format": "json",
                "generator": "search",
                "gsrnamespace": "6",
                "gsrsearch": f"{q} filetype:bitmap",
                "gsrlimit": "22",
                "prop": "imageinfo",
                "iiprop": "url|size|mime|extmetadata",
                "iiurlwidth": "640",
            })
        except Exception as e:
            print(f"[aviso] búsqueda {clase}/{q}: {e}", flush=True)
            time.sleep(0.5)
            continue

        pages = list((data.get("query", {}) or {}).get("pages", {}).values())
        pages.sort(key=lambda p: p.get("title", ""))
        for page in pages:
            if len(encontradas) >= objetivo:
                break
            title = page.get("title", "")
            if not title or title in vistos_titulos:
                continue
            vistos_titulos.add(title)
            ii = (page.get("imageinfo") or [None])[0]
            if not ii:
                continue
            mime = ii.get("mime", "")
            if mime not in ("image/jpeg", "image/png", "image/webp"):
                continue
            w, h = int(ii.get("width", 0) or 0), int(ii.get("height", 0) or 0)
            if min(w, h) < 220 or max(w, h) / max(1, min(w, h)) > 2.4:
                continue
            meta = ii.get("extmetadata") or {}
            ok_lic, lic_short, lic_url = licencia_valida(meta)
            if not ok_lic:
                continue
            desc = (meta.get("ImageDescription", {}) or {}).get("value", "")
            cats = (meta.get("Categories", {}) or {}).get("value", "")
            texto_comprobar = f"{title} {desc} {cats}"
            if PALABRAS_PROHIBIDAS.search(texto_comprobar):
                continue

            thumb_url = ii.get("thumburl") or ii.get("url")
            if not thumb_url:
                continue
            raw = descargar_bytes(thumb_url, max_bytes=2_500_000)
            if not raw:
                continue
            try:
                with Image.open(BytesIO(raw)) as im_raw:
                    im = im_raw.convert("RGB")
                    if min(im.size) < 160:
                        continue
                    dh = dhash_hex(im)
                    if dh in vistos_dhash:
                        continue
                    buf = BytesIO()
                    im.save(buf, format="JPEG", quality=90, optimize=True)
                    jpg = buf.getvalue()
            except Exception:
                continue

            sha = hashlib.sha256(jpg).hexdigest()
            if sha in vistos_sha:
                continue
            vistos_sha.add(sha)
            vistos_dhash.add(dh)

            fname = f"{clase}_{sha[:12]}.jpg"
            out_path = FOTOS_DIR / fname
            out_path.write_bytes(jpg)
            autor = re.sub(r"<[^>]+>", "", (meta.get("Artist", {}) or {}).get("value", "")).strip()[:120]
            encontradas.append({
                "id": f"wc:{sha[:16]}",
                "clase_fuente": clase,
                "titulo_commons": title,
                "archivo": str(out_path.relative_to(RAIZ)),
                "sha256": sha,
                "dhash": dh,
                "ancho": im.size[0],
                "alto": im.size[1],
                "licencia": lic_short,
                "licencia_url": lic_url,
                "fuente_url": ii.get("descriptionurl") or f"https://commons.wikimedia.org/wiki/{urllib.parse.quote(title)}",
                "autor": autor or "Wikimedia Commons",
                "consulta": q,
            })
            time.sleep(0.12)
    return encontradas


def buscar_videos_reales() -> list[dict]:
    videos: list[dict] = []
    vistos: set[str] = set()
    for tema, q in CONSULTAS_VIDEOS:
        try:
            data = api_get({
                "action": "query",
                "format": "json",
                "generator": "search",
                "gsrnamespace": "6",
                "gsrsearch": f"{q} filetype:video",
                "gsrlimit": "15",
                "prop": "imageinfo",
                "iiprop": "url|size|mime|duration|extmetadata",
            })
        except Exception as e:
            print(f"[aviso] vídeo {tema}: {e}", flush=True)
            continue
        pages = list((data.get("query", {}) or {}).get("pages", {}).values())
        pages.sort(key=lambda p: p.get("title", ""))
        for page in pages:
            title = page.get("title", "")
            if not title or title in vistos:
                continue
            ii = (page.get("imageinfo") or [None])[0]
            if not ii:
                continue
            mime = ii.get("mime", "")
            if not mime.startswith("video/") and mime != "application/ogg":
                continue
            size = int(ii.get("size", 0) or 0)
            dur = float(ii.get("duration", 0) or 0)
            if size <= 0 or size > 18_000_000 or dur < 2.0 or dur > 45.0:
                continue
            meta = ii.get("extmetadata") or {}
            ok_lic, lic_short, lic_url = licencia_valida(meta)
            if not ok_lic:
                continue
            desc = (meta.get("ImageDescription", {}) or {}).get("value", "")
            if PALABRAS_PROHIBIDAS.search(f"{title} {desc}"):
                continue
            vurl = ii.get("url")
            if not vurl:
                continue
            raw = descargar_bytes(vurl, max_bytes=18_000_000)
            if not raw:
                continue
            sha = hashlib.sha256(raw).hexdigest()
            ext = ".webm" if "webm" in mime or title.lower().endswith(".webm") else ".ogv" if "ogg" in mime or title.lower().endswith(".ogv") else ".mp4"
            out = VIDEOS_DIR / f"{tema}_{sha[:10]}{ext}"
            out.write_bytes(raw)
            vistos.add(title)
            autor = re.sub(r"<[^>]+>", "", (meta.get("Artist", {}) or {}).get("value", "")).strip()[:120]
            videos.append({
                "id": f"wcv:{sha[:14]}",
                "tema": tema,
                "titulo_commons": title,
                "archivo": str(out.relative_to(RAIZ)),
                "sha256": sha,
                "bytes": len(raw),
                "duracion_s": round(dur, 2),
                "mime": mime,
                "licencia": lic_short,
                "licencia_url": lic_url,
                "fuente_url": ii.get("descriptionurl") or f"https://commons.wikimedia.org/wiki/{urllib.parse.quote(title)}",
                "autor": autor or "Wikimedia Commons",
            })
            print(f"[video] OK {tema}: {title} ({dur:.1f}s, {len(raw)/1e6:.2f} MB, {lic_short})", flush=True)
            break
    return videos


def main() -> None:
    FOTOS_DIR.mkdir(parents=True, exist_ok=True)
    VIDEOS_DIR.mkdir(parents=True, exist_ok=True)

    fotos_existentes: list[dict] = []
    if MANIFIESTO_FOTOS.exists():
        fotos_existentes = json.loads(MANIFIESTO_FOTOS.read_text(encoding="utf-8")).get("items", [])

    vistos_sha = {r["sha256"] for r in fotos_existentes}
    vistos_dhash = {r["dhash"] for r in fotos_existentes}
    por_clase_actual: dict[str, int] = {}
    for r in fotos_existentes:
        por_clase_actual[r["clase_fuente"]] = por_clase_actual.get(r["clase_fuente"], 0) + 1

    todas = list(fotos_existentes)
    for clase, queries in CONSULTAS_CLASES:
        objetivo_total = 48 if clase == "desconocido" else 10
        faltan = max(0, objetivo_total - por_clase_actual.get(clase, 0))
        if faltan == 0:
            continue
        nuevas = buscar_fotos_clase(clase, queries, faltan, vistos_sha, vistos_dhash)
        todas.extend(nuevas)
        print(f"[fotos] {clase:18s}: +{len(nuevas)} (total clase={por_clase_actual.get(clase, 0) + len(nuevas)})", flush=True)

    # División limpia y determinista por clase: ~45 % para `reservado` (evaluación ciega) y ~55 % para `pool` (revisión/entrenamiento).
    # Garantiza 0 archivos y 0 dHash compartidos entre `pool` y `reservado`.
    por_clase_items: dict[str, list[dict]] = {}
    for item in todas:
        por_clase_items.setdefault(item["clase_fuente"], []).append(item)

    for clase, items in por_clase_items.items():
        items.sort(key=lambda r: r["sha256"])
        n_res = max(2, round(len(items) * 0.45)) if len(items) >= 4 else max(1, len(items) // 2)
        for idx, item in enumerate(items):
            item["particion"] = "reservado" if idx < n_res else "pool"

    MANIFIESTO_FOTOS.write_text(json.dumps({
        "fuente": "Wikimedia Commons (API primaria oficial)",
        "fecha": "2026-12-07",
        "total": len(todas),
        "pool": sum(1 for x in todas if x["particion"] == "pool"),
        "reservado": sum(1 for x in todas if x["particion"] == "reservado"),
        "clases": sorted(por_clase_items.keys()),
        "items": todas,
    }, indent=2, ensure_ascii=False), encoding="utf-8")

    videos = buscar_videos_reales()
    MANIFIESTO_VIDEOS.write_text(json.dumps({
        "fuente": "Wikimedia Commons (API primaria oficial)",
        "fecha": "2026-12-07",
        "total": len(videos),
        "items": videos,
    }, indent=2, ensure_ascii=False), encoding="utf-8")

    print(
        f"COMPLETADO: {len(todas)} fotos reales ({sum(1 for x in todas if x['particion']=='pool')} pool, "
        f"{sum(1 for x in todas if x['particion']=='reservado')} reservado) y {len(videos)} vídeos reales.",
        flush=True,
    )


if __name__ == "__main__":
    main()
