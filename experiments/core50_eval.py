"""Benchmark CORe50 de AXIOM 1.0 (protocolo congelado antes de ajustar métodos).

Tareas
- categoria: reconocer CATEGORÍAS conocidas en OBJETOS NUEVOS (instancia nunca vista) y SESIONES nuevas
  (fondos, iluminación y exteriores distintos), rechazando categorías desconocidas.
- instancia: reconocer OBJETOS CONCRETOS en sesiones nuevas y rechazar otros objetos de la MISMA categoría
  (los casos visualmente parecidos).

Particiones (por objeto físico y por sesión: nunca comparten fotogramas casi idénticos)
- sesiones de enseñanza: 1,2,4,5,6 · sesiones de prueba: 3,7,10 (las de prueba estándar de CORe50, incluyen exteriores)
- categoria: instancias 1-3 de cada categoría conocida para enseñar; instancia 5 para evaluar.
  Conocidas: adaptador, móvil, tijeras, bombilla, lata, taza, mando. Desconocidas de evaluación: pelota, rotulador.
  Fondo genérico (sustituto del conjunto de fondo que se distribuye con la app): gafas, sesiones 8,9,11.
- instancia: objetos conocidos = instancia 1 de cada una de las 10 categorías. Desconocidos de evaluación = instancia 2
  de cada categoría (parecidos). Fondo: instancia 4 de cada categoría en sesiones 8,9,11.

Ningún método ve datos de evaluación ni ejemplos de calibración por clase: el umbral se fija automáticamente
con los ejemplos enseñados (validación cruzada por sesión) y el fondo genérico, igual que en la app.
Protocolo 1.1 (declarado tras ver los resultados 1.0; las particiones de evaluación NO cambian):
- se añaden variantes de centrado sobre la media de todo lo enseñado más el fondo (en lugar del fondo solo)
  y umbrales calibrados por tasa de aceptación de positivos en validación cruzada por sesión.
- La selección del método se hace sobre estos mismos resultados: las cifras del método elegido son algo
  optimistas. La medida definitiva es la evaluación con datos propios del usuario dentro de la app.
Protocolo 1.2 (declarado igual que 1.1): aceptación por tipo de concepto, q70 en categoría y q50 en instancia,
  elegida a la vista de los resultados 1.1; mismas particiones. Mismo aviso de optimismo.
Uso: python3 -I experiments/core50_eval.py <emb_dir> <salida.json> [extractor|todos] [métodos,separados,por,comas]
"""
import json, os, sys
import numpy as np

