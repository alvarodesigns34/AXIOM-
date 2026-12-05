"""Proyección residual y objetivos T2 de CPU, incluidos en el humo de F0."""
from dataclasses import dataclass
import hashlib
import json

import numpy as np
from onnx import helper

from calibracion import probabilidades
from exportacion import grafo, normalizacion, tensor
from metodos import l2
from receta import axiom3


@dataclass
class Adaptador:
    a: np.ndarray
    b: np.ndarray
    entrenar_a: bool = True
    a_identidad: bool = False

    def aplicar(self, x):
        x = l2(x)
        h = x if self.a_identidad else x @ self.a
        return l2(x + h @ self.b)


def inicializar(dimension, rango, semilla, *, proyeccion=False):
    if not 1 <= rango <= dimension or (proyeccion and rango != dimension):
        raise ValueError("Dimensiones de adaptador inválidas")
    rng = np.random.default_rng(semilla)
    a = np.eye(dimension, dtype=np.float32) if proyeccion else (
        rng.normal(0, 1 / np.sqrt(dimension), (dimension, rango)).astype(np.float32)
    )
    return Adaptador(a, np.zeros((rango, dimension), dtype=np.float32),
                     entrenar_a=not proyeccion, a_identidad=proyeccion)


def pares_por_instancia(etiquetas, grupos, sesiones, semilla):
    """Pares CPU deterministas. Un positivo requiere dos sesiones del mismo objeto."""
    etiquetas, grupos, sesiones = map(np.asarray, (etiquetas, grupos, sesiones))
    if not (etiquetas.ndim == grupos.ndim == sesiones.ndim == 1
            and len(etiquetas) == len(grupos) == len(sesiones)):
        raise ValueError("Se necesita clase, instancia y sesión por vista")
    por_objeto = {grupo: np.flatnonzero(grupos == grupo) for grupo in np.unique(grupos)}
    if any(len(np.unique(etiquetas[idx])) != 1 for idx in por_objeto.values()):
        raise ValueError("Una instancia física no puede tener dos categorías")
    rng = np.random.default_rng(semilla)
    pares, positivos = [], []
    for grupo, idx in por_objeto.items():
        izquierda = int(rng.choice(idx))
        clase = etiquetas[izquierda]
        otras_sesiones = idx[sesiones[idx] != sesiones[izquierda]]
        if not len(otras_sesiones):
            continue
        pares.append((izquierda, int(rng.choice(otras_sesiones))))
        positivos.append(True)
        for alternativas in ((grupos != grupo) & (etiquetas == clase), etiquetas != clase):
            indices = np.flatnonzero(alternativas)
            if len(indices):
                pares.append((izquierda, int(rng.choice(indices))))
                positivos.append(False)
    if not positivos or all(positivos):
        raise ValueError("Faltan pares positivos multisesión o ejemplos negativos")
    return np.array(pares), np.array(positivos)


def alinear_logits(logits, clases_maestro, clases_estudiante):
    """Alinea logits por identificadores de taxonomía, nunca por dimensión sola."""
    logits = np.asarray(logits, dtype=np.float32)
    if (logits.ndim != 2 or logits.shape[1] != len(clases_maestro)
            or len(set(clases_maestro)) != len(clases_maestro)
            or len(set(clases_estudiante)) != len(clases_estudiante)
            or set(clases_maestro) != set(clases_estudiante) or not np.isfinite(logits).all()):
        raise ValueError("Vocabularios o logits de destilación incompatibles")
    posicion = {clase: i for i, clase in enumerate(clases_maestro)}
    return logits[:, [posicion[clase] for clase in clases_estudiante]]


def _metrica(z, pares, positivos, margen):
    i, j = np.asarray(pares).T
    coseno = np.einsum("ij,ij->i", z[i], z[j])
    perdidas = np.where(positivos, 1 - coseno, np.maximum(0, coseno - margen))
    pesos = np.where(positivos, -1.0, coseno > margen) / len(i)
    gradiente = np.zeros_like(z)
    np.add.at(gradiente, i, pesos[:, None] * z[j])
    np.add.at(gradiente, j, pesos[:, None] * z[i])
    return perdidas.mean(), gradiente


def _contrastiva(z, etiquetas, temperatura):
    if not 0 < temperatura or len(z) > 256:
        raise ValueError("La contrastiva requiere temperatura positiva y lote de hasta 256")
    diagonal = np.eye(len(z), dtype=bool)
    positivas = (etiquetas[:, None] == etiquetas[None, :]) & ~diagonal
    cuenta = positivas.sum(axis=1)
    validas = cuenta > 0
    if not validas.any():
        raise ValueError("El lote necesita pares positivos")
    logits = z @ z.T / temperatura
    logits[diagonal] = -np.inf
    probs = probabilidades(logits)
    deseadas = positivas / np.maximum(cuenta, 1)[:, None]
    perdida = -(deseadas[validas] * np.log(np.maximum(probs[validas], 1e-12))).sum(axis=1).mean()
    dg = (probs - deseadas) * validas[:, None] / (validas.sum() * temperatura)
    return perdida, (dg + dg.T) @ z


