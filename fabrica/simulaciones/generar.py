"""Generador determinista de 300 casos de simulación física con verdad de referencia (P-S1).

Cumple estrictamente `coordinacion/contratos/simulacion-fisica.schema.json` (`simulacion-fisica/1`):
- 0 dependencias de red, semillas fijas, regeneración bit a bit idéntica.
- 6 modelos físicos (50 casos cada uno = 300 casos):
  - `reposo`, `mru`, `mrua`, `proyectil`, `pendulo`, `caida_con_arrastre`.
- Perspectiva de cámara realista mediante homografía 3×3 derivada de extrínsecos 3D (pitch, yaw, roll,
  traslación) e intrínsecos de cámara tipo móvil/tablet (1280×720 o 1920×1080).
- Regímenes variados de ruido de píxel, jitter temporal, fotogramas perdidos y ruido en esquinas de calibración,
  incluyendo casos con SNR alto, medio, bajo/ambiguo y 30 casos sin escala (`plano_conocido: null`).
"""
from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path

import numpy as np

CARPETA = Path(__file__).resolve().parent
RAIZ = CARPETA.parents[1]
DIR_CASOS_DEFECTO = CARPETA / "casos"

SEMILLA_MAESTRA = 20261204
MODELOS = ("reposo", "mru", "mrua", "proyectil", "pendulo", "caida_con_arrastre")
CASOS_POR_MODELO = 50
G_ESTANDAR = 9.80665  # m/s^2 (CODATA / CGPM 1901)


