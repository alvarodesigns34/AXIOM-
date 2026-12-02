import {defineConfig,devices} from '@playwright/test';

const origin=process.env.AXIOM_E2E_URL??'http://127.0.0.1:3101';
export default defineConfig({
  testDir:'./test/e2e',
  timeout:65000,
  expect:{timeout:20000},
  workers:2,
  use:{baseURL:origin,trace:'retain-on-failure',screenshot:'only-on-failure'},
  webServer:process.env.AXIOM_E2E_URL ? undefined : {
    command:'npm run dev -- --host 127.0.0.1 --port 3101',
    url:origin,reuseExistingServer:false
  },
  projects:[
    {name:'chromium-mobile',testIgnore:'lab.spec.js',use:{...devices['iPhone 13'],browserName:'chromium',
      launchOptions:{executablePath:process.env.AXIOM_CHROMIUM || undefined,args:['--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader']}}},
    {name:'webkit-mobile',testIgnore:'lab.spec.js',use:{...devices['iPhone 13'],browserName:'webkit'}},
    {name:'chromium-lab',testMatch:'lab.spec.js',dependencies:['chromium-mobile','webkit-mobile','chromium-desktop'],
      use:{...devices['iPhone 13'],browserName:'chromium',
        launchOptions:{executablePath:process.env.AXIOM_CHROMIUM || undefined,args:['--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader']}}},
    {name:'chromium-desktop',testMatch:'accessibility.spec.js',use:{...devices['Desktop Chrome'],browserName:'chromium',
      launchOptions:{executablePath:process.env.AXIOM_CHROMIUM || undefined}}}
  ]
});
