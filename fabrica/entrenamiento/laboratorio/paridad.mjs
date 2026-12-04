import {readFile} from 'node:fs/promises';
import {loadHead, suggest} from '../../../src/perception/prior.ts';

const texto = await readFile(process.argv[2], 'utf8');
const documento = JSON.parse(texto);
const cabeza = await loadHead(documento, {espacio: documento.espacio, taxonomia: documento.taxonomia});
const fragmentos = [];
for await (const parte of process.stdin) fragmentos.push(parte);
const vectores = JSON.parse(Buffer.concat(fragmentos));
process.stdout.write(JSON.stringify(vectores.map(vector => suggest(cabeza, vector))));
