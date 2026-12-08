import {defineConfig, devices} from '@playwright/test';

// Chromium es obligatorio; WebKit solo si está instalado (en CI sí). La compatibilidad con iOS/iPadOS real
// se verifica en dispositivos físicos: WebKit de escritorio y Chromium emulado no la sustituyen.
const origin = process.env.AXIOM_E2E_URL ?? 'http://127.0.0.1:3101';
const chromium = {executablePath: process.env.AXIOM_CHROMIUM || undefined};
const webkit = process.env.AXIOM_WEBKIT !== '0';

export default defineConfig({
  testDir: './test/e2e',
  timeout: 120_000,
  expect: {timeout: 30_000},
  workers: 2,
  retries: process.env.CI ? 1 : 0,
  // En CI, además de la lista, cada fallo se publica como anotación de GitHub (legible sin descargar registros).
  reporter: process.env.CI ? [['github'], ['list']] : 'list',
  use: {baseURL: origin, trace: 'off', screenshot: 'only-on-failure'},
  webServer: process.env.AXIOM_E2E_URL ? undefined : {
    command: 'npm run build && npx vite preview --host 127.0.0.1 --port 3101 --strictPort',
    url: origin, reuseExistingServer: !process.env.CI, timeout: 180_000,
  },
  projects: [
    {name: 'chromium-iphone', use: {...devices['iPhone 13'], browserName: 'chromium', launchOptions: chromium}},
    {
      name: 'chromium-ipad-landscape',
      testMatch: /(interface|accessibility|investigate|product_journeys|hud)\.spec\.ts/,
      use: {
        browserName: 'chromium',
        viewport: {width: 1180, height: 820},
        hasTouch: true,
        isMobile: false,
        deviceScaleFactor: 2,
        launchOptions: chromium,
      },
    },
    {name: 'chromium-desktop', testMatch: /(interface|accessibility|investigate)\.spec\.ts/, use: {...devices['Desktop Chrome'], launchOptions: chromium}},
    ...(webkit ? [{name: 'webkit-iphone', testMatch: /(interface|accessibility|experimental|investigate|product_journeys|hud)\.spec\.ts/, use: {...devices['iPhone 13']}}] : []),
  ],
});
