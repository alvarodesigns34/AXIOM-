"""Ajusta confianza y abstención usando grupos de calibración disjuntos."""
from dataclasses import dataclass
from functools import lru_cache
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "evaluacion"))
import estadistica

PUNTUACIONES = ("maximo", "margen", "distancia", "incertidumbre")
CALIBRADORES = ("sigmoide", "temperatura", "isotonica")


def sigmoid(z):
    return 1 / (1 + np.exp(-np.clip(z, -40, 40)))


def probabilidades(logits, temperatura=1.0):
    p = np.exp((logits - logits.max(axis=1, keepdims=True)) / temperatura)
    return p / p.sum(axis=1, keepdims=True)


def puntuacion(logits, similitud, regla):
    if regla == "maximo":
        return logits.max(axis=1)
    if regla == "margen":
        dos = np.partition(logits, -2, axis=1)[:, -2:]
        return dos[:, 1] - dos[:, 0]
    if regla == "distancia":
        return similitud  # monotónica con la distancia coseno 1 − similitud
    if regla == "incertidumbre":
        p = probabilidades(logits)
        return 1 + np.sum(p * np.log(np.maximum(p, 1e-12)), axis=1) / np.log(p.shape[1])
    raise ValueError(f"Puntuación desconocida: {regla}")


def pesos_grupo(grupos):
    _, ids, n = np.unique(grupos, return_inverse=True, return_counts=True)
    pesos = 1.0 / n[ids]
    return pesos / pesos.mean()


def _isotonica(puntos, y, peso):
    x, indice = np.unique(puntos, return_inverse=True)
    masas = np.bincount(indice, weights=peso)
    exitos = np.bincount(indice, weights=y * peso)
    pila = []
    for i, (n, suma) in enumerate(zip(masas, exitos, strict=True)):
        pila.append((i, i + 1, n, suma))
        while len(pila) > 1 and pila[-2][3] / pila[-2][2] > pila[-1][3] / pila[-1][2]:
            b, a = pila.pop(), pila.pop()
            pila.append((a[0], b[1], a[2] + b[2], a[3] + b[3]))
    ys = np.empty(len(x))
    for inicio, fin, n, suma in pila:
        ys[inicio:fin] = suma / n
    return {"x": x.tolist(), "y": ys.tolist()}


def _sigmoide(puntos, y, peso):
    matriz = np.column_stack((np.ones(len(y)), puntos))
    coef = np.zeros(2)
    penalizacion = np.diag([0.1, 0.1])
    for _ in range(25):
        p = sigmoid(matriz @ coef)
        gradiente = matriz.T @ (peso * (p - y)) + penalizacion @ coef
        hessiana = matriz.T @ (matriz * (peso * p * (1 - p))[:, None]) + penalizacion
        paso = np.linalg.solve(hessiana, gradiente)
        # Amortiguación para entradas con escalas muy distintas.
        coef -= paso / max(1.0, np.linalg.norm(paso) / 2)
        if np.linalg.norm(paso) < 1e-8:
            break
    return {"a": float(coef[0]), "b": float(coef[1])}


def confianza(tipo, parametros, logits, puntos):
    if tipo == "sigmoide":
        return sigmoid(parametros["a"] + parametros["b"] * puntos)
    if tipo == "isotonica":
        return np.interp(puntos, parametros["x"], parametros["y"])
    if tipo == "temperatura":
        return probabilidades(logits, parametros["temperatura"]).max(axis=1)
    raise ValueError(f"Calibrador desconocido: {tipo}")


def ajustar_confianza(tipo, logits, puntos, y, grupos, peso_mezcla=None):
    pesos = pesos_grupo(grupos)
    if peso_mezcla is not None:
        # Plan 0.5.0: el calibrador se ajusta con la misma mezcla con la que se mide (35/49/16).
        pesos = pesos * peso_mezcla
        pesos = pesos / pesos.mean()
    if tipo == "sigmoide":
        return _sigmoide(puntos, y, pesos)
    if tipo == "isotonica":
        return _isotonica(puntos, y, pesos)
    if tipo == "temperatura":
        candidatos = np.geomspace(0.125, 16, 25)
        perdidas = []
        for t in candidatos:
            p = np.clip(probabilidades(logits, t).max(axis=1), 1e-7, 1 - 1e-7)
            perdidas.append(-np.average(np.where(y, np.log(p), np.log1p(-p)), weights=pesos))
        return {"temperatura": float(candidatos[np.argmin(perdidas)])}
    raise ValueError(f"Calibrador desconocido: {tipo}")


