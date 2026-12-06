"""T2-X: búsqueda libre sobre la partición de búsqueda, congelación del candidato y una sola medida en desarrollo final.

Particiones del lote (fabrica/entrenamiento/t2/datos/README.md):
- entrenamiento (ajuste);
- calibracion (calibrador y umbral, ponderados a la mezcla);
- piloto_maestros, que es la búsqueda: se usa las veces que haga falta;
- desarrollo, que es el desarrollo final: una sola vez y solo con `--final`, tras prerregistrar en
  docs/axiom3/plan-t2x.md.

La cabeza es «lineal» del laboratorio, con negativos (fuera del vocabulario y desconocidos por clase de origen) en la
pérdida, calibrador sigmoide y abstención global con Wilson. La mezcla interna es la agregada de S2 para el
vocabulario T2-X.

    python t2x.py buscar
    python t2x.py final --config <id>      # solo tras el prerregistro
"""
import argparse
import gzip
import hashlib
import json
from pathlib import Path

import numpy as np

import paquetes  # noqa: F401  (sys.path)
from calibracion import ajustar_politica
from ejecutar import pesos_presentes
from metodos import ajustar, l2
from metricas import elegible, medir
from paquetes import DESCONOCIDO
from receta import LOCAL, RAIZ, escribir_json, leer_json

LOTE = LOCAL / "t2x" / "lote"
VEC = LOCAL / "t2x-vec"
SALIDA = RAIZ / "fabrica/entrenamiento/salida/t2x"
MEZCLA = {"vocabulario": 0.4476, "fuera_vocabulario": 0.3914, "desconocido": 0.161}
K3 = RAIZ / "fabrica/evaluacion/registro-t2x/exclusiones-k3.json"
OBJETIVO = {"min_precision": 0.975, "min_wilson_precision": 0.95, "min_li_cobertura": 0.40,
            "min_auroc": 0.90, "max_ece": 0.03}


def cargar():
    filas = []
    for r in sorted(LOTE.glob("manifiesto-*.jsonl.gz")):
        with gzip.open(r, "rt", encoding="utf-8") as f:
            filas += [json.loads(l) for l in f if l.strip()]
    excluir = set(leer_json(K3)["ids"]) if K3.exists() else set()
    return filas, excluir


def representacion(modelo, rep):
    d = VEC / modelo
    cls, media = np.load(d / "cls.npy"), np.load(d / "media.npy")
    return {"cls": cls, "media": media, "cls+media": np.hstack([l2(cls), l2(media)]).astype("<f4")}[rep]


def preparar(filas, excluir):
    ok = np.array([f["id"] not in excluir for f in filas])
    rol = np.array([f["particion"] for f in filas])
    clase = np.array([f["clase"] for f in filas])
    origen = np.array([f"{DESCONOCIDO}:{f.get('clase_origen', '')}" if f["clase"] == DESCONOCIDO else f["clase"]
                       for f in filas])
    grupo = np.array([f'{f["conjunto"]}/{f.get("instancia_fisica", f["grupo"]) if f["particion"] == "entrenamiento" else f["grupo"]}'
                      for f in filas])
    return ok, rol, clase, origen, grupo


def evaluar(config, x, ok, rol, clase, origen, grupo, voc, plan, criterios, particion):
    tr = ok & (rol == "entrenamiento")
    sel = tr & np.isin(clase, voc)
    neg = tr & ~np.isin(clase, voc)
    modelo = ajustar("lineal", x[sel], clase[sel], grupo[sel], 17, plan["ajuste"],
                     negativos=(x[neg], origen[neg], grupo[neg]), regla_negativos=plan["negativos_lineal"])
    crit = dict(criterios, min_wilson_precision=config["umbral"])
    c = ok & (rol == "calibracion")
    lc, dc = modelo.puntuar(x[c])
    peso = pesos_presentes(np.isin(clase[c], modelo.clases), clase[c] == DESCONOCIDO, MEZCLA)
    politica = ajustar_politica(lc, dc, clase[c], grupo[c], modelo.clases, plan["politica_base"], crit, peso)
    e = ok & (rol == particion)
    le, de = modelo.puntuar(x[e])
    pred = politica.aplicar(le, de, modelo.clases)
    m = medir(clase[e], grupo[e], modelo.clases, pred, remuestreos=2000, mezcla=MEZCLA)
    return modelo, politica, m


