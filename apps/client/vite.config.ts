/// <reference types="vitest/config" />
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath, URL } from 'node:url';

import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import { defineConfig, type Plugin } from 'vite';

const cesiumRoot = fileURLToPath(new URL('../../node_modules/cesium/Build/Cesium', import.meta.url));
const CESIUM_DIRS = ['Workers', 'ThirdParty', 'Assets', 'Widgets'];
const MIME: Record<string, string> = {
  '.js': 'text/javascript',
  '.json': 'application/json',
  '.css': 'text/css',
  '.wasm': 'application/wasm',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.svg': 'image/svg+xml',
  '.xml': 'application/xml',
  '.glb': 'model/gltf-binary',
  '.ktx2': 'image/ktx2',
};

const apiProxy = { '/api': { target: process.env.API_TARGET ?? 'http://127.0.0.1:8000', changeOrigin: false } };

/** Cesium loads workers and assets at runtime from CESIUM_BASE_URL (/cesium): serve them in dev, copy them on build. */
function cesiumAssets(): Plugin {
  return {
    name: 'cesium-assets',
    configureServer(server) {
      server.middlewares.use('/cesium', (req, res, next) => {
        const rel = decodeURIComponent((req.url ?? '/').split('?')[0] ?? '/');
        const file = path.join(cesiumRoot, rel);
        if (!file.startsWith(cesiumRoot) || !fs.existsSync(file) || fs.statSync(file).isDirectory()) {
          next();
          return;
        }
        res.setHeader('Content-Type', MIME[path.extname(file)] ?? 'application/octet-stream');
        res.setHeader('Cache-Control', 'public, max-age=86400');
        fs.createReadStream(file).pipe(res);
      });
    },
    writeBundle(options) {
      const out = path.join(options.dir ?? 'dist', 'cesium');
      for (const dir of CESIUM_DIRS) fs.cpSync(path.join(cesiumRoot, dir), path.join(out, dir), { recursive: true });
    },
  };
}

export default defineConfig({
  plugins: [react(), tailwindcss(), cesiumAssets()],
  define: { CESIUM_BASE_URL: JSON.stringify('/cesium') },
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
  server: { port: Number(process.env.PORT ?? 5173), proxy: apiProxy },
  preview: { port: Number(process.env.PORT ?? 4173), proxy: apiProxy },
  build: {
    target: 'es2022',
    chunkSizeWarningLimit: 6000, // Cesium is one big lazily-loaded chunk
  },
  test: {
    globals: true,
    environment: 'jsdom',
    setupFiles: ['./vitest.setup.ts'],
    css: false,
    include: ['src/**/*.test.{ts,tsx}'],
    coverage: {
      provider: 'v8',
      include: ['src/domain/**', 'src/app/**', 'src/core/**', 'src/view/**'],
      exclude: ['**/*.test.*', '**/__mock__/**', 'src/view/ui/**', 'src/domain/contract.gen.ts'],
      thresholds: { lines: 80, functions: 75, branches: 70, statements: 80 },
    },
  },
});
