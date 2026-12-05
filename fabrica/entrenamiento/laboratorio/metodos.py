"""Métodos T1 deterministas sobre un solo espacio de vectores, todos en CPU."""
from dataclasses import dataclass

import numpy as np

METODOS = ("prototipos", "multiprototipos", "1-nn", "k-nn", "lineal", "logistica", "mlp")


def l2(x):
    x = np.asarray(x, dtype=np.float32)
    return x / np.maximum(np.linalg.norm(x, axis=1, keepdims=True), np.float32(1e-8))


def pesos_equilibrados(etiquetas, grupos, factores):
    claves = list(zip(etiquetas.tolist(), grupos.tolist(), strict=True))
    por_clave = {}
    por_clase = {}
    for clase, grupo in claves:
        por_clave[clase, grupo] = por_clave.get((clase, grupo), 0) + 1
        por_clase.setdefault(clase, set()).add(grupo)
    pesos = np.array([
        factores.get(clase, 1.0) / (por_clave[clase, grupo] * len(por_clase[clase]))
        for clase, grupo in claves
    ], dtype=np.float64)
    if not np.all(np.isfinite(pesos) & (pesos > 0)):
        raise ValueError("Las ponderaciones de clase deben ser positivas y finitas")
    return (pesos / pesos.mean()).astype(np.float32)


def vecinos_estables(similitud, k):
    """Top-k exacto. Los empates en el corte conservan el orden del paquete."""
    n = similitud.shape[1]
    if not 1 <= k <= n:
        raise ValueError("k fuera de rango")
    if k == n:
        return np.argsort(-similitud, axis=1, kind="stable")
    parcial = np.argpartition(similitud, n - k, axis=1)[:, -k:]
    for i, fila in enumerate(similitud):
        candidatas = parcial[i]
        corte = fila[candidatas].min()
        mejores = candidatas[fila[candidatas] > corte]
        empates = np.flatnonzero(fila == corte)
        indices = np.concatenate((mejores, empates[:k - len(mejores)]))
        parcial[i] = indices[np.lexsort((indices, -fila[indices]))]
    return parcial


@dataclass
class Modelo:
    metodo: str
    clases: np.ndarray
    centros: np.ndarray
    parametros: dict

    def puntuar(self, x, bloque=128):
        p = self.parametros
        resultados = []
        for inicio in range(0, len(x), bloque):
            q = l2(x[inicio:inicio + bloque])
            if self.metodo == "multiprototipos":
                puntuaciones = np.column_stack([(q @ c.T).max(axis=1) for c in p["grupos"]])
            elif self.metodo == "1-nn":
                puntuaciones = np.maximum.reduceat(q @ p["x"].T, p["inicios"], axis=1)
            elif self.metodo == "k-nn":
                similitud = q @ p["x"].T
                # Orden estable: los empates conservan el orden canónico del paquete.
                vecinos = vecinos_estables(similitud, p["k"])
                puntuaciones = np.zeros((len(q), len(self.clases)), dtype=np.float32)
                np.add.at(puntuaciones, (np.arange(len(q))[:, None], p["y"][vecinos]), p["peso"][vecinos])
                puntuaciones /= puntuaciones.sum(axis=1, keepdims=True)
            elif self.metodo == "mlp":
                puntuaciones = np.maximum(q @ p["w1"] + p["b1"], 0) @ p["w"] + p["b"]
            else:
                puntuaciones = q @ p["w"] + p["b"]
            resultados.append(np.column_stack((puntuaciones, (q @ self.centros.T).max(axis=1))))
        matriz = np.concatenate(resultados)
        return matriz[:, :-1], matriz[:, -1]


def _centros(x, peso, k, rng):
    k = min(k, len(x))
    centros = x[rng.choice(len(x), size=k, replace=False)]
    for _ in range(12):
        ids = np.argmax(x @ centros.T, axis=1)
        nuevos = []
        for j in range(k):
            m = ids == j
            nuevos.append(np.average(x[m], axis=0, weights=peso[m]) if m.any() else centros[j])
        centros = l2(np.array(nuevos))
    return centros


