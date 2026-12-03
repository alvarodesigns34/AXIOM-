"""Extrae vectores de CORe50 con cada extractor candidato (original + volteo horizontal).
Uso: python3 -I experiments/embed.py <core50_dir> <models_dir> <salida_dir>
Los mismos ONNX se usarían en el navegador con ONNX Runtime Web; el preprocesado replica el de la app.
"""
import json, os, sys, time
import numpy as np
from PIL import Image
import onnxruntime as ort

root, models, out = sys.argv[1:4]
os.makedirs(out, exist_ok=True)
names = json.load(open(os.path.join(root, 'manifest.json')))
paths = [os.path.join(root, *n.split('/')[-3:]) for n in names]
rel = ['/'.join(n.split('/')[-3:]) for n in names]

def load(path, size):
    im = Image.open(path).convert('RGB').resize((size, size), Image.BICUBIC)
    a = np.asarray(im, dtype=np.float32) / 255.0
    return a, a[:, ::-1, :]

def norm(a, mean, std):
    return ((a - np.array(mean, np.float32)) / np.array(std, np.float32)).transpose(2, 0, 1)

opts = ort.SessionOptions(); opts.intra_op_num_threads = 4
specs = {
    'dinov2s': ('dinov2s_q8.onnx', 224, [0.485, 0.456, 0.406], [0.229, 0.224, 0.225]),
    'clipb32': ('clipb32_vision_q8.onnx', 224, [0.48145466, 0.4578275, 0.40821073], [0.26862954, 0.26130258, 0.27577711]),
    'mobileclip_s0': ('mobileclip_s0_vision_q8.onnx', 256, [0, 0, 0], [1, 1, 1]),
    # Sin cuantizar (Xenova/mobileclip_s0, onnx/vision_model.onnx): la versión q8 da vectores casi aleatorios.
    # Licencia apple-amlr: solo investigación no comercial; se mide aquí pero no se distribuye con la app.
    'mobileclip_s0_fp32': ('mobileclip_s0_vision_fp32.onnx', 256, [0, 0, 0], [1, 1, 1]),
    'mobileclip_s0_fp16': ('mobileclip_s0_vision_fp16.onnx', 256, [0, 0, 0], [1, 1, 1]),
    # AXIOM 2.0, candidatos con licencia permisiva (ver docs/extractores.md). Quinto campo: cómo se obtiene el vector.
    'dinov2reg_s': ('dinov2reg_s_int8.onnx', 224, [0.485, 0.456, 0.406], [0.229, 0.224, 0.225], 'cls'),
    # Control de cuantización: el mismo modelo sin cuantizar y con uint8 (como el DINOv2-S de la app).
    'dinov2reg_s_fp32': ('dinov2reg_s_model.onnx', 224, [0.485, 0.456, 0.406], [0.229, 0.224, 0.225], 'cls'),
    'dinov2reg_s_u8': ('dinov2reg_s_model_quantized.onnx', 224, [0.485, 0.456, 0.406], [0.229, 0.224, 0.225], 'cls'),
    'dinov3_s': ('dinov3_s_q8.onnx', 224, [0.485, 0.456, 0.406], [0.229, 0.224, 0.225], 'pooler'),
    'dinov3_s_fp32': ('dinov3fp32/model.onnx', 224, [0.485, 0.456, 0.406], [0.229, 0.224, 0.225], 'pooler'),
    'dinov3_s_fp16': ('dinov3fp16/model.onnx', 224, [0.485, 0.456, 0.406], [0.229, 0.224, 0.225], 'pooler'),
    'dinov3_s_q4': ('dinov3q4/model_q4.onnx', 224, [0.485, 0.456, 0.406], [0.229, 0.224, 0.225], 'pooler'),
    'siglip2_b': ('siglip2_b_vision_int8.onnx', 224, [0.5, 0.5, 0.5], [0.5, 0.5, 0.5], 'pooler'),
    'nomic_v15': ('nomic_v15_int8.onnx', 224, [0.48145466, 0.4578275, 0.40821073], [0.26862954, 0.26130258, 0.27577711], 'cls'),
}
only = sys.argv[4].split(',') if len(sys.argv) > 4 else None
for key, spec in specs.items():
    file, size, mean, std = spec[:4]
    pool = spec[4] if len(spec) > 4 else None
    if only and key not in only: continue
    sess = ort.InferenceSession(os.path.join(models, file), opts)
    feats, t0 = [], time.time()
    for i in range(0, len(paths), 16):
        batch = []
        for p in paths[i:i + 16]:
            a, f = load(p, size)
            batch += [norm(a, mean, std), norm(f, mean, std)]
        x = np.stack(batch).astype(np.float32)
        outs = sess.run(None, {'pixel_values': x})
        y = outs[0]
        if pool == 'pooler': y = outs[1]
        elif pool == 'cls': y = y[:, 0]
        elif key == 'dinov2s':
            y = np.concatenate([y[:, 0], y[:, 1:].mean(1)], axis=1)  # CLS | media de parches
        feats.append(y.reshape(-1, 2, y.shape[-1]))
    feats = np.concatenate(feats)
    np.save(os.path.join(out, key + '.npy'), feats.astype(np.float32))
    print(key, feats.shape, f'{(time.time() - t0) / len(paths) * 1000 / 2:.1f} ms/imagen', flush=True)

if not only or 'mnv3s' in only:
    from ai_edge_litert.interpreter import Interpreter
    it = Interpreter(os.path.join(models, 'mnv3s.tflite'), num_threads=4); it.allocate_tensors()
    inp, outp = it.get_input_details()[0]['index'], it.get_output_details()[0]['index']
    feats, t0 = [], time.time()
    for p in paths:
        a, f = load(p, 224)
        pair = []
        for v in (a, f):
            # Entrada en [0, 1], como la normaliza MediaPipe en la app (comprobado: coseno 0,98-0,99 frente al
            # navegador). La versión anterior usaba [-1, 1] y daba resultados casi al azar.
            it.set_tensor(inp, v[None].astype(np.float32)); it.invoke()
            pair.append(it.get_tensor(outp)[0].copy())
        feats.append(pair)
    feats = np.array(feats, np.float32)
    np.save(os.path.join(out, 'mnv3s.npy'), feats)
    print('mnv3s', feats.shape, f'{(time.time() - t0) / len(paths) * 1000 / 2:.1f} ms/imagen', flush=True)
json.dump(rel, open(os.path.join(out, 'names.json'), 'w'))
