// Fase 2: Revisa con Mistral (vía Supabase Edge Function `axiom` v7) una muestra de los casos más informativos del `pool`
// (NUNCA de `reservado`), contrasta cada etiqueta contra 2 fuentes independientes (Wikimedia Commons + SigLIP 2 zero-shot)
// y genera el informe de concordancia, discrepancias y diagnóstico de qué datos faltan.
// Uso: AXIOM_TEST_EMAIL=... AXIOM_TEST_PASSWORD=... node fabrica/entrenamiento/t5/revisar_con_mistral.mjs [max_fotos=32]
import {readFileSync, writeFileSync, existsSync} from 'node:fs';
import {execFileSync} from 'node:child_process';
import {resolve} from 'node:path';

const RAIZ = resolve(new URL('../../..', import.meta.url).pathname);
const config = JSON.parse(readFileSync(resolve(RAIZ, 'src/cloud-config.json'), 'utf8'));
const clasesEs = JSON.parse(readFileSync(resolve(RAIZ, 'public/models/t4-clases-es.json'), 'utf8'));
const selPath = resolve(RAIZ, 'local/t5/seleccion_mistral_pool.json');
const outPath = resolve(RAIZ, 'local/t5/revision_mistral_pool.json');

const email = process.env.AXIOM_TEST_EMAIL;
const password = process.env.AXIOM_TEST_PASSWORD;
const maxFotos = Number(process.argv[2] ?? 32);
if (!email || !password) throw new Error('Define AXIOM_TEST_EMAIL y AXIOM_TEST_PASSWORD en el entorno.');

const norm = s => String(s ?? '').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/[^a-z0-9 ]+/g, ' ').replace(/\s+/g, ' ').trim();

