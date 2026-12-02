import { spawn, spawnSync } from 'node:child_process';
import { parseArgs } from 'node:util';

const {values} = parseArgs({options:{
  host:{type:'string',default:'0.0.0.0'},
  port:{type:'string',default:'3000'},
  strictPort:{type:'boolean'}
}});
const build = spawnSync(process.execPath,['scripts/build.mjs'],{stdio:'inherit'});
if (build.status !== 0) process.exit(1);
const windows = process.platform === 'win32';
const server = spawn(windows ? 'py' : 'python3',[
  ...(windows ? ['-3'] : []),
  '-m','http.server',values.port,'--bind',values.host,'--directory','dist'
],{stdio:'inherit'});
server.on('error',error => {
  console.error(error.message);
  process.exitCode = 1;
});
server.on('exit',code => process.exitCode = code ?? 1);
