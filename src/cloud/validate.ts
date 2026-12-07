// Los datos remotos se tratan como no confiables: se valida su forma antes de escribirlos en la memoria local.
import {relationKinds} from '../core/types.ts';

const str = (v: unknown, max: number) => typeof v === 'string' && v.length <= max;
const optStr = (v: unknown, max: number) => v === undefined || v === null || str(v, max);
const num = (v: unknown) => typeof v === 'number' && Number.isFinite(v);
const bool = (v: unknown) => v === undefined || typeof v === 'boolean';
const idOk = (v: unknown) => typeof v === 'string' && /^[A-Za-z0-9:_-]{1,120}$/.test(v);

export function validateRemote(collection: string, id: string, data: unknown): boolean {
  if (data === null) return idOk(id);
  if (!data || typeof data !== 'object' || Array.isArray(data)) return false;
  const d = data as Record<string, unknown>;
  if (d['id'] !== id || !idOk(id)) return false;
  switch (collection) {
    case 'concept':
      return str(d['name'], 80) && (d['kind'] === 'category' || d['kind'] === 'instance') && num(d['createdAt']) && num(d['updatedAt']) &&
        optStr(d['parentId'], 120) && optStr(d['description'], 1200) && bool(d['deleted']) &&
        (d['attributes'] === undefined || (Array.isArray(d['attributes']) && d['attributes'].length <= 24 &&
          d['attributes'].every(a => a && str(a.name, 60) && str(a.value, 160))));
    case 'example':
      return idOk(d['conceptId']) && str(d['group'], 120) && num(d['createdAt']) && bool(d['negative']) && bool(d['deleted']) &&
        typeof d['vectors'] === 'object' && d['vectors'] !== null &&
        Object.entries(d['vectors'] as object).every(([key, value]) => /^[a-z0-9-]{1,40}$/.test(key) && str(value, 12000) && /^[A-Za-z0-9+/]*=*$/.test(value as string)) &&
        (d['thumb'] === undefined || (str(d['thumb'], 60000) && /^data:image\/jpeg;base64,[A-Za-z0-9+/]+=*$/.test(d['thumb'] as string)));
    case 'fact':
      return idOk(d['subject']) && (relationKinds as readonly string[]).includes(d['relation'] as string) && str(d['object'], 120) &&
        ['confirmed', 'hypothesis', 'rejected'].includes(d['status'] as string) && num(d['createdAt']) && num(d['updatedAt']) &&
        optStr(d['evidence'], 600) && bool(d['deleted']);
    case 'evaluation':
      return num(d['at']) && str(d['extractor'], 40) && str(d['method'], 40) && num(d['heldOutTotal']) && Array.isArray(d['perConcept']);
    case 'version':
      return num(d['at']) && str(d['reason'], 200) && Array.isArray(d['exampleIds']) && Array.isArray(d['conceptIds']);
    case 'experience':
      return num(d['at']) && str(d['group'], 120) && ['correct', 'wrong', 'corrected', 'category-only', 'unknown-ok', 'unsure'].includes(d['verdict'] as string) &&
        (d['truth'] === null || idOk(d['truth'])) && str(d['outcome'], 20) && typeof d['predicted'] === 'object' && d['predicted'] !== null &&
        Array.isArray(d['learned']) && d['learned'].length <= 4 && d['learned'].every(idOk) && str(d['explanation'], 600) && bool(d['deleted']) && bool(d['resolved']) &&
        typeof d['vectors'] === 'object' && d['vectors'] !== null &&
        Object.entries(d['vectors'] as object).every(([key, value]) => /^[a-z0-9-]{1,40}$/.test(key) && str(value, 12000) && /^[A-Za-z0-9+/]*=*$/.test(value as string)) &&
        (d['thumb'] === undefined || (str(d['thumb'], 60000) && /^data:image\/jpeg;base64,[A-Za-z0-9+/]+=*$/.test(d['thumb'] as string)));
    case 'policy':
      return num(d['at']) && ['adopted', 'rejected', 'rollback', 'restored', 'proposed'].includes(d['kind'] as string) && str(d['reason'], 400) &&
        typeof d['config'] === 'object' && d['config'] !== null && bool(d['deleted']);
    case 'session':
      return str(d['title'], 160) && str(d['sceneTag'], 80) && ['observe', 'ramp', 'pendulum', 'zones', 'demo', 'video'].includes(d['mode'] as string) &&
        num(d['startedAt']) && num(d['endedAt']) && num(d['durationSec']) && Array.isArray(d['events']) && Array.isArray(d['trajectories']) && bool(d['deleted']);
    case 'rule':
      return str(d['name'], 120) && str(d['naturalText'], 600) && typeof d['trigger'] === 'string' && typeof d['measure'] === 'string' &&
        bool(d['enabled']) && num(d['createdAt']) && num(d['updatedAt']) && bool(d['deleted']);
    case 'hypothesis':
      return str(d['title'], 140) && str(d['statement'], 600) && ['open', 'supported', 'refuted', 'inconclusive'].includes(d['status'] as string) &&
        num(d['createdAt']) && num(d['updatedAt']) && bool(d['deleted']);
    case 'source':
      return str(d['name'], 140) && (d['kind'] === 'csv' || d['kind'] === 'sensor') && Array.isArray(d['columns']) && Array.isArray(d['rows']) &&
        num(d['importedAt']) && bool(d['deleted']);
    case 'learning':
      return num(d['createdAt']) && ['proposed', 'adopted', 'reverted'].includes(d['status'] as string) && str(d['title'], 160) &&
        str(d['explanation'], 800) && bool(d['deleted']);
    default:
      return false;
  }
}
