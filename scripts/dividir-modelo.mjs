// Divide un modelo en partes de como mucho 15 MB para que ningún binario de git supere el límite de 20 MB.
// La app las descarga en orden, las concatena y verifica el SHA-256 del modelo completo (src/perception/models.ts).
// Uso: node scripts/dividir-modelo.mjs public/models/dinov2s-q8.onnx
import {readFile, writeFile} from 'node:fs/promises';
import {createHash} from 'node:crypto';

const PARTE = 15_000_000;
for (const ruta of process.argv.slice(2)) {
  const bytes = await readFile(ruta);
  const partes = [];
  for (let i = 0, n = 0; i < bytes.length; i += PARTE, n++) {
    const destino = `${ruta}.part${n}`;
    await writeFile(destino, bytes.subarray(i, i + PARTE));
    partes.push(destino);
  }
  console.log(ruta, bytes.length, 'bytes', createHash('sha256').update(bytes).digest('hex'), '→', partes.join(', '));
}
