// From frontend after npm ci, run node scripts/check-bosch-matrix.mjs [existing screenshot directory]. Requires Chrome.
import { join } from 'node:path';
import { createServer } from 'vite';
import { chromium } from 'playwright';
import assert from 'node:assert/strict';
const server = await createServer({
  server: { host: '127.0.0.1', port: 0, open: false },
  logLevel: 'error',
});
await server.listen();
let browser;
try {
  browser = await chromium.launch({ channel: 'chrome', headless: true });
  const page = await browser.newPage();
  page.on('pageerror', (e) => console.log(e.message.slice(0, 120)));
  await page.route('**/matrix-check', (route) =>
    route.fulfill({ contentType: 'text/html', body: '<div id="root"></div>' }),
  );
  await page.goto(server.resolvedUrls.local[0] + 'matrix-check');
  await page.evaluate(async () => {
    const { createApp, ref, h } = await import('/node_modules/.vite/deps/vue.js');
    const { default: Matrix } = await import('/src/views/data/BoschStepMatrix.vue');
    const entries = [
      {
        experimentId: 4,
        file: { id: 5, file_path: 'raw/Day_2024_08_05.nc' },
        catalog: {
          date: '2024-08-05',
          process_file_id: 6,
          wafers: ['Wafer_01', 'Wafer_02'].map((asset_id) => ({
            asset_id,
            steps: ['etch', 'passivation'].map((step_id) => ({
              step_id,
              intervals: [],
              acquisition_count: 10,
            })),
          })),
        },
      },
    ];
    const v = ref([]);
    createApp({
      render: () =>
        h(Matrix, {
          entries,
          modelValue: v.value,
          'onUpdate:modelValue': (next) => (v.value = next),
        }),
    }).mount('#root');
  });
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 720 });

    const click = async (name) =>
      page.getByRole('button', { name: '2024-08-05, ' + name }).click({ timeout: 3000 });
    for (const name of [
      'Etch, Wafer_01',
      'Etch, Wafer_02',
      'Passivation, Wafer_01',
      'Etch, Wafer_01',
    ])
      await click(name);
    const picks = await page
      .locator('button[aria-pressed=true]')
      .evaluateAll((els) => els.map((e) => e.ariaLabel).sort());
    assert.deepEqual(picks, ['2024-08-05, Etch, Wafer_02', '2024-08-05, Passivation, Wafer_01']);
    console.log(width, picks);
    if (process.argv[2])
      await page.screenshot({ path: join(process.argv[2], 'matrix-' + width + '.png') });
    await click('Etch, Wafer_02');
    await click('Passivation, Wafer_01');
  }
} finally {
  await browser?.close();
  await server.close();
}
