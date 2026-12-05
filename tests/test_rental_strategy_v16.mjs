// Browser plugin not available. Use installed Playwright and Edge for local UI QA.
// Run test_hazard_v16_integration.py first to generate real-core quick/web responses.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import http from 'node:http';
import { createRequire } from 'node:module';
const { chromium } = createRequire(import.meta.url)('playwright');
const root = path.resolve('frontend');
const fixtures = {
  quick: JSON.parse(fs.readFileSync('tmp/v16_3_live_fixture.json', 'utf8')),
  web: JSON.parse(fs.readFileSync('tmp/v16_3_web_fixture.json', 'utf8'))
};
const mime = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.css': 'text/css', '.png': 'image/png' };
let mode, jobResult, diagnostic = false, responseVariant = 'current';
const server = http.createServer(async (req, res) => {
  const url = new URL(req.url, 'http://127.0.0.1');
  if (url.pathname.startsWith('/strategy/jobs')) {
    res.setHeader('Content-Type', 'application/json');
    if (req.method === 'POST') {
      let body = '';
      for await (const chunk of req) body += chunk;
      mode = JSON.parse(body).run_mode;
      jobResult = structuredClone(fixtures[mode]);
      if (responseVariant === 'legacy') jobResult.model.parameter_version = 'v16-confirmed-relist-within-property-elasticity';
      if (responseVariant === 'missing-median') delete jobResult.preferred_plateau_candidate.median_vacancy_days;
      if (diagnostic) jobResult.recommendation = { ...jobResult.recommendation,
        p: null, asking_rent_display: null, is_formal: false, status: 'initial_input_outside_support', reason: '測試診斷：輸入超出支持範圍。' };
      res.writeHead(202).end(JSON.stringify({ status: 'queued', status_url: '/strategy/jobs/ui-check' }));
    } else res.end(JSON.stringify({ status: 'completed', cached: false, result: jobResult }));
    return;
  }
  const file = path.resolve(root, '.' + decodeURIComponent(url.pathname));
  if (!file.startsWith(root + path.sep) || !fs.existsSync(file) || !fs.statSync(file).isFile()) {
    res.writeHead(404).end(); return;
  }
  res.setHeader('Content-Type', mime[path.extname(file)] || 'application/octet-stream');
  res.end(fs.readFileSync(file));
});
await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
const base = `http://127.0.0.1:${server.address().port}`;
const evidence = fs.mkdtempSync(path.join(os.tmpdir(), 'rent-v163-qa-'));
let browser;
try {
  browser = await chromium.launch({ headless: true,
    executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe' });
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 }, reducedMotion: 'reduce' });
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  page.on('console', message => { if (message.type() === 'error') errors.push(message.text()); });
  // Keep QA offline; external font stylesheets use the page's system-font fallback.
  await page.route('**/*', route => route.request().url().startsWith(base) ? route.continue()
    : route.fulfill({ status: 200, contentType: 'text/css', body: '' }));
  const record = { schema_version: 'rent-predict-strategy-request-2.0', strategy_api_url: base + '/strategy/simulate',
    request: { property_id: 'ui-check', city_code: 17, city_name: '臺北市', property_type: '獨立套房',
      point_rent_2023: 19641, lower_rent_2023: 14586, upper_rent_2023: 27974,
      coverage: 0.9, model_version: 'Model paper final v3', display_scale_factor: 20633 / 19641 } };
  await page.addInitScript(record => localStorage.setItem('rentPredict:lastStrategyRequest:v2', JSON.stringify(record)), record);
  await page.goto(base + '/rental-strategy.html');
  await page.locator('#strategy-results').waitFor({ state: 'visible' });
  assert.match(await page.title(), /出租策略/);
  assert.equal(mode, 'web');
  assert.equal(await page.locator('#successful-rental-days').count(), 0);
  assert.doesNotMatch(await page.locator('body').innerText(), /120天|120日|V15|平臺最低|原始高精度/);
  assert.equal(await page.locator('path.strategy-revenue-line').count(), 1);
  assert.equal(await page.locator('path.strategy-confirmed-line').count(), 1);
  assert.equal(await page.locator('path.strategy-vacancy-line').count(), 1);
  assert.match(await page.locator('#vacancy-chart').textContent(), /中位數/);
  assert.equal(await page.locator('#vacancy-days').textContent(), `${Math.round(fixtures.web.preferred_plateau_candidate.median_vacancy_days)} 天`);
  assert.equal(await page.locator('#explorer-vacancy').textContent(), `${Math.round(fixtures.web.preferred_plateau_candidate.median_vacancy_days)} 天`);
  assert.doesNotMatch(await page.locator('body').textContent(), /預期空屋天數|平均空屋日數|Q1–Q3/);
  const before = await page.locator('#strategy-multiplier-value').innerText();
  await page.locator('#strategy-multiplier').focus();
  await page.keyboard.press('ArrowRight');
  assert.notEqual(await page.locator('#strategy-multiplier-value').innerText(), before);
  const selectedVacancy = await page.evaluate(() => {
    const index = Number(document.getElementById('strategy-multiplier').value);
    const row = [...activeCase.policy_curve].sort((a, b) => a.p - b.p)[index];
    return Math.round(row.median_vacancy_days);
  });
  assert.equal(await page.locator('#explorer-vacancy').textContent(), `${selectedVacancy} 天`);
  await page.locator('#strategy-explorer-reset').click();
  assert.equal(await page.locator('#strategy-multiplier-value').innerText(), before);
  await page.locator('.strategy-metric-details > summary').click();
  await page.screenshot({ path: path.join(evidence, 'desktop.png'), fullPage: true });
  await page.locator('#simulation-mode-select').selectOption('quick');
  await page.waitForFunction(() => {
    const note = document.getElementById('simulation-mode-note').textContent;
    return note.includes('150 次') && note.includes('本次結果');
  });
  assert.equal(mode, 'quick');
  diagnostic = true;
  await page.locator('#run-simulation-button').click();
  await page.waitForFunction(() => document.getElementById('asking-rent-label').textContent === '未提供正式建議');
  assert.equal(await page.locator('#recommended-rent').innerText(), '—');
  assert.match(await page.locator('#recommendation-reason').innerText(), /超出支持/);
  await page.screenshot({ path: path.join(evidence, 'diagnostic.png'), fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
  await page.screenshot({ path: path.join(evidence, 'mobile.png'), fullPage: true });
  responseVariant = 'legacy';
  await page.locator('#run-simulation-button').click();
  await page.waitForFunction(() => document.getElementById('strategy-state').classList.contains('error'));
  assert.match(await page.locator('#strategy-state-message').textContent(), /最終版/);
  assert.equal(await page.locator('#strategy-results').isVisible(), false);
  responseVariant = 'missing-median';
  await page.locator('#run-simulation-button').click();
  await page.waitForFunction(() => document.getElementById('strategy-state-message').textContent.includes('無效數值'));
  await page.evaluate(() => {
    const old = JSON.parse(localStorage.getItem('rentPredict:lastStrategyRequest:v2'));
    localStorage.setItem('rentPredict:lastStrategyRequest:v1', JSON.stringify(old));
    localStorage.removeItem('rentPredict:lastStrategyRequest:v2');
    initializeStrategyPage();
  });
  assert.match(await page.locator('#strategy-state-title').innerText(), /尚未有可模擬/);
  assert.deepEqual(errors, []);
  console.log('PASS: final-model median cards/chart/slider, legacy/missing-median rejection, Edge desktop/mobile, jobs/modes/diagnostics, no console/page errors.');
  console.log('Screenshots:', evidence);
} finally {
  await browser?.close();
  await new Promise(resolve => server.close(resolve));
}
