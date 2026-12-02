import {defineConfig} from 'vite';

// Rutas relativas: la misma compilación funciona en GitHub Pages (/AXIOM-/) y en un origen dedicado.
export default defineConfig({
  base: './',
  root: 'src',
  publicDir: '../public',
  build: {
    outDir: '../dist',
    emptyOutDir: true,
    target: 'es2022',
    assetsInlineLimit: 0,
    sourcemap: true,
    rollupOptions: {input: 'src/index.html'}
  },
  oxc: {jsx: {runtime: 'automatic', importSource: 'preact'}},
  worker: {format: 'es'},
  server: {host: '127.0.0.1', port: 5173},
  preview: {host: '127.0.0.1', port: 4173}
});