def _matriz_rotacion(pitch: float, yaw: float, roll: float) -> np.ndarray:
    cx, sx = math.cos(pitch), math.sin(pitch)
    cy, sy = math.cos(yaw), math.sin(yaw)
    cz, sz = math.cos(roll), math.sin(roll)
    rx = np.array([[1.0, 0.0, 0.0], [0.0, cx, -sx], [0.0, sx, cx]], dtype=np.float64)
    ry = np.array([[cy, 0.0, sy], [0.0, 1.0, 0.0], [-sy, 0.0, cy]], dtype=np.float64)
    rz = np.array([[cz, -sz, 0.0], [sz, cz, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64)
    return rz @ ry @ rx


def _proyectar(h: np.ndarray, x_m: np.ndarray, y_m: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    ones = np.ones_like(x_m, dtype=np.float64)
    pts = np.stack([x_m, y_m, ones], axis=0)  # (3, N)
    p = h @ pts
    return p[0] / p[2], p[1] / p[2]


def _construir_homografia(rng: np.random.Generator, x_min: float, x_max: float, y_min: float, y_max: float) -> tuple[int, int, np.ndarray, float, float]:
    """Construye una homografía proyectiva realista del plano del movimiento (m) a píxeles (origen arriba-izq)."""
    if rng.random() < 0.6:
        ancho_px, alto_px = 1280, 720
    else:
        ancho_px, alto_px = 1920, 1080

    # Focal equivalente a ~26-35 mm en sensor móvil (~0,85-1,15 × ancho)
    f = float(ancho_px * rng.uniform(0.85, 1.15))
    cx = float(ancho_px * (0.5 + rng.uniform(-0.02, 0.02)))
    cy = float(alto_px * (0.5 + rng.uniform(-0.02, 0.02)))
    k = np.array([[f, 0.0, cx], [0.0, f, cy], [0.0, 0.0, 1.0]], dtype=np.float64)

    # Centro y extensión de la escena en metros
    xc = 0.5 * (x_min + x_max)
    yc = 0.5 * (y_min + y_max)
    span_x = max(0.4, x_max - x_min)
    span_y = max(0.3, y_max - y_min)
    # Distancia z suficiente para que toda la escena + plano de referencia quepan holgadamente en el encuadre
    z_dist = max(
        (span_x * 1.65 * f) / (ancho_px * 0.72),
        (span_y * 1.65 * f) / (alto_px * 0.72),
        1.5,
    ) * float(rng.uniform(1.05, 1.30))

    # Ángulos de perspectiva realistas (±14° pitch/yaw, ±6° roll)
    pitch = float(rng.uniform(-0.24, 0.24))
    yaw = float(rng.uniform(-0.24, 0.24))
    roll = float(rng.uniform(-0.10, 0.10))
    r_mat = _matriz_rotacion(pitch, yaw, roll)

    # Eje Y del mundo apunta hacia abajo en la proyección de imagen (o positivo hacia arriba invertido en cámara):
    # Usamos convención estándar: plano del mundo (x derecha, y arriba) -> imagen (u derecha, v abajo) invirtiendo eje Y del plano.
    r_plano = r_mat @ np.diag([1.0, -1.0, 1.0])
    # Traslación para centrar (xc, yc, 0) en (0, 0, z_dist) en coordenadas de cámara
    centro_cam = r_plano @ np.array([xc, yc, 0.0], dtype=np.float64)
    t_vec = np.array([0.0, 0.0, z_dist], dtype=np.float64) - centro_cam

    rt = np.column_stack([r_plano[:, 0], r_plano[:, 1], t_vec])
    h = k @ rt
    h = h / h[2, 2]

    # Rectángulo de calibración conocido (hoja A4, pizarra o marco) en el plano del movimiento
    ancho_ref = round(float(rng.choice([0.21, 0.297, 0.40, 0.50, 1.00])), 4)
    alto_ref = round(float(rng.choice([0.297, 0.21, 0.30, 0.40, 0.60])), 4)
    return ancho_px, alto_px, h, ancho_ref, alto_ref


def _simular_pendulo_rk4(t_arr: np.ndarray, l_m: float, g: float, theta0: float, omega0: float, gamma: float) -> tuple[np.ndarray, np.ndarray]:
    """Integra la EDO no lineal del péndulo d2theta/dt2 = -(g/L)sin(theta) - 2*gamma*dtheta/dt con RK4 fino."""
    dt_fino = 0.0005
    t_max = float(t_arr[-1])
    n_pasos = int(math.ceil(t_max / dt_fino)) + 1
    ts = np.linspace(0.0, n_pasos * dt_fino, n_pasos + 1)
    th = np.empty_like(ts)
    th[0] = theta0
    w = omega0
    q = theta0
    for i in range(n_pasos):
        h = dt_fino
        k1_q = w
        k1_w = -(g / l_m) * math.sin(q) - 2.0 * gamma * w
        k2_q = w + 0.5 * h * k1_w
        k2_w = -(g / l_m) * math.sin(q + 0.5 * h * k1_q) - 2.0 * gamma * (w + 0.5 * h * k1_w)
        k3_q = w + 0.5 * h * k2_w
        k3_w = -(g / l_m) * math.sin(q + 0.5 * h * k2_q) - 2.0 * gamma * (w + 0.5 * h * k2_w)
        k4_q = w + h * k3_w
        k4_w = -(g / l_m) * math.sin(q + h * k3_q) - 2.0 * gamma * (w + h * k3_w)
        q = q + (h / 6.0) * (k1_q + 2.0 * k2_q + 2.0 * k3_q + k4_q)
        w = w + (h / 6.0) * (k1_w + 2.0 * k2_w + 2.0 * k3_w + k4_w)
        th[i + 1] = q
    th_eval = np.interp(t_arr, ts, th)
    # Pivote en (0, l_m), masa en (l_m sin(theta), l_m - l_m cos(theta))
    x_m = l_m * np.sin(th_eval)
    y_m = l_m * (1.0 - np.cos(th_eval))
    return x_m, y_m


def _generar_trayectoria(modelo: str, rng: np.random.Generator, indice: int) -> tuple[np.ndarray, np.ndarray, np.ndarray, dict, float, float]:
    """Devuelve (t_s, x_m, y_m, parametros, velocidad_media_m_s, aceleracion_m_s2)."""
    fps = float(rng.choice([30.0, 60.0]))
    if modelo == "reposo":
        dur = float(rng.uniform(1.0, 2.5))
        t = np.arange(0.0, dur + 1e-9, 1.0 / fps)
        x0 = float(rng.uniform(-0.5, 0.5))
        y0 = float(rng.uniform(-0.3, 0.3))
        x = np.full_like(t, x0)
        y = np.full_like(t, y0)
        params = {"x0_m": round(x0, 5), "y0_m": round(y0, 5), "fps_hz": fps, "duracion_s": round(float(t[-1]), 5)}
        return t, x, y, params, 0.0, 0.0

    if modelo == "mru":
        dur = float(rng.uniform(1.0, 2.5))
        t = np.arange(0.0, dur + 1e-9, 1.0 / fps)
        x0 = float(rng.uniform(-0.4, 0.4))
        y0 = float(rng.uniform(-0.2, 0.2))
        # Incluir algunos casos lentos (ambiguos con reposo bajo ruido) y casos claros
        v_mag = float(rng.uniform(0.06, 0.15) if indice % 10 == 9 else rng.uniform(0.35, 2.2))
        ang = float(rng.uniform(-0.4, 0.4))
        vx = v_mag * math.cos(ang)
        vy = v_mag * math.sin(ang)
        x = x0 + vx * t
        y = y0 + vy * t
        params = {
            "x0_m": round(x0, 5), "y0_m": round(y0, 5),
            "vx_m_s": round(vx, 5), "vy_m_s": round(vy, 5),
            "velocidad_m_s": round(v_mag, 5), "fps_hz": fps, "duracion_s": round(float(t[-1]), 5),
        }
        return t, x, y, params, v_mag, 0.0

    if modelo == "mrua":
        dur = float(rng.uniform(0.8, 2.0))
        t = np.arange(0.0, dur + 1e-9, 1.0 / fps)
        x0 = float(rng.uniform(-0.3, 0.3))
        y0 = float(rng.uniform(-0.2, 0.2))
        vx0 = float(rng.uniform(0.1, 1.0))
        vy0 = float(rng.uniform(-0.3, 0.3))
        # Plano inclinado o aceleración controlada (algunos casos de baja aceleración para pruebas AIC)
        a_mag = float(rng.uniform(0.08, 0.20) if indice % 10 == 9 else rng.uniform(0.6, 5.5))
        ang = float(rng.uniform(-0.35, 0.35))
        ax = a_mag * math.cos(ang)
        ay = a_mag * math.sin(ang)
        x = x0 + vx0 * t + 0.5 * ax * (t**2)
        y = y0 + vy0 * t + 0.5 * ay * (t**2)
        vx_arr = vx0 + ax * t
        vy_arr = vy0 + ay * t
        v_med = float(np.mean(np.hypot(vx_arr, vy_arr)))
        params = {
            "x0_m": round(x0, 5), "y0_m": round(y0, 5),
            "vx0_m_s": round(vx0, 5), "vy0_m_s": round(vy0, 5),
            "ax_m_s2": round(ax, 5), "ay_m_s2": round(ay, 5),
            "aceleracion_m_s2": round(a_mag, 5), "fps_hz": fps, "duracion_s": round(float(t[-1]), 5),
        }
        return t, x, y, params, v_med, a_mag

    if modelo == "proyectil":
        g = G_ESTANDAR
        v0 = float(rng.uniform(2.2, 5.5))
        ang = float(rng.uniform(math.radians(30.0), math.radians(72.0)))
        vx0 = v0 * math.cos(ang)
        vy0 = v0 * math.sin(ang)
        t_vuelo = min(1.5, (2.0 * vy0 / g) * float(rng.uniform(0.85, 1.0)))
        t = np.arange(0.0, t_vuelo + 1e-9, 1.0 / fps)
        x0 = float(rng.uniform(-0.3, 0.3))
        y0 = float(rng.uniform(0.0, 0.3))
        x = x0 + vx0 * t
        y = y0 + vy0 * t - 0.5 * g * (t**2)
        v_med = float(np.mean(np.hypot(vx0, vy0 - g * t)))
        params = {
            "x0_m": round(x0, 5), "y0_m": round(y0, 5),
            "v0_m_s": round(v0, 5), "angulo_rad": round(ang, 6),
            "vx0_m_s": round(vx0, 5), "vy0_m_s": round(vy0, 5),
            "g_m_s2": g, "fps_hz": fps, "duracion_s": round(float(t[-1]), 5),
        }
        return t, x, y, params, v_med, g

    if modelo == "pendulo":
        g = G_ESTANDAR
        l_m = float(rng.uniform(0.35, 1.40))
        t_per = 2.0 * math.pi * math.sqrt(l_m / g)
        # 80 % ángulo pequeño (<= 15°, régimen armónico lineal), 20 % ángulo moderado (18°-32°) para estudiar no linealidad
        theta0 = float(rng.uniform(math.radians(5.0), math.radians(14.5)) if indice % 5 != 4 else rng.uniform(math.radians(18.0), math.radians(32.0)))
        gamma = float(rng.uniform(0.0, 0.04))
        dur = min(4.0, t_per * float(rng.uniform(1.6, 2.4)))
        t = np.arange(0.0, dur + 1e-9, 1.0 / fps)
        x, y = _simular_pendulo_rk4(t, l_m, g, theta0, 0.0, gamma)
        dx = np.gradient(x, t)
        dy = np.gradient(y, t)
        ddx = np.gradient(dx, t)
        ddy = np.gradient(dy, t)
        v_med = float(np.mean(np.hypot(dx, dy)))
        a_med = float(np.mean(np.hypot(ddx, ddy)))
        params = {
            "longitud_m": round(l_m, 5),
            "theta0_rad": round(theta0, 6),
            "amortiguamiento_s_inv": round(gamma, 5),
            "g_m_s2": g,
            "periodo_pequeno_angulo_s": round(t_per, 6),
            "fps_hz": fps,
            "duracion_s": round(float(t[-1]), 5),
        }
        return t, x, y, params, v_med, a_med

    if modelo == "caida_con_arrastre":
        # Caída vertical con arrastre cuadrático: dv/dt = -g + (g / v_t^2) * v^2, solución analítica exacta:
        # y(t) = y0 - (v_t^2 / g) * ln(cosh(g * t / v_t)), v(t) = -v_t * tanh(g * t / v_t), a(t) = -g / cosh^2(g * t / v_t)
        g = G_ESTANDAR
        v_t = float(rng.uniform(2.0, 8.0))  # velocidad terminal (p. ej. pelota ligera / filtro de café / espuma)
        dur = float(rng.uniform(0.7, 1.5))
        t = np.arange(0.0, dur + 1e-9, 1.0 / fps)
        x0 = float(rng.uniform(-0.2, 0.2))
        y0 = float(rng.uniform(1.5, 3.0))
        u = (g * t) / v_t
        # log(cosh(u)) estable numéricamente: |u| + log1p(exp(-2|u|)) - log(2)
        log_cosh = np.abs(u) + np.log1p(np.exp(-2.0 * np.abs(u))) - math.log(2.0)
        x = np.full_like(t, x0)
        y = y0 - ((v_t**2) / g) * log_cosh
        v_arr = v_t * np.tanh(u)
        a_arr = g / (np.cosh(u) ** 2)
        v_med = float(np.mean(v_arr))
        a_med = float(np.mean(a_arr))
        params = {
            "x0_m": round(x0, 5), "y0_m": round(y0, 5),
            "g_m_s2": g, "velocidad_terminal_m_s": round(v_t, 5),
            "coef_arrastre_inv_m": round(g / (v_t**2), 6),
            "fps_hz": fps, "duracion_s": round(float(t[-1]), 5),
        }
        return t, x, y, params, v_med, a_med

    raise ValueError(f"Modelo desconocido: {modelo}")


def generar_caso(modelo: str, idx_modelo: int, dir_salida: Path) -> dict:
    prefijo = "caida-arrastre" if modelo == "caida_con_arrastre" else modelo
    caso_id = f"{prefijo}-{idx_modelo + 1:03d}"
    semilla = SEMILLA_MAESTRA + MODELOS.index(modelo) * 1000 + idx_modelo
    rng = np.random.default_rng(semilla)

    t_true, x_m, y_m, params, v_med, a_med = _generar_trayectoria(modelo, rng, idx_modelo)
    ancho_ref = round(float(rng.choice([0.21, 0.297, 0.40, 0.50, 1.00])), 4)
    alto_ref = round(float(rng.choice([0.297, 0.21, 0.30, 0.40, 0.60])), 4)
    ancho_px, alto_px, h_mat, _, _ = _construir_homografia(
        rng,
        min(float(x_m.min()), 0.0),
        max(float(x_m.max()), ancho_ref),
        min(float(y_m.min()), 0.0),
        max(float(y_m.max()), alto_ref),
    )

    # Perfil de ruido estratificado por índice:
    # - 10 % casi ideales (sigma_px 0,3-0,6), 60 % realistas (1,0-2,5 px), 20 % difíciles (3,0-5,5 px), 10 % sin escala
    sin_escala = (idx_modelo % 10 == 0)
    if idx_modelo % 10 in (1, 2):
        sigma_px = round(float(rng.uniform(0.3, 0.7)), 3)
        sigma_t = round(float(rng.uniform(0.0, 0.0008)), 5)
        drop_p = 0.0
        sigma_esq = round(float(rng.uniform(0.2, 0.6)), 3)
    elif idx_modelo % 10 in (8, 9):
        sigma_px = round(float(rng.uniform(3.0, 5.5)), 3)
        sigma_t = round(float(rng.uniform(0.002, 0.005)), 5)
        drop_p = round(float(rng.uniform(0.10, 0.25)), 3)
        sigma_esq = round(float(rng.uniform(1.5, 3.0)), 3)
    else:
        sigma_px = round(float(rng.uniform(1.0, 2.5)), 3)
        sigma_t = round(float(rng.uniform(0.0005, 0.002)), 5)
        drop_p = round(float(rng.choice([0.0, 0.05, 0.12])), 3)
        sigma_esq = round(float(rng.uniform(0.5, 1.5)), 3)

    # Proyectar trayectoria verdadera a píxeles
    u_true, v_true = _proyectar(h_mat, x_m, y_m)

    # Seleccionar fotogramas conservados (siempre al menos 12 fotogramas, manteniendo primero y último)
    n_tot = len(t_true)
    if drop_p > 0.0 and n_tot > 15:
        keep = rng.random(n_tot) >= drop_p
        keep[0] = True
        keep[-1] = True
        if int(keep.sum()) < 12:
            keep[:] = True
    else:
        keep = np.ones(n_tot, dtype=bool)

    idx_keep = np.nonzero(keep)[0]
    t_k = t_true[idx_keep]
    # Aplicar jitter temporal garantizando orden estrictamente creciente
    if sigma_t > 0.0:
        dt_min = float(np.min(np.diff(t_k))) if len(t_k) > 1 else 0.01
        jitter = np.clip(rng.normal(0.0, sigma_t, size=len(t_k)), -0.35 * dt_min, 0.35 * dt_min)
        jitter[0] = 0.0
        t_obs = np.maximum(0.0, t_k + jitter)
    else:
        t_obs = t_k.copy()

    u_obs = u_true[idx_keep] + (rng.normal(0.0, sigma_px, size=len(idx_keep)) if sigma_px > 0.0 else 0.0)
    v_obs = v_true[idx_keep] + (rng.normal(0.0, sigma_px, size=len(idx_keep)) if sigma_px > 0.0 else 0.0)

    # Plano conocido de calibración en el origen del plano [0, ancho_ref] × [0, alto_ref]
    if sin_escala:
        plano_conocido = None
    else:
        esq_x = np.array([0.0, ancho_ref, ancho_ref, 0.0], dtype=np.float64)
        esq_y = np.array([0.0, 0.0, alto_ref, alto_ref], dtype=np.float64)
        eu, ev_p = _proyectar(h_mat, esq_x, esq_y)
        if sigma_esq > 0.0:
            eu = eu + rng.normal(0.0, sigma_esq, size=4)
            ev_p = ev_p + rng.normal(0.0, sigma_esq, size=4)
        plano_conocido = {
            "ancho_m": ancho_ref,
            "alto_m": alto_ref,
            "esquinas_px": [[round(float(eu[i]), 3), round(float(ev_p[i]), 3)] for i in range(4)],
        }

    doc = {
        "contrato": "simulacion-fisica/1",
        "id": caso_id,
        "semilla": int(semilla),
        "modelo": modelo,
        "parametros": params,
        "camara": {
            "ancho_px": ancho_px,
            "alto_px": alto_px,
            "homografia_plano_a_imagen": [round(float(v), 8) for v in h_mat.reshape(-1)],
            "plano_conocido": plano_conocido,
        },
        "ruido": {
            "sigma_px": sigma_px,
            "sigma_tiempo_s": sigma_t,
            "fotogramas_perdidos": drop_p,
            "sigma_esquinas_px": 0.0 if sin_escala else sigma_esq,
        },
        "observaciones": [
            {"t_s": round(float(t_obs[i]), 6), "x_px": round(float(u_obs[i]), 3), "y_px": round(float(v_obs[i]), 3)}
            for i in range(len(idx_keep))
        ],
        "verdad": {
            "trayectoria_m": [
                {"t_s": round(float(t_true[i]), 6), "x_m": round(float(x_m[i]), 6), "y_m": round(float(y_m[i]), 6)}
                for i in idx_keep
            ],
            "velocidad_media_m_s": round(float(v_med), 6),
            "aceleracion_m_s2": round(float(a_med), 6),
        },
    }
    ruta = dir_salida / f"{caso_id}.json"
    tmp = ruta.with_suffix(".json.part")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    os.replace(tmp, ruta)
    return {
        "id": caso_id,
        "modelo": modelo,
        "semilla": int(semilla),
        "sin_escala": sin_escala,
        "observaciones": len(idx_keep),
        "sigma_px": sigma_px,
        "bytes": ruta.stat().st_size,
    }


def generar_todos(dir_salida: Path = DIR_CASOS_DEFECTO) -> dict:
    dir_salida.mkdir(parents=True, exist_ok=True)
    # Limpiar posibles residuos viejos
    for viejo in dir_salida.glob("*.json"):
        viejo.unlink()
    registros = []
    for modelo in MODELOS:
        for i in range(CASOS_POR_MODELO):
            registros.append(generar_caso(modelo, i, dir_salida))
    bytes_totales = sum(r["bytes"] for r in registros)
    resumen = {
        "contrato": "simulacion-fisica/1",
        "semilla_maestra": SEMILLA_MAESTRA,
        "total_casos": len(registros),
        "casos_sin_escala": sum(1 for r in registros if r["sin_escala"]),
        "casos_por_modelo": {m: sum(1 for r in registros if r["modelo"] == m) for m in MODELOS},
        "bytes_totales_casos": bytes_totales,
        "megabytes_totales_casos": round(bytes_totales / (1024.0 * 1024.0), 3),
        "casos": registros,
    }
    ruta_idx = dir_salida.parent / "indice.json"
    tmp = ruta_idx.with_suffix(".json.part")
    tmp.write_text(json.dumps(resumen, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, ruta_idx)
    return {k: v for k, v in resumen.items() if k != "casos"}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--salida", type=Path, default=DIR_CASOS_DEFECTO)
    args = ap.parse_args()
    print(json.dumps(generar_todos(args.salida.resolve()), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