def _destilacion(z, logits_maestro, lectura, temperatura):
    if logits_maestro.shape != (len(z), lectura.shape[1]) or not 0 < temperatura:
        raise ValueError("La destilación requiere logits de la misma taxonomía y temperatura positiva")
    if not np.isfinite(logits_maestro).all():
        raise ValueError("Logits de maestro no finitos")
    objetivos = probabilidades(logits_maestro, temperatura)
    actual = probabilidades(z @ lectura, temperatura)
    perdida = -(objetivos * np.log(np.maximum(actual, 1e-12))).sum(axis=1).mean()
    gradiente = (actual - objetivos) @ lectura.T / (len(z) * temperatura)
    return perdida, gradiente


def paso(adaptador, x, objetivo, tasa=0.1, anclaje=0.01):
    """Un paso con anclaje a la representación base. No abre paquetes ni modelos."""
    x = l2(x)
    a, b = adaptador.a, adaptador.b
    h = x if adaptador.a_identidad else x @ a
    v = x + h @ b
    norma = np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-8)
    z = v / norma
    tipo, parametros = objetivo[0], objetivo[1:]
    funciones = {"metrica": _metrica, "contrastiva": _contrastiva, "destilacion": _destilacion}
    perdida, dz = funciones[tipo](z, *parametros)
    perdida += anclaje * np.mean(np.sum((z - x)**2, axis=1))
    dz += 2 * anclaje * (z - x) / len(x)
    dv = (dz - z * (z * dz).sum(axis=1, keepdims=True)) / norma
    if adaptador.entrenar_a:
        a -= tasa * x.T @ (dv @ b.T)
    b -= tasa * h.T @ dv
    return float(perdida)


def fusionar_lora(pesos, a, b, alfa):
    """Convención PyTorch: A [r,in], B [out,r], W [out,in]."""
    pesos, a, b = [np.asarray(x, dtype=np.float32) for x in (pesos, a, b)]
    if not (a.ndim == b.ndim == pesos.ndim == 2 and a.shape[0] == b.shape[1] > 0
            and pesos.shape == (b.shape[0], a.shape[1]) and np.isfinite(alfa)):
        raise ValueError("Adaptador LoRA incompatible con la proyección")
    return pesos + (alfa / a.shape[0]) * (b @ a)


def fusionar_qv(qkv, lora_q, lora_v, alfa):
    """Prepara pesos QKV fusionados conservando K byte a byte."""
    qkv = np.asarray(qkv, dtype=np.float32)
    if qkv.ndim != 2 or not qkv.shape[0] or qkv.shape[0] % 3:
        raise ValueError("Se espera una proyección fusionada [Q; K; V]")
    q, k, v = np.split(qkv, 3, axis=0)
    return np.concatenate((fusionar_lora(q, *lora_q, alfa), k, fusionar_lora(v, *lora_v, alfa)))


def identificar(padre, sha_pesos, interfaz):
    datos = json.dumps([padre, sha_pesos, interfaz], sort_keys=True, separators=(",", ":"), allow_nan=False)
    return "adaptador-cls-v1-" + hashlib.sha256(datos.encode()).hexdigest()[:32]


def exportar_adaptador(ruta, adaptador, padre):
    d = adaptador.a.shape[0]
    nodos = normalizacion("cls", "x", "entrada")
    inicializadores = [tensor("b", adaptador.b), tensor("epsilon", np.array([1e-8]))]
    origen = "x"
    if not adaptador.a_identidad:
        nodos.append(helper.make_node("MatMul", ["x", "a"], ["h"]))
        inicializadores.append(tensor("a", adaptador.a))
        origen = "h"
    nodos.extend([
        helper.make_node("MatMul", [origen, "b"], ["delta"]),
        helper.make_node("Add", ["x", "delta"], ["residual"]),
    ])
    nodos.extend(normalizacion("residual", "vector", "salida"))
    grafo(ruta, "adaptador_residual", d, d, nodos, inicializadores, salida="vector")
    sha = axiom3.sha256_archivo(ruta)
    interfaz = {"entrada": "CLS crudo", "salida": "L2(L2(CLS) + L2(CLS)AB)", "dimension": d}
    if adaptador.a_identidad:
        interfaz["salida"] = "L2(L2(CLS) + L2(CLS)B)"
    return {"padre": padre, "espacio": identificar(padre, sha, interfaz), "sha256": sha, "interfaz": interfaz}
