import {defineConfig, devices} from '@playwright/test';

// Chromium es obligatorio; WebKit solo si está instalado (en CI sí). La compatibilidad con iOS real
// se verifica en un iPhone físico: WebKit de escritorio no la demuestra.
const origin = process.env.AXIOM_E2E_URL ?? 'http://127.0.0.1:3101';
const chromium = {executablePath: process.env.AXIOM_CHROMIUM || undefined};
const webkit = process.env.AXIOM_WEBKIT !== '0';

export default defineConfig({
  testDir: './test/e2e',
  timeout: 120_000,
  expect: {timeout: 30_000},
  workers: 2,
  retries: process.env.CI ? 1 : 0,
  use: {baseURL: origin, trace: 'off', screenshot: 'only-on-failure'},
  webServer: process.env.AXIOM_E2E_URL ? undefined : {
    command: 'npm run build && npx vite preview --host 127.0.0.1 --port 3101 --strictPort',
    url: origin, reuseExistingServer: !process.env.CI, timeout: 180_000,
  },
  projects: [
    {name: 'chromium-iphone', use: {...devices['iPhone 13'], browserName: 'chromium', launchOptions: chromium}},
    {name: 'chromium-desktop', testMatch: /(interface|accessibility|investigate)\.spec\.ts/, use: {...devices['Desktop Chrome'], launchOptions: chromium}},
    ...(webkit ? [{name: 'webkit-iphone', testMatch: /(interface|accessibility|experimental|investigate)\.spec\.ts/, use: {...devices['iPhone 13']}}] : []),
  ],
});
