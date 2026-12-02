import {defineConfig} from 'vite';
import {readFileSync} from 'node:fs';

const pkg = JSON.parse(readFileSync(new URL('./package.json', import.meta.url), 'utf8'));

// Rutas relativas: la misma compilación funciona en GitHub Pages (/AXIOM-/) y en un origen dedicado.
export default defineConfig({
  base: './',
  root: 'src',
  publicDir: '../public',
  define: {'import.meta.env.VITE_APP_VERSION': JSON.stringify(pkg.version)},
  build: {
    outDir: '../dist',
    emptyOutDir: true,
    target: 'es2022',
    assetsInlineLimit: 0,
    sourcemap: true
  },
  oxc: {jsx: {runtime: 'automatic', importSource: 'preact'}},
  worker: {format: 'es'},
  server: {host: '127.0.0.1', port: 5173},
  preview: {host: '127.0.0.1', port: 4173}
});