// Mapa de sinónimos comunes en español hacia los 90 IDs de taxonomía
const SINONIMOS = {
  'taza': 'taza', 'pocillo': 'taza', 'mug': 'taza', 'tazon': 'taza',
  'horno': 'horno', 'horno electrico': 'horno', 'horno de cocina': 'horno', 'cocina': 'horno',
  'microondas': 'microondas', 'horno microondas': 'microondas',
  'hervidor': 'hervidor', 'hervidor electrico': 'hervidor', 'pava electrica': 'hervidor', 'tetera electrica': 'hervidor',
  'tetera': 'tetera',
  'jarra': 'jarra', 'garrafa': 'jarra', 'cantaro': 'jarra',
  'naranja': 'naranja', 'mandarina': 'naranja',
  'limon': 'limon', 'lima': 'limon',
  'mesa': 'mesa', 'escritorio': 'mesa', 'mesita': 'mesa',
  'mando': 'mando', 'control remoto': 'mando', 'mando a distancia': 'mando', 'telemando': 'mando',
  'cuenco': 'cuenco', 'bol': 'cuenco', 'ensaladera': 'cuenco', 'tazon hondo': 'cuenco',
  'botella': 'botella', 'cantimplora': 'botella', 'termo': 'botella',
  'copa': 'copa', 'copa de vino': 'copa',
  'teclado': 'teclado',
  'raton': 'raton', 'mouse': 'raton',
  'portatil': 'portatil', 'ordenador portatil': 'portatil', 'laptop': 'portatil',
  'monitor': 'monitor', 'pantalla de ordenador': 'monitor', 'pantalla': 'monitor',
  'televisor': 'televisor', 'television': 'televisor', 'tele': 'televisor', 'tv': 'televisor',
  'silla': 'silla', 'taburete': 'silla', 'sillon': 'sofa',
  'sofa': 'sofa', 'divan': 'sofa',
  'lampara': 'lampara', 'flexo': 'lampara', 'foco': 'lampara',
  'plato': 'plato', 'bandeja': 'plato',
  'libro': 'libro', 'cuaderno': 'libro', 'libreta': 'libro',
  'reloj': 'reloj', 'despertador': 'reloj', 'cronometro': 'reloj',
  'gafas': 'gafas', 'lentes': 'gafas', 'anteojos': 'gafas',
  'boligrafo': 'boligrafo', 'pluma': 'boligrafo', 'lapiz': 'boligrafo', 'rotulador': 'boligrafo',
  'tijeras': 'tijeras', 'tijera': 'tijeras',
  'martillo': 'martillo', 'mazo': 'martillo',
  'taladro': 'taladro', 'atornillador': 'taladro',
  'guitarra': 'guitarra', 'ukelele': 'guitarra',
  'planta': 'planta', 'maceta': 'planta', 'suculenta': 'planta', 'cactus': 'planta',
  'mochila': 'mochila', 'morral': 'mochila',
  'zapato': 'zapato', 'zapatilla': 'zapato', 'bota': 'zapato', 'calzado': 'zapato',
  'paraguas': 'paraguas', 'sombrilla': 'paraguas',
  'manzana': 'manzana',
  'platano': 'platano', 'banana': 'platano',
  'pan': 'pan', 'barra de pan': 'pan', 'hogaza': 'pan', 'baguette': 'pan', 'tostada': 'pan',
  'sarten': 'sarten', 'cazo': 'sarten', 'olla': 'sarten',
  'cuchara': 'cuchara', 'cucharilla': 'cuchara', 'cucharon': 'cuchara',
  'tenedor': 'tenedor',
  'cuchillo': 'cuchillo_cocina', 'cuchillo de cocina': 'cuchillo_cocina', 'navaja': 'cuchillo_cocina',
  'cafetera': 'cafetera', 'cafetera italiana': 'cafetera', 'cafetera expreso': 'cafetera',
  'batidora': 'batidora', 'licuadora': 'batidora', 'amasadora': 'batidora',
  'ventilador': 'ventilador',
  'snowboard': 'snowboard', 'tabla de snowboard': 'snowboard',
  'esquis': 'esquis', 'esqui': 'esquis',
  'sandwich': 'sandwich', 'bocadillo': 'sandwich', 'emparedado': 'sandwich',
  'perrito caliente': 'perrito_caliente', 'hot dog': 'perrito_caliente',
  'bolso': 'bolso', 'cartera': 'bolso', 'bolsa': 'bolsa',
  'caja': 'caja', 'maleta': 'maleta', 'pastel': 'pastel', 'tarta': 'pastel', 'donut': 'donut', 'rosquilla': 'donut',
  'cojin': 'cojin', 'almohada': 'cojin', 'cama': 'cama', 'estanteria': 'estanteria',
  'fregadero': 'fregadero', 'lavabo': 'fregadero', 'frigorifico': 'frigorifico', 'nevera': 'frigorifico',
  'lavadora': 'lavadora', 'inodoro': 'inodoro', 'vela': 'vela', 'lata': 'lata', 'jarron': 'jarron', 'florero': 'jarron',
  'toalla': 'toalla', 'tomate': 'tomate', 'zanahoria': 'zanahoria', 'brocoli': 'brocoli', 'huevo': 'huevo',
  'pizza': 'pizza', 'pelota': 'pelota', 'balon': 'pelota', 'peluche': 'peluche', 'raqueta': 'raqueta',
  'auriculares': 'auriculares', 'cascos': 'auriculares', 'movil': 'movil', 'telefono': 'movil', 'smartphone': 'movil',
  'tableta': 'tableta', 'tablet': 'tableta', 'ipad': 'tableta', 'calculadora': 'calculadora', 'regla': 'regla',
  'bombilla': 'bombilla', 'banco': 'banco', 'cubo de basura': 'cubo_basura', 'papelera': 'cubo_basura',
};

const esToId = new Map();
for (const [id, es] of Object.entries(clasesEs)) {
  esToId.set(norm(id.replace(/_/g, ' ')), id);
  esToId.set(norm(es), id);
}
for (const [k, v] of Object.entries(SINONIMOS)) esToId.set(norm(k), v);

function mapearClaseMistral(label, category) {
  for (const raw of [label, category]) {
    const n = norm(raw);
    if (!n) continue;
    if (esToId.has(n)) return esToId.get(n);
    // Buscar coincidencia por palabra o frase contenida (priorizando frases largas)
    const keys = [...esToId.keys()].sort((a, b) => b.length - a.length);
    for (const k of keys) {
      if (k.length >= 4 && (` ${n} `.includes(` ${k} `))) return esToId.get(k);
    }
  }
  return 'desconocido';
}

