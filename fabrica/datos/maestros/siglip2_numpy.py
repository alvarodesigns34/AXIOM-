"""Inferencia local CPU en NumPy puro (float32 estricto) para SigLIP2 ViT-B/16 224 (big_vision NPZ).

Cumple estrictamente `claude-20261204-f1-decisiones-antigravity.md` §4:
- Carga exclusivamente desde `siglip2_b16_224.npz` con `np.load(..., allow_pickle=False)` verificando SHA-256.
- Extrae una caché local sin compresión solo de la torre de imagen (~330 MB, fuera de git) para mantener la
  memoria RSS < 600 MB y la carga < 1 s.
- Tokenizador Gemma (`gemma_tokenizer.model`, SHA-256 verificado) con `sentencepiece`, `lower`, `bos="no"`,
  `eos="sticky"` (`eos_id=1`, `pad_id=0`), `length=64`.
- Sin `torch`, sin `transformers`, sin código descargado ni `trust_remote_code`, sin hosts nuevos.
"""
from __future__ import annotations

import math
import os
import sys
from pathlib import Path

import numpy as np
from PIL import Image

CARPETA = Path(__file__).resolve().parent
RAIZ = CARPETA.parents[2]
sys.path.insert(0, str(RAIZ / "fabrica" / "comun"))
import axiom3  # noqa: E402

SHA256_SIGLIP2_NPZ = "74abfd2488a01f78c1cce5a38861dc929ea42aeabe8f622eaaa60ddfffeaad4e"
SHA256_TOKENIZER = "6969e64047744a44bb3abfb5c50f8de0f7ed8b571d5444426ef931f651d1a0ef"
TAM_IMAGEN = 224
PATCH = 16
SEQLEN_TXT = 64
EPS_LN = np.float32(1e-6)
C_HALF = np.float32(0.5)
C_ONE = np.float32(1.0)
C_GELU = np.float32(0.044715)
SQRT_2_OVER_PI = np.float32(math.sqrt(2.0 / math.pi))


def _layernorm(x: np.ndarray, scale: np.ndarray, bias: np.ndarray) -> np.ndarray:
    media = x.mean(axis=-1, keepdims=True, dtype=np.float32)
    diff = x - media
    var = (diff * diff).mean(axis=-1, keepdims=True, dtype=np.float32)
    return diff * (C_ONE / np.sqrt(var + EPS_LN)) * scale + bias


def _gelu_approx(x: np.ndarray) -> np.ndarray:
    return C_HALF * x * (C_ONE + np.tanh(SQRT_2_OVER_PI * (x + C_GELU * (x * x * x))))


def _mhsa(
    q_in: np.ndarray,
    kv_in: np.ndarray,
    wq: np.ndarray,
    bq: np.ndarray,
    wk: np.ndarray,
    bk: np.ndarray,
    wv: np.ndarray,
    bv: np.ndarray,
    wo: np.ndarray,
    bo: np.ndarray,
) -> np.ndarray:
    """MultiHeadDotProductAttention (Flax) en float32 estricto."""
    b, lq, d = q_in.shape
    lkv = kv_in.shape[1]
    h, dh = bq.shape
    q = (q_in @ wq).reshape(b, lq, h, dh) + bq
    k = (kv_in @ wk).reshape(b, lkv, h, dh) + bk
    v = (kv_in @ wv).reshape(b, lkv, h, dh) + bv

    qt = np.transpose(q, (0, 2, 1, 3))
    kt = np.transpose(k, (0, 2, 3, 1))
    vt = np.transpose(v, (0, 2, 1, 3))

    escala = np.float32(1.0 / math.sqrt(dh))
    att = (qt @ kt) * escala
    att -= att.max(axis=-1, keepdims=True)
    np.exp(att, out=att)
    att /= att.sum(axis=-1, keepdims=True)

    out = np.transpose(att @ vt, (0, 2, 1, 3)).reshape(b, lq, h * dh)
    return out @ wo + bo


