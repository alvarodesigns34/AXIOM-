"""Arquitectura modular de ajuste fino parcial de DINOv2-S/14 para T3."""
from __future__ import annotations

import os
import sys
import tarfile
import tempfile
import types
from pathlib import Path

import torch
import torch.nn as nn
import torch.nn.functional as F

from datos_t3 import ENTRENAMIENTO, LOCAL, RAIZ, leer_json

sys.path.insert(0, str(ENTRENAMIENTO / "plantilla"))
sys.path.insert(0, str(ENTRENAMIENTO / "paridad"))
from exportar import FUENTE, SHA_FUENTE, Exportable  # noqa: E402
from receta import REGISTRO, axiom3, verificar_archivo  # noqa: E402

RUTA_FUENTE = LOCAL / f"dinov2-{FUENTE}.tar.gz"
RUTA_PESOS = LOCAL / "dinov2_vits14_pretrain.pth"
FICHA_OFICIAL = REGISTRO / "codex-dinov2s-oficial-1.0.0.json"


def _sdpa_forward(self, x):
    b, n, c = x.shape
    qkv = self.qkv(x).reshape(b, n, 3, self.num_heads, c // self.num_heads).permute(2, 0, 3, 1, 4)
    q, k, v = qkv.unbind(0)
    out = F.scaled_dot_product_attention(q, k, v)
    out = out.transpose(1, 2).reshape(b, n, c)
    return self.proj_drop(self.proj(out))


def activar_sdpa(backbone: nn.Module) -> None:
    """Sustituye la atención estándar por SDPA nativa de PyTorch (equivalencia numérica exacta)."""
    for bloque in backbone.blocks:
        bloque.attn.forward = types.MethodType(_sdpa_forward, bloque.attn)


def cargar_dinov2s_oficial(*, con_pesos: bool = True, usar_sdpa: bool = True) -> tuple[nn.Module, torch.Tensor]:
    """Carga el backbone oficial DINOv2-S/14 tras verificar fuente, licencia y SHA-256."""
    if axiom3.sha256_archivo(RUTA_FUENTE) != SHA_FUENTE:
        raise ValueError("El archivo fuente de DINOv2 no coincide con la revisión fijada")
    if con_pesos:
        ficha = leer_json(FICHA_OFICIAL)
        if not ficha["licencias"]["pesos"]["verificada"]:
            raise PermissionError("Los pesos oficiales deben estar verificados")
        verificar_archivo(RUTA_PESOS, ficha["artefactos"][0])

    os.environ["XFORMERS_DISABLED"] = "1"
    # Extrae a un directorio persistente en local/ para no reextraer en cada llamada.
    dir_codigo = LOCAL / f"dinov2-codigo-{FUENTE}"
    carpeta = dir_codigo / f"dinov2-{FUENTE}"
    if not (carpeta / "dinov2" / "hub" / "backbones.py").is_file():
        dir_codigo.mkdir(parents=True, exist_ok=True)
        with tarfile.open(RUTA_FUENTE, "r:gz") as archivo:
            archivo.extractall(dir_codigo, filter="data")
    if str(carpeta) not in sys.path:
        sys.path.insert(0, str(carpeta))

    from dinov2.hub.backbones import dinov2_vits14

    backbone = dinov2_vits14(pretrained=False).eval()
    if con_pesos:
        estado = torch.load(RUTA_PESOS, map_location="cpu", weights_only=True)
        backbone.load_state_dict(estado, strict=True)
    with torch.no_grad():
        vacio = torch.empty(1, 257, backbone.embed_dim)
        posiciones = backbone.interpolate_pos_encoding(vacio, 224, 224).clone()
    if usar_sdpa:
        activar_sdpa(backbone)
    return backbone, posiciones


class PrefijoDINOv2S(nn.Module):
    """Ejecuta patch_embed + pos_embed + primeros `n_congelados` bloques congelados."""

    def __init__(self, backbone: nn.Module, posiciones: torch.Tensor, n_congelados: int):
        super().__init__()
        self.patch_embed = backbone.patch_embed
        self.cls_token = backbone.cls_token
        self.register_buffer("posiciones", posiciones)
        self.bloques = nn.ModuleList(list(backbone.blocks[:n_congelados]))

    @torch.no_grad()
    def forward(self, pixeles: torch.Tensor) -> torch.Tensor:
        parches = self.patch_embed(pixeles)
        cls = self.cls_token.expand(pixeles.shape[0], -1, -1)
        tokens = torch.cat((cls, parches), dim=1) + self.posiciones
        for bloque in self.bloques:
            tokens = bloque(tokens)
        return tokens


class ColaDINOv2S(nn.Module):
    """Últimos bloques entrenables de DINOv2-S + norm + cabeza lineal compatible con cabeza.schema.json.

    La cabeza computa exactamente:
        x = L2(feat)
        s = x @ W^T + b
    que coincide 1-a-1 con `axiom3-cabeza-1` (sin capas ocultas adicionales).
    """

    def __init__(
        self,
        backbone: nn.Module,
        n_cache: int,
        n_entrenables: int,
        n_clases: int,
        *,
        extraccion: str = "media_parches",
        cabeza_coseno: bool = False,
        escala_inicial: float = 12.0,
        dropout_parches: float = 0.0,
        dropout_caracteristica: float = 0.0,
    ):
        super().__init__()
        total_bloques = len(backbone.blocks)
        if not (1 <= n_entrenables <= total_bloques - n_cache):
            raise ValueError(
                f"n_entrenables={n_entrenables} incompatible con n_cache={n_cache} y total={total_bloques}"
            )
        if extraccion not in {"media_parches", "cls"}:
            raise ValueError(f"Extracción no soportada por la app: {extraccion}")
        self.n_cache = n_cache
        self.n_entrenables = n_entrenables
        self.inicio_entrenable = total_bloques - n_entrenables
        self.extraccion = extraccion
        self.cabeza_coseno = cabeza_coseno
        self.dropout_parches = float(dropout_parches)
        self.dropout_caracteristica = float(dropout_caracteristica)

        # Bloques intermedios congelados entre n_cache y inicio_entrenable (si hay).
        self.bloques_congelados = nn.ModuleList(list(backbone.blocks[n_cache:self.inicio_entrenable]))
        for p in self.bloques_congelados.parameters():
            p.requires_grad_(False)

        # Últimos bloques entrenables y LayerNorm final.
        self.bloques_entrenables = nn.ModuleList(list(backbone.blocks[self.inicio_entrenable:]))
        self.norm = backbone.norm
        for p in self.bloques_entrenables.parameters():
            p.requires_grad_(True)
        for p in self.norm.parameters():
            p.requires_grad_(True)

        # Copia de referencia (ancla L2-SP) de los pesos preentrenados de la cola.
        self.ancla_cola = {
            nombre: p.detach().clone()
            for nombre, p in self.parametros_cola_con_nombre()
        }

        d = backbone.embed_dim
        self.peso_cabeza = nn.Parameter(torch.empty(n_clases, d))
        self.sesgo_cabeza = nn.Parameter(torch.zeros(n_clases))
        nn.init.normal_(self.peso_cabeza, mean=0.0, std=0.02)
        if cabeza_coseno:
            self.log_escala = nn.Parameter(torch.tensor(float(escala_inicial)).log())
        else:
            self.register_parameter("log_escala", None)

    def parametros_cola_con_nombre(self):
        for nombre, p in self.bloques_entrenables.named_parameters():
            yield f"bloques_entrenables.{nombre}", p
        for nombre, p in self.norm.named_parameters():
            yield f"norm.{nombre}", p

    def parametros_cabeza(self):
        params = [self.peso_cabeza, self.sesgo_cabeza]
        if self.log_escala is not None:
            params.append(self.log_escala)
        return params

    def inicializar_cabeza(self, w_np, b_np) -> None:
        """Inicializa la cabeza lineal con pesos y sesgos precalculados (p. ej. prototipos/ridge)."""
        with torch.no_grad():
            w_t = torch.as_tensor(w_np, dtype=torch.float32)
            b_t = torch.as_tensor(b_np, dtype=torch.float32)
            if self.cabeza_coseno:
                normas = w_t.norm(dim=1, keepdim=True).clamp(min=1e-6)
                self.peso_cabeza.copy_(w_t / normas)
                self.log_escala.copy_(normas.mean().clamp(min=1.0).log())
            else:
                self.peso_cabeza.copy_(w_t)
            self.sesgo_cabeza.copy_(b_t)

    def pesos_efectivos_cabeza(self) -> tuple[torch.Tensor, torch.Tensor]:
        """Devuelve (W [C, D], b [C]) efectivos para `s = L2(feat) @ W^T + b`."""
        if self.cabeza_coseno:
            escala = self.log_escala.exp().clamp(1.0, 60.0)
            w = F.normalize(self.peso_cabeza, dim=-1) * escala
        else:
            w = self.peso_cabeza
        return w, self.sesgo_cabeza

    def extraer_caracteristica(self, tokens_cache: torch.Tensor) -> torch.Tensor:
        """Propaga desde el bloque cacheado hasta el vector 384-d antes de L2."""
        x = tokens_cache
        if self.bloques_congelados:
            with torch.no_grad():
                for bloque in self.bloques_congelados:
                    x = bloque(x)
            x = x.detach()
        if self.training and self.dropout_parches > 0.0:
            # Descarta aleatoriamente una fracción de tokens de parche (conserva siempre CLS).
            b, n, _ = x.shape
            n_parches = n - 1
            mantener = max(16, int(round(n_parches * (1.0 - self.dropout_parches))))
            indices = torch.rand(b, n_parches, device=x.device).argsort(dim=1)[:, :mantener]
            indices_ord = indices.sort(dim=1).values + 1
            cls_idx = torch.zeros((b, 1), dtype=torch.long, device=x.device)
            idx = torch.cat((cls_idx, indices_ord), dim=1)
            x = torch.gather(x, 1, idx.unsqueeze(-1).expand(-1, -1, x.shape[-1]))
        for bloque in self.bloques_entrenables:
            x = bloque(x)
        x = self.norm(x)
        if self.extraccion == "cls":
            return x[:, 0]
        return x[:, 1:].mean(dim=1)

    def forward(self, tokens_cache: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        feat = self.extraer_caracteristica(tokens_cache)
        x = F.normalize(feat, dim=-1, eps=1e-8)
        if self.training and self.dropout_caracteristica > 0.0:
            x = F.dropout(x, p=self.dropout_caracteristica, training=True)
            x = F.normalize(x, dim=-1, eps=1e-8)
        w, b = self.pesos_efectivos_cabeza()
        logits = F.linear(x, w, b)
        return logits, feat

    def perdida_l2sp(self) -> torch.Tensor:
        """Regularización L2-SP respecto a los pesos preentrenados de DINOv2-S."""
        total = torch.zeros((), dtype=torch.float32)
        for nombre, p in self.parametros_cola_con_nombre():
            diff = p - self.ancla_cola[nombre]
            total = total + (diff * diff).sum()
        return total

    def estado_cola_backbone(self) -> dict[str, torch.Tensor]:
        """Devuelve un state_dict mapeado a los nombres originales del backbone DINOv2-S."""
        salida = {}
        for i, bloque in enumerate(self.bloques_entrenables):
            idx = self.inicio_entrenable + i
            for k, v in bloque.state_dict().items():
                salida[f"blocks.{idx}.{k}"] = v.detach().cpu().clone()
        for k, v in self.norm.state_dict().items():
            salida[f"norm.{k}"] = v.detach().cpu().clone()
        return salida


def reconstruir_backbone_ajustado(ruta_ckpt: Path, *, usar_sdpa: bool = False) -> tuple[nn.Module, dict]:
    """Fusiona el checkpoint oficial de DINOv2-S con los bloques ajustados en T3."""
    ckpt = torch.load(ruta_ckpt, map_location="cpu", weights_only=True)
    backbone, _ = cargar_dinov2s_oficial(con_pesos=True, usar_sdpa=usar_sdpa)
    estado = backbone.state_dict()
    for k, v in ckpt["cola_backbone"].items():
        if k not in estado:
            raise KeyError(f"Tensor inesperado en el checkpoint T3: {k}")
        estado[k] = v
    backbone.load_state_dict(estado, strict=True)
    backbone.eval()
    return backbone, ckpt