/** Recodifica la foto a JPEG limpio (sin EXIF/ICC/comentarios, máx 448 px) exactamente como exige handler.js. */
function prepararJpegLimpio(rutaAbs) {
  const py = `
import base64, sys
from io import BytesIO
from PIL import Image
im = Image.open(sys.argv[1]).convert('RGB')
im.thumbnail((448, 448), Image.Resampling.BICUBIC)
if min(im.size) < 32:
    im = im.resize((max(32, im.size[0]), max(32, im.size[1])))
buf = BytesIO()
im.save(buf, format='JPEG', quality=82, optimize=False, icc_profile=None, exif=b'')
# Eliminar cualquier segmento APP1-APP15 / COM por seguridad
raw = buf.getvalue()
out = bytearray(raw[:2])
i = 2
while i + 4 < len(raw):
    if raw[i] != 0xff:
        out.extend(raw[i:]); break
    m = raw[i+1]
    if m == 0xda:
        out.extend(raw[i:]); break
    ln = raw[i+2]*256 + raw[i+3]
    if (0xe1 <= m <= 0xef) or m == 0xfe:
        i += 2 + ln; continue
    out.extend(raw[i:i+2+ln])
    i += 2 + ln
print(base64.b64encode(bytes(out)).decode('ascii'))
`;
  const b64 = execFileSync(resolve(RAIZ, 'fabrica/entrenamiento/local/venv/bin/python'), ['-c', py, rutaAbs], {encoding: 'utf8'}).trim();
  return 'data:image/jpeg;base64,' + b64;
}

async function main() {
  const loginRes = await fetch(config.url + '/auth/v1/token?grant_type=password', {
    method: 'POST',
    headers: {apikey: config.publishableKey, 'Content-Type': 'application/json'},
    body: JSON.stringify({email, password}),
  });
  const session = await loginRes.json();
  if (!loginRes.ok || !session.access_token) throw new Error('Error de login Supabase: ' + JSON.stringify(session));

  const callEdge = async body => {
    const t0 = performance.now();
    const res = await fetch(config.url + '/functions/v1/' + config.function, {
      method: 'POST',
      headers: {
        apikey: config.publishableKey,
        authorization: 'Bearer ' + session.access_token,
        'Content-Type': 'application/json',
        origin: 'https://alvarodesigns34.github.io',
      },
      body: JSON.stringify(body),
    });
    return {status: res.status, ms: Math.round(performance.now() - t0), body: await res.json().catch(() => ({}))};
  };

  const seleccion = JSON.parse(readFileSync(selPath, 'utf8')).slice(0, maxFotos);
  const previos = existsSync(outPath) ? JSON.parse(readFileSync(outPath, 'utf8')).items ?? [] : [];
  const yaHechos = new Map(previos.map(x => [x.id, x]));

  const resultados = [...previos];
  let costeTotal = previos.reduce((a, x) => a + (x.coste_microusd ?? 0), 0);

  for (let idx = 0; idx < seleccion.length; idx++) {
    const item = seleccion[idx];
    if (yaHechos.has(item.id)) continue;

    const image = prepararJpegLimpio(resolve(RAIZ, item.archivo));
    const resp = await callEdge({
      action: 'analyze',
      mode: 'identify',
      consent: true,
      image,
      question: '¿Qué objeto principal aparece en la imagen (o es solo una superficie, sombra o reflejo sin objeto claro)? Identifícalo en español y señala qué rasgo visual lo distingue de objetos parecidos.',
      context: {detector: [], memoria: 'evaluacion-offline'},
    });

    if (resp.status === 429 && resp.body?.code === 'busy') {
      console.log('[espera] límite por minuto, pausando 12s...');
      await new Promise(r => setTimeout(r, 12_000));
      idx--;
      continue;
    }
    if (resp.status !== 200 || !resp.body?.answer) {
      console.log(`[aviso] ${item.id} HTTP ${resp.status}:`, resp.body?.error ?? resp.body);
      if (resp.body?.code === 'budget') break;
      await new Promise(r => setTimeout(r, 8500));
      continue;
    }

    const ans = resp.body.answer;
    const claseMistral = mapearClaseMistral(ans.label, ans.category);
    const coste = Number(resp.body.cost ?? 0);
    costeTotal += coste;

    // Contraste con las 2 fuentes independientes: Commons (metadato primario) y SigLIP 2 zero-shot
    const coincideCommons = claseMistral === item.clase_fuente;
    const coincideSiglip2 = claseMistral === item.siglip2_zs_pred;
    const commonsYSiglip2 = item.clase_fuente === item.siglip2_zs_pred;
    let consenso = 'ambiguo_descartar';
    let etiquetaVerificada = null;
    if (coincideCommons && coincideSiglip2) {
      consenso = 'triple_consenso';
      etiquetaVerificada = claseMistral;
    } else if (coincideCommons) {
      consenso = 'consenso_mistral_commons';
      etiquetaVerificada = claseMistral;
    } else if (coincideSiglip2) {
      consenso = 'consenso_mistral_siglip2';
      etiquetaVerificada = claseMistral;
    } else if (commonsYSiglip2) {
      consenso = 'mistral_discrepa_fuentes_coinciden';
      etiquetaVerificada = item.clase_fuente;
    }

    const reg = {
      ...item,
      mistral_label: ans.label,
      mistral_category: ans.category,
      mistral_confidence: ans.confidence,
      mistral_distinguishing: ans.distinguishing ?? [],
      mistral_follow_up: ans.follow_up ?? '',
      mistral_clase_90: claseMistral,
      coste_microusd: coste,
      cached: Boolean(resp.body.cached),
      ms: resp.ms,
      coincide_commons: coincideCommons,
      coincide_siglip2: coincideSiglip2,
      consenso,
      etiqueta_verificada: etiquetaVerificada,
    };
    resultados.push(reg);
    yaHechos.set(item.id, reg);

    console.log(
      `[mistral ${resultados.length}/${seleccion.length}] ${item.clase_fuente} | T4v2=${item.t4v2_pred}(${item.t4v2_fuerte?'F':'a'}) | SigLIP2=${item.siglip2_zs_pred} | Mistral=${ans.label}->${claseMistral} | ${consenso} ($${(coste/1e6).toFixed(5)})`,
    );

    writeFileSync(outPath, JSON.stringify(resumir(resultados, costeTotal), null, 2));
    // Respetar tope de 8 llamadas/min de Supabase Edge Function
    if (!resp.body.cached) await new Promise(r => setTimeout(r, 8200));
  }

  const finalOut = resumir(resultados, costeTotal);
  writeFileSync(outPath, JSON.stringify(finalOut, null, 2));
  console.log('RESUMEN MISTRAL:', JSON.stringify(finalOut.resumen, null, 2));
}