@lru_cache(maxsize=2)
def _multiplicidades(k, repeticiones, semilla):
    """La resiembra conserva la referencia. Dos matrices acotadas reutilizan los sorteos."""
    p = np.full(k, 1 / k)
    rng = np.random.default_rng(semilla)
    pesos = np.empty((repeticiones, k), dtype=np.uint16)
    for inicio in range(0, repeticiones, 32):
        bloque = rng.multinomial(k, p, size=min(32, repeticiones - inicio))
        if bloque.max() > np.iinfo(pesos.dtype).max:
            raise ValueError("Multiplicidad agrupada fuera del rango")
        pesos[inicio:inicio + len(bloque)] = bloque
    pesos.flags.writeable = False
    return pesos


def intervalo(numerador, denominador, grupos, repeticiones=10000, semilla=12345):
    _, ids = np.unique(grupos, return_inverse=True)
    k = int(ids.max()) + 1 if len(ids) else 0
    if not k or not denominador.any():
        return [0.0, 0.0]
    a = np.bincount(ids, weights=numerador)
    b = np.bincount(ids, weights=denominador)
    resultados = []
    rng = np.random.default_rng(semilla)
    p = np.full(k, 1 / k)
    # Cuando k es grande, conserva el modo por bloques sin reservar una matriz completa.
    cache = _multiplicidades(k, repeticiones, semilla) if k * repeticiones * 2 <= 128_000_000 else None
    for inicio in range(0, repeticiones, 64):
        n = min(64, repeticiones - inicio)
        bloque = rng.multinomial(k, p, size=n) if cache is None else cache[inicio:inicio + n]
        pesos = bloque.astype(np.float64)
        total = pesos @ b
        resultados.extend(np.divide(pesos @ a, total, out=np.zeros_like(total), where=total > 0))
    return np.quantile(resultados, [0.025, 0.975]).tolist()


def umbral(puntos, aciertos, grupos, soporte, criterios, *, minimo_grupos=1, pesos=None):
    """Elige máxima emisión factible. Una clase sin soporte se abstiene.

    Con `pesos` (plan 0.5.0), la precisión y el Wilson usan los recuentos ponderados por la mezcla y el tamaño
    efectivo, igual que el filtro interno de `metricas.medir`. El soporte mínimo sigue contando filas reales."""
    if len(puntos) < soporte:
        return None
    orden = np.argsort(-puntos, kind="stable")
    s = puntos[orden].astype(np.float64)
    acumulados = np.cumsum(aciertos[orden])
    if pesos is not None:
        w = np.asarray(pesos, dtype=np.float64)[orden]
        w_acum, w2_acum, wc_acum = np.cumsum(w), np.cumsum(w * w), np.cumsum(w * aciertos[orden])
    grupos_vistos = set()
    ultimo = None
    for i, j in enumerate(orden):
        grupos_vistos.add(grupos[j])
        if i + 1 < len(s) and s[i] == s[i + 1]:
            continue
        n = i + 1
        if n < soporte or len(grupos_vistos) < minimo_grupos:
            continue
        if pesos is None:
            correctos, n_prec, prec = int(acumulados[i]), n, acumulados[i] / n
        else:
            prec = wc_acum[i] / w_acum[i]
            n_prec = w_acum[i] ** 2 / w2_acum[i]
            correctos = prec * n_prec
        if (prec >= criterios["min_precision"]
                and estadistica.wilson(correctos, n_prec)[0] >= criterios["min_wilson_precision"]):
            mejor = s[i] if n == len(s) else (s[i] + s[i + 1]) / 2
            if n < len(s) and mejor <= s[i + 1]:
                mejor = s[i]
            # Los conjuntos son anidados. Conservamos el mayor conjunto factible.
            if n == len(s):
                return float(mejor)
            ultimo = float(mejor)
    return ultimo