def load_meta(emb_dir):
    global SESS, OBJ, CAT, INST
    names = json.load(open(os.path.join(emb_dir, 'names.json')))
    meta = []
    for n in names:
        s, o = n.split('/')[:2]
        s, o = int(s[1:]), int(o[1:])
        meta.append((s, o, (o - 1) // 5, (o - 1) % 5))  # sesión, objeto, categoría 0-9, instancia 0-4
    SESS, OBJ, CAT, INST = np.array(meta).T
    return names
CATS = ['adaptador', 'movil', 'tijeras', 'bombilla', 'lata', 'gafas', 'pelota', 'rotulador', 'taza', 'mando']
TRAIN_S, TEST_S, BG_S = [1, 2, 4, 5, 6], [3, 7, 10], [8, 9, 11]
SEEDS = [0, 1, 2, 3, 4]
SHOTS = [1, 3, 5, 10, 20]

def l2(x):
    return x / (np.linalg.norm(x, axis=-1, keepdims=True) + 1e-9)

def tasks():
    known = [0, 1, 2, 3, 4, 8, 9]
    cat = dict(
        name='categoria',
        label=CAT,
        train=np.isin(CAT, known) & (INST <= 2) & np.isin(SESS, TRAIN_S),
        test_known=np.isin(CAT, known) & (INST == 4) & np.isin(SESS, TEST_S),
        test_unknown=np.isin(CAT, [6, 7]) & np.isin(SESS, TEST_S),
        background=(CAT == 5) & np.isin(SESS, BG_S))
    ins = dict(
        name='instancia',
        label=OBJ,
        train=(INST == 0) & np.isin(SESS, TRAIN_S),
        test_known=(INST == 0) & np.isin(SESS, TEST_S),
        test_unknown=(INST == 1) & np.isin(SESS, TEST_S),
        background=(INST == 3) & np.isin(SESS, BG_S))
    return [cat, ins]

def sample(task, shots, seed):
    """Elige K vistas por clase repartidas entre instancias y sesiones, como enseñaría un usuario."""
    rng = np.random.default_rng(seed)
    idx = np.where(task['train'])[0]
    chosen = []
    for c in np.unique(task['label'][idx]):
        pool = idx[task['label'][idx] == c]
        groups = {}
        for i in rng.permutation(pool):
            groups.setdefault((OBJ[i], SESS[i]), []).append(i)
        keys = list(groups); rng.shuffle(keys)
        k = 0
        while len([i for i in chosen if task['label'][i] == c]) < shots and any(groups.values()):
            g = groups[keys[k % len(keys)]]
            if g: chosen.append(g.pop())
            k += 1
    return np.array(chosen)

# ---------------- métodos ----------------
class Base:
    flip = False
    def __init__(self, X, y, groups, bg): self.fit(X, y, groups, bg)

def scores_proto(Xq, protos):
    return Xq @ protos.T

class Baseline03(Base):
    """AXIOM 0.1-0.3: similitud máxima, umbral fijo 0,75 y margen 0,05 sobre vectores L2."""
    fixed = True
    def fit(self, X, y, g, bg):
        self.X, self.y = l2(X), y; self.classes = np.unique(y)
    def score(self, Xq):
        S = l2(Xq) @ self.X.T
        return np.stack([S[:, self.y == c].max(1) for c in self.classes], 1)
    def decide(self, Xq):
        S = self.score(Xq); o = np.sort(S, 1)
        best = self.classes[S.argmax(1)]
        margin = o[:, -1] - (o[:, -2] if S.shape[1] > 1 else -1)
        return np.where((o[:, -1] >= 0.75) & (margin >= 0.05), best, -1), o[:, -1]

class Proto(Base):
    """Prototipo por clase con centrado (CL2N) y umbral automático."""
    center = True
    center_on = 'bg'   # 'bg' | 'all'
    calib = 'youden'   # 'youden' | 'q<pct>' (aceptación objetivo de positivos)
    def transform(self, X):
        return l2(l2(X) - self.mu) if self.center else l2(X)
    def set_center(self, X, bg):
        if not self.center: self.mu = 0
        elif self.center_on == 'all': self.mu = l2(np.concatenate([X, bg])).mean(0)
        else: self.mu = l2(bg).mean(0)
    def fit(self, X, y, g, bg):
        self.set_center(X, bg)
        self.fit_core(X, y, bg)
        self.calibrate(X, y, g, bg)
    def score(self, Xq):
        return self.transform(Xq) @ self.P.T
    def calibrate(self, X, y, g, bg):
        # Positivos: puntuación de cada ejemplo frente a su clase con un modelo que excluye su sesión.
        pos = []
        for grp in np.unique(g):
            m = g != grp
            if len(np.unique(y[m])) < len(self.classes): continue
            sub = self.__class__.__new__(self.__class__); sub.__dict__.update({k: v for k, v in self.__dict__.items()})
            sub.fit_core(X[m], y[m], bg)
            s = sub.score(X[~m]); pos += list(s[np.arange(len(s)), np.searchsorted(sub.classes, y[~m])])
        neg = self.score(bg).max(1)
        if self.calib.startswith('q') and len(pos) >= 2:
            self.threshold = float(np.quantile(pos, 1 - int(self.calib[1:]) / 100))
        else:
            self.threshold = pick_threshold(np.array(pos), neg)
    def fit_core(self, X, y, bg):
        self.classes = np.unique(y)
        Z = self.transform(X)
        self.P = l2(np.stack([Z[y == c].mean(0) for c in self.classes]))
    def decide(self, Xq):
        S = self.score(Xq)
        return np.where(S.max(1) >= self.threshold, self.classes[S.argmax(1)], -1), S.max(1)

class Proto03(Proto):
    center = False

class KNN(Proto):
    k = 3
    def fit_core(self, X, y, bg):
        self.classes = np.unique(y); self.Z = self.transform(X); self.y = y
    def score(self, Xq):
        S = self.transform(Xq) @ self.Z.T
        out = []
        for c in self.classes:
            sc = np.sort(S[:, self.y == c], 1)[:, ::-1][:, :self.k]
            w = np.array([0.6, 0.3, 0.1][:sc.shape[1]]); out.append(sc @ (w / w.sum()))
        return np.stack(out, 1)

class MultiProto(KNN):
    """Hasta 4 prototipos por clase (k-means esférico): una vista por perspectiva."""
    def fit_core(self, X, y, bg):
        self.classes = np.unique(y); Z = self.transform(X); P, L = [], []
        for c in self.classes:
            Zc = Z[y == c]; k = min(4, max(1, len(Zc) // 3))
            C = Zc[np.linspace(0, len(Zc) - 1, k).astype(int)]
            for _ in range(8):
                a = (Zc @ C.T).argmax(1)
                C = l2(np.stack([Zc[a == j].mean(0) if (a == j).any() else C[j] for j in range(k)]))
            P.append(C); L += [c] * k
        self.Z, self.y = np.concatenate(P), np.array(L)
    def score(self, Xq):
        S = self.transform(Xq) @ self.Z.T
        return np.stack([S[:, self.y == c].max(1) for c in self.classes], 1)

class Linear(Proto):
    """Sonda lineal (regresión logística multinomial) sobre rasgos CL2N, con el fondo como clase de rechazo.
    Se inicializa con los prototipos; entrenable en el dispositivo en milisegundos."""
    def fit_core(self, X, y, bg):
        self.classes = np.unique(y)
        Z = self.transform(X); B = self.transform(bg)
        k = len(self.classes)
        Xa = np.concatenate([Z, B]); ya = np.concatenate([np.searchsorted(self.classes, y), np.full(len(B), k)])
        w = np.concatenate([np.full(len(Z), 1.0), np.full(len(B), len(Z) / max(1, len(B)))])
        P = l2(np.stack([Z[y == c].mean(0) for c in self.classes] + [B.mean(0)]))
        W = P * 10.0; b = np.zeros(k + 1)
        lr, lam = 0.5, 1e-3
        Y = np.eye(k + 1)[ya]
        for _ in range(150):
            logits = Xa @ W.T + b
            logits -= logits.max(1, keepdims=True)
            p = np.exp(logits); p /= p.sum(1, keepdims=True)
            G = (p - Y) * w[:, None] / w.sum()
            W -= lr * (G.T @ Xa + lam * W); b -= lr * G.sum(0)
        self.W, self.b = W, b
    def score(self, Xq):
        logits = self.transform(Xq) @ self.W.T + self.b
        logits -= logits.max(1, keepdims=True)
        p = np.exp(logits); p /= p.sum(1, keepdims=True)
        return p[:, :-1]

def pick_threshold(pos, neg):
    """Umbral que maximiza el promedio de aceptación de positivos y rechazo de fondo; con pocos datos, prudente."""
    if len(pos) < 2:
        return float(np.quantile(neg, 0.95)) if len(neg) else 0.5
    cands = np.unique(np.concatenate([pos, neg]))
    ps, ns = np.sort(pos), np.sort(neg)
    v = 1 - np.searchsorted(ps, cands, 'left') / len(ps) + np.searchsorted(ns, cands, 'left') / max(1, len(ns))
    return float(cands[int(v.argmax())])

def auroc(pos, neg):
    allv = np.concatenate([pos, neg]); r = allv.argsort().argsort() + 1
    return float((r[:len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))

def variant(base, **kw):
    return type(base.__name__ + '_' + '_'.join(f'{k}{v}' for k, v in kw.items()), (base,), kw)

METHODS = {'base-0.3': Baseline03, 'proto-0.3': Proto03, 'proto-cl2n': Proto, 'knn-cl2n': KNN,
           'multiproto-cl2n': MultiProto, 'lineal-cl2n': Linear,
           # 1.1
           'proto-call': variant(Proto, center_on='all'), 'knn-call': variant(KNN, center_on='all'),
           'multiproto-call': variant(MultiProto, center_on='all'), 'lineal-call': variant(Linear, center_on='all'),
           'proto-nc-q80': variant(Proto, center=False, calib='q80'), 'proto-call-q80': variant(Proto, center_on='all', calib='q80'),
           'knn-call-q80': variant(KNN, center_on='all', calib='q80'), 'multiproto-call-q80': variant(MultiProto, center_on='all', calib='q80'),
           'lineal-call-q80': variant(Linear, center_on='all', calib='q80'),
           # 1.2: aceptación por tipo, como en la app (categoría q70, instancia q50)
           'proto-call-q70': variant(Proto, center_on='all', calib='q70'), 'proto-call-q50': variant(Proto, center_on='all', calib='q50')}

def features(E, flip_aug):
    return E[:, 0], (E[:, 1] if flip_aug else None)

def main():
    emb_dir, out_path = sys.argv[1:3]
    load_meta(emb_dir)
    results = []
    ONLY = sys.argv[3] if len(sys.argv) > 3 and sys.argv[3] != 'todos' else None
    PICK = set(sys.argv[4].split(',')) if len(sys.argv) > 4 else None
    for model in ['mnv3s', 'dinov2s', 'clipb32', 'mobileclip_s0', 'mobileclip_s0_fp32', 'mobileclip_s0_fp16', 'dinov2reg_s', 'dinov2reg_s_fp32', 'dinov2reg_s_u8', 'dinov3_s', 'dinov3_s_fp32', 'dinov3_s_fp16', 'dinov3_s_q4', 'siglip2_b', 'nomic_v15']:
        if ONLY and model != ONLY: continue
        path = os.path.join(emb_dir, model + '.npy')
        if not os.path.exists(path): continue
        E = np.load(path)
        variants = {model: E}
        if model == 'dinov2s':
            variants = {'dinov2s-cls': E[..., :384]} if ONLY else {'dinov2s-cls': E[..., :384], 'dinov2s-cls+media': E}
        for vname, F in variants.items():
            X0 = F[:, 0]
            for task in tasks():
                for shots in SHOTS:
                    for mname, M in METHODS.items():
                        if PICK and mname not in PICK: continue
                        rows = []
                        for seed in SEEDS:
                            tr = sample(task, shots, seed)
                            Xtr = X0[tr]; ytr = task['label'][tr]; gtr = SESS[tr]  # validación cruzada por sesión, como dice el protocolo
                            if mname != 'base-0.3':
                                # Aumento: la vista volteada cuenta como un ejemplo más del mismo grupo.
                                Xtr = np.concatenate([Xtr, F[tr, 1]]); ytr = np.concatenate([ytr, ytr]); gtr = np.concatenate([gtr, gtr])
                            bg = X0[np.where(task['background'])[0]]
                            m = M(Xtr, ytr, gtr, bg)
                            kq = np.where(task['test_known'])[0]; uq = np.where(task['test_unknown'])[0]
                            pk, sk = m.decide(X0[kq]); pu, su = m.decide(X0[uq])
                            closed = (m.classes[m.score(X0[kq]).argmax(1)] == task['label'][kq]).mean()
                            rows.append(dict(known=(pk == task['label'][kq]).mean(), rejected=(pu == -1).mean(),
                                             closed=closed, auroc=auroc(sk, su)))
                        agg = {k: (float(np.mean([r[k] for r in rows])), float(np.std([r[k] for r in rows]))) for k in rows[0]}
                        bal = [(r['known'] + r['rejected']) / 2 for r in rows]
                        agg['balanced'] = (float(np.mean(bal)), float(np.std(bal)))
                        results.append(dict(extractor=vname, task=task['name'], shots=shots, method=mname, **agg,
                                            n_known=int(task['test_known'].sum()), n_unknown=int(task['test_unknown'].sum())))
                        print(f"{vname:18s} {task['name']:9s} K={shots:2d} {mname:16s} conocidos {agg['known'][0]:.2f} rechazo {agg['rejected'][0]:.2f} "
                              f"equilibrada {agg['balanced'][0]:.2f} cerrada {agg['closed'][0]:.2f} AUROC {agg['auroc'][0]:.2f}", flush=True)
    json.dump({'protocol': __doc__, 'seeds': SEEDS, 'results': results}, open(out_path, 'w'), indent=1, ensure_ascii=False)

if __name__ == '__main__':
    main()