function resumir(items, costeTotal) {
  const n = items.length;
  const counts = {};
  const carenciasPorClase = {};
  for (const r of items) {
    counts[r.consenso] = (counts[r.consenso] ?? 0) + 1;
    if (r.etiqueta_verificada && r.t4v2_pred !== r.etiqueta_verificada) {
      const k = r.etiqueta_verificada;
      carenciasPorClase[k] = carenciasPorClase[k] ?? {errores_t4v2: 0, confusiones: [], rasgos_clave: []};
      carenciasPorClase[k].errores_t4v2++;
      carenciasPorClase[k].confusiones.push(r.t4v2_pred);
      carenciasPorClase[k].rasgos_clave.push(...(r.mistral_distinguishing ?? []).slice(0, 2));
    }
  }
  return {
    fecha: '2026-12-07',
    modelo: 'mistral-large-2512 (vía Supabase Edge Function axiom v7)',
    resumen: {
      revisados: n,
      coste_total_microusd: costeTotal,
      coste_total_usd: Number((costeTotal / 1e6).toFixed(6)),
      concordancia_mistral_vs_commons_pct: Number(((items.filter(x => x.coincide_commons).length / Math.max(1, n)) * 100).toFixed(1)),
      concordancia_mistral_vs_siglip2_pct: Number(((items.filter(x => x.coincide_siglip2).length / Math.max(1, n)) * 100).toFixed(1)),
      concordancia_mistral_al_menos_una_fuente_pct: Number(((items.filter(x => x.coincide_commons || x.coincide_siglip2).length / Math.max(1, n)) * 100).toFixed(1)),
      por_consenso: counts,
      clases_prioritarias_para_ampliar_datos: Object.entries(carenciasPorClase)
        .sort((a, b) => b[1].errores_t4v2 - a[1].errores_t4v2)
        .map(([clase, info]) => ({clase, ...info})),
    },
    items,
  };
}

main().catch(err => { console.error(err); process.exit(1); });