@dataclass(frozen=True)
class Politica:
    puntuacion: str
    calibrador: str
    parametros: dict
    global_: float | None
    por_clase: dict | None

    def aplicar(self, logits, similitud, clases):
        mejores = clases[logits.argmax(axis=1)]
        puntos = puntuacion(logits, similitud, self.puntuacion).astype(np.float64)
        conf = confianza(self.calibrador, self.parametros, logits, puntos)
        if self.por_clase is None:
            cortes = np.full(len(puntos), self.global_ if self.global_ is not None else np.inf)
        else:
            cortes = np.array([self.por_clase[c] if self.por_clase[c] is not None else np.inf for c in mejores])
        return mejores, puntos, conf, puntos >= cortes


def ajustar_politica(logits, similitud, etiquetas, grupos, clases, regla, criterios, peso_mezcla=None):
    pred = clases[logits.argmax(axis=1)]
    puntos = puntuacion(logits, similitud, regla["puntuacion"])
    acierto = pred == etiquetas
    calibrador = regla["calibrador"]
    parametros = ajustar_confianza(calibrador, logits, puntos, acierto, grupos, peso_mezcla)
    def cortar(filas, minimo_grupos):
        return umbral(puntos[filas], acierto[filas], grupos[filas], regla["minimo_aceptadas"], criterios,
                      minimo_grupos=minimo_grupos, pesos=None if peso_mezcla is None else peso_mezcla[filas])

    if regla["abstencion"] == "global":
        return Politica(regla["puntuacion"], calibrador, parametros, cortar(slice(None), 2), None)
    if regla["abstencion"] == "categoria":
        cortes = {}
        for c in clases:
            filas = pred == c
            corte = cortar(filas, regla["grupos_por_categoria"])
            if corte is not None:
                emitidas = puntos[filas].astype(np.float64) >= corte
                inferior = intervalo(emitidas & acierto[filas], emitidas, grupos[filas], repeticiones=1000)[0]
                if inferior < criterios["min_wilson_precision"]:
                    corte = None
            cortes[str(c)] = corte
        return Politica(regla["puntuacion"], calibrador, parametros, None, cortes)
    raise ValueError("Regla de abstención desconocida")


def pliegues(grupos, n, semilla, desconocidas=None):
    unicos = np.unique(grupos)
    if not 2 <= n <= len(unicos):
        raise ValueError("No hay suficientes grupos para estos pliegues")
    rng = np.random.default_rng(semilla)
    if desconocidas is None:
        bloques = np.array_split(rng.permutation(unicos), n)
    else:
        con_desconocidos = np.unique(grupos[desconocidas])
        sin_desconocidos = np.setdiff1d(unicos, con_desconocidos, assume_unique=True)
        a = np.array_split(rng.permutation(con_desconocidos), n)
        b = np.array_split(rng.permutation(sin_desconocidos), n)
        bloques = [np.concatenate((u, v)) for u, v in zip(a, b, strict=True)]
    for retenidos in bloques:
        prueba = np.isin(grupos, retenidos)
        yield ~prueba, prueba


def cruzar(logits, similitud, etiquetas, grupos, clases, regla, criterios, n, semilla, desconocidas=None,
           pesos_ajuste=None):
    """`pesos_ajuste(filas)` (plan 0.5.0) devuelve los pesos de la mezcla para las filas de ajuste de cada pliegue."""
    mejores = np.empty(len(etiquetas), dtype=clases.dtype)
    puntuaciones = np.empty(len(etiquetas), dtype=np.float64)
    confianzas = np.empty_like(puntuaciones)
    emitidas = np.empty(len(etiquetas), dtype=bool)
    for ajuste, prueba in pliegues(grupos, n, semilla, desconocidas):
        politica = ajustar_politica(
            logits[ajuste], similitud[ajuste], etiquetas[ajuste], grupos[ajuste], clases, regla, criterios,
            None if pesos_ajuste is None else pesos_ajuste(ajuste),
        )
        mejores[prueba], puntuaciones[prueba], confianzas[prueba], emitidas[prueba] = politica.aplicar(
            logits[prueba], similitud[prueba], clases,
        )
    return mejores, puntuaciones, confianzas, emitidas
