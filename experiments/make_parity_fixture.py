"""Genera test/fixtures/engine-parity.json: un caso real de CORe50 (DINOv2-S CLS) resuelto con el MISMO código
del benchmark, para comprobar que el motor TypeScript de la app decide exactamente igual.
Uso: python3 -I experiments/make_parity_fixture.py <emb_dir> <salida.json>
"""
import base64, json, os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import core50_eval as ev

emb_dir, out = sys.argv[1:3]
ev.load_meta(emb_dir)
F = np.load(os.path.join(emb_dir, 'dinov2s.npy'))[..., :384].astype(np.float32)
X0 = F[:, 0]
task = ev.tasks()[0]
tr = ev.sample(task, 5, 0)
Xtr = np.concatenate([X0[tr], F[tr, 1]]); ytr = np.concatenate([task['label'][tr]] * 2); gtr = np.concatenate([ev.SESS[tr]] * 2)
bg = X0[np.where(task['background'])[0]]
rng = np.random.default_rng(7)
kq = rng.choice(np.where(task['test_known'])[0], 24, replace=False)
uq = rng.choice(np.where(task['test_unknown'])[0], 12, replace=False)
Q = X0[np.concatenate([kq, uq])]

b64 = lambda v: base64.b64encode(np.asarray(v, np.float32).tobytes()).decode()
expected = {}
for name, cls, method in [('proto-call-q80', ev.variant(ev.Proto, center_on='all', calib='q80'), 'proto'),
                          ('multiproto-call-q80', ev.variant(ev.MultiProto, center_on='all', calib='q80'), 'multiproto')]:
    m = cls(Xtr, ytr, gtr, bg)
    pred, score = m.decide(Q)
    expected[name] = {'method': method, 'accept': 0.8, 'threshold': m.threshold,
                      'decisions': [None if p == -1 else str(int(p)) for p in pred], 'scores': [float(s) for s in score]}

json.dump({'source': 'CORe50 (CC BY 4.0), vectores DINOv2-S q8 CLS', 'dimension': 384,
           'samples': [{'vector': b64(x), 'conceptId': str(int(y)), 'group': str(int(g))} for x, y, g in zip(Xtr, ytr, gtr)],
           'background': [b64(x) for x in bg], 'queries': [b64(q) for q in Q], 'expected': expected},
          open(out, 'w'))
print({k: (round(v['threshold'], 4), sum(d is not None for d in v['decisions'])) for k, v in expected.items()}, len(tr), len(bg))