def resumen(m):
    return {k: m[k] for k in ("precision", "precision_li_conservador", "cobertura_correcta", "ic95_cobertura_correcta",
                              "auroc", "ece_top1", "rechazo_desconocidos", "rechazo_fuera_vocabulario", "n_emitidas")}


def principal():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("orden", choices=["buscar", "final"]); p.add_argument("--config")
    a = p.parse_args()
    plan = leer_json(Path(__file__).with_name("plan-f2.json"))
    criterios = leer_json(RAIZ / "fabrica/evaluacion/criterios.json")["T1"]
    voc = np.array(leer_json(LOTE / "entrega.json")["vocabulario"])
    filas, excluir = cargar()
    ok, rol, clase, origen, grupo = preparar(filas, excluir)
    configs = [{"id": f"{mod}-{rep}-u{u}", "modelo": mod, "rep": rep, "umbral": u}
               for mod in ("dinov2s-q8", "dinov2b-q8-cls") for rep in ("media", "cls+media", "cls")
               for u in (0.90, 0.92, 0.94, 0.95, 0.96)]
    SALIDA.mkdir(parents=True, exist_ok=True)
    if a.orden == "buscar":
        res = []
        for cfg in configs:
            if not (VEC / cfg["modelo"]).exists():
                continue
            _, _, m = evaluar(cfg, representacion(cfg["modelo"], cfg["rep"]), ok, rol, clase, origen, grupo, voc, plan,
                              criterios, "piloto_maestros")
            r = {**cfg, "objetivo": bool(elegible(m, OBJETIVO)), "criterios_t1": bool(elegible(m, criterios)),
                 **resumen(m)}
            res.append(r)
            print(json.dumps({k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items()
                              if k not in ("ic95_cobertura_correcta",)}), flush=True)
        escribir_json(SALIDA / "busqueda.json", {"particion": "piloto_maestros (búsqueda)", "mezcla": MEZCLA,
                                                 "objetivo": OBJETIVO, "excluidas_k3": len(excluir),
                                                 "resultados": res})
        return
    cfg = next(c for c in configs if c["id"] == a.config)
    plan_t2x = (RAIZ / "docs/axiom3/plan-t2x.md").read_text(encoding="utf-8")
    if a.config not in plan_t2x:
        raise PermissionError("El candidato no está prerregistrado en docs/axiom3/plan-t2x.md")
    final = SALIDA / "desarrollo-final.json"
    if final.exists():
        raise FileExistsError("El desarrollo final ya se midió")
    modelo, politica, m = evaluar(cfg, representacion(cfg["modelo"], cfg["rep"]), ok, rol, clase, origen, grupo, voc,
                                  plan, criterios, "desarrollo")
    np.savez(SALIDA / f"{cfg['id']}.npz", **{k: np.asarray(v) for k, v in vars(modelo).items()
                                             if isinstance(v, np.ndarray)})
    escribir_json(SALIDA / f"{cfg['id']}-politica.json", {k: v for k, v in vars(politica).items()}
                  if hasattr(politica, "__dict__") else {})
    escribir_json(final, {"config": cfg, "objetivo": OBJETIVO, "pasa_objetivo": bool(elegible(m, OBJETIVO)),
                          "pasa_criterios_t1": bool(elegible(m, criterios)), "metricas": m})
    print(json.dumps({**cfg, "objetivo": bool(elegible(m, OBJETIVO)), **{k: v for k, v in resumen(m).items()
                                                                       if not isinstance(v, list)}}))


if __name__ == "__main__":
    principal()