def _gradiente(x, y, peso, nclases, rng, ancho, epocas, regularizacion):
    d = x.shape[1]
    if ancho:
        w1 = rng.normal(0, np.sqrt(2 / d), size=(d, ancho)).astype(np.float32)
        b1 = np.zeros(ancho, dtype=np.float32)
    w = np.zeros((ancho or d, nclases), dtype=np.float32)
    b = np.zeros(nclases, dtype=np.float32)
    for epoca in range(epocas):
        orden = rng.permutation(len(x))
        tasa = 0.3 / np.sqrt(1 + epoca)
        for inicio in range(0, len(x), 256):
            i = orden[inicio:inicio + 256]
            z = x[i] @ w1 + b1 if ancho else x[i]
            h = np.maximum(z, 0) if ancho else z
            p = h @ w + b
            p = np.exp(p - p.max(axis=1, keepdims=True))
            p /= p.sum(axis=1, keepdims=True)
            p[np.arange(len(i)), y[i]] -= 1
            p *= peso[i, None] / len(i)
            if ancho:
                interno = (p @ w.T) * (z > 0)
                w1 -= tasa * (x[i].T @ interno + regularizacion * w1)
                b1 -= tasa * interno.sum(axis=0)
            w -= tasa * (h.T @ p + regularizacion * w)
            b -= tasa * p.sum(axis=0)
    return {"w": w, "b": b, **({"w1": w1, "b1": b1} if ancho else {})}


def _lineal_negativos(hess, rhs, coef, negativos, config):
    vectores, etiquetas, grupos = negativos
    z = np.column_stack((l2(vectores), np.ones(len(vectores)))).astype(np.float64)
    peso = pesos_equilibrados(etiquetas, grupos, {}).astype(np.float64)
    peso *= config["peso"] / peso.sum()
    # La norma de ambas matrices de Gram acota la curvatura para cualquier conjunto activo.
    cota = (np.linalg.eigvalsh(hess)[-1] +
            np.linalg.eigvalsh((z.T * peso) @ z)[-1])
    v = coef
    momento = 1.0
    for _ in range(config["iteraciones"]):
        exceso = np.maximum(z @ v - config["margen"], 0)
        gradiente = hess @ v - rhs + z.T @ (peso[:, None] * exceso)
        siguiente = v - gradiente / cota
        t = (1 + np.sqrt(1 + 4 * momento ** 2)) / 2
        v = siguiente + ((momento - 1) / t) * (siguiente - coef)
        coef, momento = siguiente, t
    return coef


def ajustar(metodo, x, etiquetas, grupos, semilla, config, *, negativos=None, regla_negativos=None):
    if metodo not in METODOS:
        raise ValueError(f"Método no registrado: {metodo}")
    x = l2(x)
    clases, y = np.unique(etiquetas, return_inverse=True)
    if len(clases) < 2:
        raise ValueError("Se necesitan al menos dos clases en ajuste")
    peso = pesos_equilibrados(etiquetas, grupos, config.get("factores_clase", {}))
    posiciones = [np.flatnonzero(y == i) for i in range(len(clases))]
    centros = l2(np.array([np.average(x[i], weights=peso[i], axis=0) for i in posiciones]))
    rng = np.random.default_rng(semilla)
    if metodo == "prototipos":
        p = {"w": centros.T, "b": np.zeros(len(clases), dtype=np.float32)}
    elif metodo == "multiprototipos":
        p = {"grupos": [_centros(x[i], peso[i], config["prototipos"], rng) for i in posiciones]}
    elif metodo == "1-nn":
        orden = np.concatenate(posiciones)
        p = {"x": x[orden], "inicios": np.r_[0, np.cumsum([len(i) for i in posiciones[:-1]])]}
    elif metodo == "k-nn":
        p = {"x": x, "y": y, "peso": peso, "k": min(len(x), config["k"])}
    elif metodo == "lineal":
        z = np.column_stack((x, np.ones(len(x), dtype=np.float32)))
        regularizacion = np.eye(z.shape[1]) * config["regularizacion"] * len(z)
        regularizacion[-1, -1] = 0
        hess = (z.T * peso) @ z + regularizacion
        rhs = (z.T * peso) @ np.eye(len(clases))[y]
        coef = np.linalg.solve(hess, rhs)
        if regla_negativos is not None:
            if negativos is None or not len(negativos[0]):
                raise ValueError("El ajuste lineal T1b requiere negativos")
            coef = _lineal_negativos(hess / len(z), rhs / len(z), coef, negativos, regla_negativos)
        p = {"w": coef[:-1].astype(np.float32), "b": coef[-1].astype(np.float32)}
    else:
        p = _gradiente(x, y, peso, len(clases), rng, config["ancho"] if metodo == "mlp" else 0,
                       config["epocas"], config["regularizacion"])
    return Modelo(metodo, clases, centros, p)