def _mlp(x: np.ndarray, w0: np.ndarray, b0: np.ndarray, w1: np.ndarray, b1: np.ndarray) -> np.ndarray:
    return _gelu_approx(x @ w0 + b0) @ w1 + b1


def _l2_norm(x: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(x, axis=-1, keepdims=True)
    return x / np.maximum(n, np.float32(1e-12))


def _preparar_cache_torre_imagen(ruta_npz: Path, ruta_cache: Path, *, sha_npz_esperado: str = SHA256_SIGLIP2_NPZ) -> Path:
    """Extrae únicamente la torre de imagen (~330 MB sin compresión) con verificación SHA-256 obligatoria (D-12)."""
    import json

    ruta_meta = ruta_cache.with_suffix(".sha256.json")
    if ruta_cache.is_file() and ruta_meta.is_file():
        try:
            meta = json.loads(ruta_meta.read_text(encoding="utf-8"))
            if (
                meta.get("origen_npz_sha256") == sha_npz_esperado
                and meta.get("cache_sha256")
                and axiom3.sha256_archivo(ruta_cache) == meta["cache_sha256"]
            ):
                return ruta_cache
        except (OSError, json.JSONDecodeError, ValueError):
            pass

    claves_img = {}
    with np.load(ruta_npz, allow_pickle=False) as z:
        for k in z.files:
            if k in ("params/t", "params/b") or k.startswith("params/img/"):
                claves_img[k] = np.ascontiguousarray(z[k], dtype=np.float32)
    tmp = ruta_cache.with_suffix(".tmp.npz")
    np.savez(tmp, **claves_img)
    sha_cache = axiom3.sha256_archivo(tmp)
    os.replace(tmp, ruta_cache)
    tmp_meta = ruta_meta.with_suffix(".json.part")
    tmp_meta.write_text(
        json.dumps({"origen_npz_sha256": sha_npz_esperado, "cache_sha256": sha_cache}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    os.replace(tmp_meta, ruta_meta)
    return ruta_cache


class SigLIP2NumPy:
    """Maestro SigLIP 2 ViT-B/16 224 en NumPy CPU float32 con pesos verificados por SHA-256."""

    def __init__(
        self,
        ruta_npz: Path,
        ruta_tokenizer: Path,
        *,
        verificar_sha256: bool = True,
        sha256_tokenizer_esperado: str | None = SHA256_TOKENIZER,
    ) -> None:
        ruta_npz = ruta_npz.resolve()
        ruta_tokenizer = ruta_tokenizer.resolve()
        if verificar_sha256:
            sha_npz = axiom3.sha256_archivo(ruta_npz)
            if sha_npz != SHA256_SIGLIP2_NPZ:
                raise ValueError(f"SHA-256 inesperado para siglip2_b16_224.npz: {sha_npz}")
            if sha256_tokenizer_esperado:
                sha_tok = axiom3.sha256_archivo(ruta_tokenizer)
                if sha_tok != sha256_tokenizer_esperado:
                    raise ValueError(f"SHA-256 inesperado para tokenizador ({ruta_tokenizer.name}): {sha_tok}")

        import sentencepiece as spm

        self.sp = spm.SentencePieceProcessor()
        self.sp.Load(str(ruta_tokenizer))
        self._ruta_npz = ruta_npz

        ruta_cache_img = _preparar_cache_torre_imagen(
            ruta_npz,
            ruta_npz.parent / "siglip2_b16_224_img_only.npz",
            sha_npz_esperado=SHA256_SIGLIP2_NPZ,
        )
        with np.load(ruta_cache_img, allow_pickle=False) as z:
            self.t_scale = np.float32(math.exp(float(z["params/t"].ravel()[0])))
            self.b_bias = np.float32(float(z["params/b"].ravel()[0]))

            self.img_patch_w = np.ascontiguousarray(z["params/img/embedding/kernel"].reshape(PATCH * PATCH * 3, 768), dtype=np.float32)
            self.img_patch_b = np.ascontiguousarray(z["params/img/embedding/bias"], dtype=np.float32)
            self.img_pos = np.ascontiguousarray(z["params/img/pos_embedding"], dtype=np.float32)
            self.img_blocks = self._extraer_bloques(z, "params/img/Transformer/encoderblock")
            self.img_ln_s = np.ascontiguousarray(z["params/img/Transformer/encoder_norm/scale"], dtype=np.float32)
            self.img_ln_b = np.ascontiguousarray(z["params/img/Transformer/encoder_norm/bias"], dtype=np.float32)
            self.map_probe = np.ascontiguousarray(z["params/img/MAPHead_0/probe"], dtype=np.float32)
            self.map_attn = (
                np.ascontiguousarray(z["params/img/MAPHead_0/MultiHeadDotProductAttention_0/query/kernel"].reshape(768, 768), dtype=np.float32),
                np.ascontiguousarray(z["params/img/MAPHead_0/MultiHeadDotProductAttention_0/query/bias"], dtype=np.float32),
                np.ascontiguousarray(z["params/img/MAPHead_0/MultiHeadDotProductAttention_0/key/kernel"].reshape(768, 768), dtype=np.float32),
                np.ascontiguousarray(z["params/img/MAPHead_0/MultiHeadDotProductAttention_0/key/bias"], dtype=np.float32),
                np.ascontiguousarray(z["params/img/MAPHead_0/MultiHeadDotProductAttention_0/value/kernel"].reshape(768, 768), dtype=np.float32),
                np.ascontiguousarray(z["params/img/MAPHead_0/MultiHeadDotProductAttention_0/value/bias"], dtype=np.float32),
                np.ascontiguousarray(z["params/img/MAPHead_0/MultiHeadDotProductAttention_0/out/kernel"].reshape(768, 768), dtype=np.float32),
                np.ascontiguousarray(z["params/img/MAPHead_0/MultiHeadDotProductAttention_0/out/bias"], dtype=np.float32),
            )
            self.map_ln_s = np.ascontiguousarray(z["params/img/MAPHead_0/LayerNorm_0/scale"], dtype=np.float32)
            self.map_ln_b = np.ascontiguousarray(z["params/img/MAPHead_0/LayerNorm_0/bias"], dtype=np.float32)
            self.map_mlp = (
                np.ascontiguousarray(z["params/img/MAPHead_0/MlpBlock_0/Dense_0/kernel"], dtype=np.float32),
                np.ascontiguousarray(z["params/img/MAPHead_0/MlpBlock_0/Dense_0/bias"], dtype=np.float32),
                np.ascontiguousarray(z["params/img/MAPHead_0/MlpBlock_0/Dense_1/kernel"], dtype=np.float32),
                np.ascontiguousarray(z["params/img/MAPHead_0/MlpBlock_0/Dense_1/bias"], dtype=np.float32),
            )

    @staticmethod
    def _extraer_bloques(z, prefijo: str) -> list[dict]:
        bloques = []
        n = int(z[f"{prefijo}/LayerNorm_0/scale"].shape[0])
        for i in range(n):
            bloques.append(
                {
                    "ln0_s": np.ascontiguousarray(z[f"{prefijo}/LayerNorm_0/scale"][i], dtype=np.float32),
                    "ln0_b": np.ascontiguousarray(z[f"{prefijo}/LayerNorm_0/bias"][i], dtype=np.float32),
                    "ln1_s": np.ascontiguousarray(z[f"{prefijo}/LayerNorm_1/scale"][i], dtype=np.float32),
                    "ln1_b": np.ascontiguousarray(z[f"{prefijo}/LayerNorm_1/bias"][i], dtype=np.float32),
                    "wq": np.ascontiguousarray(z[f"{prefijo}/MultiHeadDotProductAttention_0/query/kernel"][i].reshape(768, 768), dtype=np.float32),
                    "bq": np.ascontiguousarray(z[f"{prefijo}/MultiHeadDotProductAttention_0/query/bias"][i], dtype=np.float32),
                    "wk": np.ascontiguousarray(z[f"{prefijo}/MultiHeadDotProductAttention_0/key/kernel"][i].reshape(768, 768), dtype=np.float32),
                    "bk": np.ascontiguousarray(z[f"{prefijo}/MultiHeadDotProductAttention_0/key/bias"][i], dtype=np.float32),
                    "wv": np.ascontiguousarray(z[f"{prefijo}/MultiHeadDotProductAttention_0/value/kernel"][i].reshape(768, 768), dtype=np.float32),
                    "bv": np.ascontiguousarray(z[f"{prefijo}/MultiHeadDotProductAttention_0/value/bias"][i], dtype=np.float32),
                    "wo": np.ascontiguousarray(z[f"{prefijo}/MultiHeadDotProductAttention_0/out/kernel"][i].reshape(768, 768), dtype=np.float32),
                    "bo": np.ascontiguousarray(z[f"{prefijo}/MultiHeadDotProductAttention_0/out/bias"][i], dtype=np.float32),
                    "m_w0": np.ascontiguousarray(z[f"{prefijo}/MlpBlock_0/Dense_0/kernel"][i], dtype=np.float32),
                    "m_b0": np.ascontiguousarray(z[f"{prefijo}/MlpBlock_0/Dense_0/bias"][i], dtype=np.float32),
                    "m_w1": np.ascontiguousarray(z[f"{prefijo}/MlpBlock_0/Dense_1/kernel"][i], dtype=np.float32),
                    "m_b1": np.ascontiguousarray(z[f"{prefijo}/MlpBlock_0/Dense_1/bias"][i], dtype=np.float32),
                }
            )
        return bloques

    def tokenizar(self, texto: str) -> np.ndarray:
        """lower + Gemma SentencePiece bos='no', eos='sticky' (eos=1, pad=0), length=64 (exacto a big_vision)."""
        eos_id = int(self.sp.eos_id())
        pad_id = int(self.sp.pad_id())
        toks = list(self.sp.EncodeAsIds(texto.lower())) + [eos_id]
        if len(toks) > SEQLEN_TXT:
            toks = toks[: SEQLEN_TXT - 1] + [toks[-1]]
        elif len(toks) < SEQLEN_TXT:
            toks = toks + [pad_id] * (SEQLEN_TXT - len(toks))
        return np.asarray(toks, dtype=np.int32)

    def codificar_textos(self, textos: list[str], *, tam_lote: int = 32) -> np.ndarray:
        """Calcula embeddings L2-normalizados (N, 768) cargando la torre de texto una sola vez."""
        ids_todos = np.stack([self.tokenizar(t) for t in textos], axis=0)
        with np.load(self._ruta_npz, allow_pickle=False) as z:
            emb_tab = z["params/txt/Embed_0/embedding"]
            x_todos = np.ascontiguousarray(emb_tab[ids_todos], dtype=np.float32)
            del emb_tab
            pos = np.ascontiguousarray(z["params/txt/pos_embedding"], dtype=np.float32)
            bloques = self._extraer_bloques(z, "params/txt/Encoder_0/encoderblock")
            ln_s = np.ascontiguousarray(z["params/txt/Encoder_0/encoder_norm/scale"], dtype=np.float32)
            ln_b = np.ascontiguousarray(z["params/txt/Encoder_0/encoder_norm/bias"], dtype=np.float32)
            head_w = np.ascontiguousarray(z["params/txt/head/kernel"], dtype=np.float32)
            head_b = np.ascontiguousarray(z["params/txt/head/bias"], dtype=np.float32)

        salidas = []
        for ini in range(0, len(x_todos), tam_lote):
            x = x_todos[ini : ini + tam_lote] + pos
            for blk in bloques:
                y = _layernorm(x, blk["ln0_s"], blk["ln0_b"])
                x = x + _mhsa(y, y, blk["wq"], blk["bq"], blk["wk"], blk["bk"], blk["wv"], blk["bv"], blk["wo"], blk["bo"])
                y = _layernorm(x, blk["ln1_s"], blk["ln1_b"])
                x = x + _mlp(y, blk["m_w0"], blk["m_b0"], blk["m_w1"], blk["m_b1"])
            x = _layernorm(x, ln_s, ln_b)
            x = x[:, -1, :] @ head_w + head_b
            salidas.append(_l2_norm(x).astype(np.float32))
        return np.concatenate(salidas, axis=0)

    def codificar_prompts_por_clase(self, prompts_por_clase: dict[str, list[str]]) -> tuple[list[str], np.ndarray]:
        """Codifica múltiples prompts por clase y promedia sus embeddings L2-normalizados."""
        clases = sorted(prompts_por_clase)
        textos_planos: list[str] = []
        rangos: list[tuple[int, int]] = []
        for c in clases:
            ps = prompts_por_clase[c]
            ini = len(textos_planos)
            textos_planos.extend(ps)
            rangos.append((ini, len(textos_planos)))
        embs = self.codificar_textos(textos_planos)
        prototipos = []
        for ini, fin in rangos:
            proto = embs[ini:fin].mean(axis=0, keepdims=True)
            prototipos.append(_l2_norm(proto))
        return clases, np.concatenate(prototipos, axis=0).astype(np.float32)

    @staticmethod
    def preprocesar_imagen(im: Image.Image) -> np.ndarray:
        rgb = im.convert("RGB").resize((TAM_IMAGEN, TAM_IMAGEN), Image.Resampling.BILINEAR)
        return np.asarray(rgb, dtype=np.float32) * np.float32(2.0 / 255.0) - C_ONE

    def codificar_imagenes(self, imagenes: list[Image.Image]) -> np.ndarray:
        b = len(imagenes)
        imgs = np.stack([self.preprocesar_imagen(im) for im in imagenes], axis=0)
        g = TAM_IMAGEN // PATCH
        parches = imgs.reshape(b, g, PATCH, g, PATCH, 3).transpose(0, 1, 3, 2, 4, 5).reshape(b, g * g, PATCH * PATCH * 3)
        x = parches @ self.img_patch_w + self.img_patch_b + self.img_pos

        for blk in self.img_blocks:
            y = _layernorm(x, blk["ln0_s"], blk["ln0_b"])
            x = x + _mhsa(y, y, blk["wq"], blk["bq"], blk["wk"], blk["bk"], blk["wv"], blk["bv"], blk["wo"], blk["bo"])
            y = _layernorm(x, blk["ln1_s"], blk["ln1_b"])
            x = x + _mlp(y, blk["m_w0"], blk["m_b0"], blk["m_w1"], blk["m_b1"])

        x = _layernorm(x, self.img_ln_s, self.img_ln_b)
        probe = np.broadcast_to(self.map_probe, (b, 1, 768))
        x = _mhsa(probe, x, *self.map_attn)
        y = _layernorm(x, self.map_ln_s, self.map_ln_b)
        x = x + _mlp(y, *self.map_mlp)
        return _l2_norm(x[:, 0, :]).astype(np.float32)

    def logits_y_probabilidades(self, z_img: np.ndarray, z_txt: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Devuelve (logits SigLIP2, probabilidades sigmoide) de forma (B, C)."""
        logits = (z_img @ z_txt.T) * self.t_scale + self.b_bias
        probs = C_ONE / (C_ONE + np.exp(-np.clip(logits, np.float32(-40.0), np.float32(40.0))))
        return logits.astype(np.float32), probs.astype(np.float32)
