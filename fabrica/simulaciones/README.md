# Simulaciones físicas con verdad de referencia (`P-S1`)

Banco determinista de **300 casos JSON** (`casos/*.json`, contrato `coordinacion/contratos/simulacion-fisica.schema.json`, `simulacion-fisica/1`, sin dependencias de red) para validar el motor físico-matemático de AXIOM (`fabrica/motor/`, carril `codex`).

## 1. Modelos incluidos (50 casos por modelo)

Todos los parámetros y trayectorias de verdad se expresan en unidades del **Sistema Internacional (SI)** con gravedad estándar $g = 9{,}80665\ \text{m/s}^2$ (3.ª CGPM / CODATA):

1. **`reposo` (`reposo-001` … `reposo-050`):**
   $$x(t) = x_0,\qquad y(t) = y_0,\qquad v = 0,\qquad a = 0.$$
2. **`mru` (`mru-001` … `mru-050`):** Movimiento rectilíneo uniforme (Kleppner & Kolenkow, *An Introduction to Mechanics*, cap. 1):
   $$x(t) = x_0 + v_x t,\qquad y(t) = y_0 + v_y t,\qquad a = 0.$$
   Incluye casos de velocidad baja ($0{,}06$–$0{,}15\ \text{m/s}$) bajo ruido para probar abstención AIC frente a `reposo`.
3. **`mrua` (`mrua-001` … `mrua-050`):** Movimiento rectilíneo uniformemente acelerado:
   $$x(t) = x_0 + v_{x0} t + \tfrac{1}{2} a_x t^2,\qquad y(t) = y_0 + v_{y0} t + \tfrac{1}{2} a_y t^2.$$
   Incluye casos de aceleración pequeña ($0{,}08$–$0{,}20\ \text{m/s}^2$) para probar abstención AIC frente a `mru`.
4. **`proyectil` (`proyectil-001` … `proyectil-050`):** Tiro parabólico en vacío (Halliday, Resnick & Walker, *Fundamentals of Physics*, cap. 4):
   $$x(t) = x_0 + (v_0 \cos\alpha)\, t,\qquad y(t) = y_0 + (v_0 \sin\alpha)\, t - \tfrac{1}{2} g t^2.$$
5. **`pendulo` (`pendulo-001` … `pendulo-050`):** Péndulo simple amortiguado integrado numéricamente con Runge-Kutta de orden 4 ($\Delta t = 0{,}5\ \text{ms}$) sobre la ecuación no lineal exacta (Taylor, *Classical Mechanics*, cap. 5):
   $$\ddot{\theta} + 2\gamma\dot{\theta} + \frac{g}{L}\sin\theta = 0,\qquad x(t) = L\sin\theta(t),\qquad y(t) = L\bigl(1 - \cos\theta(t)\bigr).$$
   El 80 % usa ángulo pequeño ($\theta_0 \le 14{,}5^\circ$, periodo lineal $T_0 = 2\pi\sqrt{L/g}$) y el 20 % ángulo moderado ($18^\circ$–$32^\circ$) para estudiar el sesgo de la aproximación de ángulo pequeño.
6. **`caida_con_arrastre` (`caida-arrastre-001` … `caida-arrastre-050`):** Caída vertical con arrastre cuadrático $a = -g + (g/v_t^2)v^2$ y solución analítica exacta (Taylor, *Classical Mechanics*, §2.4):
   $$y(t) = y_0 - \frac{v_t^2}{g}\ln\!\left(\cosh\!\frac{g t}{v_t}\right),\qquad v(t) = -v_t\tanh\!\frac{g t}{v_t},\qquad a(t) = -\frac{g}{\cosh^2(g t / v_t)}.$$

## 2. Modelo de cámara, homografía y ruido

- **Proyección proyectiva (Hartley & Zisserman, *Multiple View Geometry*, §2.3 y §6.1):**
  $$\tilde{\mathbf{u}} = H\,\tilde{\mathbf{x}},\qquad H = K\,[r_1\;\;r_2\;\;\mathbf{t}] \in \mathbb{R}^{3\times 3},\quad H_{2,2} = 1,$$
  con matriz intrínseca $K$ tipo móvil/tablet ($1280\times 720$ o $1920\times 1080$, focal $0{,}85$–$1{,}15\times\text{ancho}$), rotaciones 3D realistas (*pitch* y *yaw* $\pm 14^\circ$, *roll* $\pm 6^\circ$), eje $y$ del plano hacia arriba proyectado al eje $v$ hacia abajo (origen arriba-izquierda en píxeles).
- **Rectángulo de calibración (`plano_conocido`):**
  - Cuando no es `null`, sus 4 `esquinas_px` corresponden a los vértices del rectángulo de referencia `(0, 0) → (ancho_m, 0) → (ancho_m, alto_m) → (0, alto_m)` proyectados por $H$ más ruido gaussiano $\mathcal{N}(0, \sigma_{\text{esquinas}}^2)$.
  - **30 casos (10 %, 5 por modelo)** tienen `plano_conocido: null` para verificar que el motor se abstiene de emitir salidas en metros sin escala.
- **Ruido estratificado:** `sigma_px` ($0{,}3$–$5{,}5$ px), `sigma_tiempo_s` ($0$–$5$ ms preservando orden temporal estricto), `fotogramas_perdidos` ($0$–$25\ \%$) y `sigma_esquinas_px` ($0{,}2$–$3{,}0$ px).

## 3. Regeneración y validación

```sh
PYTHONHASHSEED=0 fabrica/datos/local/venv/bin/python fabrica/simulaciones/generar.py
PYTHONHASHSEED=0 fabrica/datos/local/venv/bin/python -m unittest fabrica/simulaciones/validar_simulaciones.py -v
```
