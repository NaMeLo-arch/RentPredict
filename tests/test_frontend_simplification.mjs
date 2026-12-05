// Browser plugin absent: use the installed Edge/Playwright test workflow.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import http from 'node:http';
import { createRequire } from 'node:module';
const { chromium } = createRequire(import.meta.url)('playwright');
const root = path.resolve('frontend');
const fixture = JSON.parse(fs.readFileSync('tmp/v16_3_web_fixture.json', 'utf8'));
const errors = [];
const server = http.createServer((req, res) => {
  if (req.url === '/strategy/jobs') {
    req.resume();
    res.setHeader('Content-Type', 'application/json');
    res.end(JSON.stringify({ status: 'completed', cached: true, result: fixture }));
    return;
  }
  const file = path.resolve(root, '.' + decodeURIComponent(req.url.split('?')[0]));
  if (!file.startsWith(root + path.sep) || !fs.existsSync(file) || !fs.statSync(file).isFile()) {
    res.writeHead(404).end(); return;
  }
  const mime = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.css': 'text/css', '.json': 'application/json' };
  res.setHeader('Content-Type', mime[path.extname(file)] || 'application/octet-stream');
  let content = fs.readFileSync(file);
  if (req.url === '/project.html') content = content.toString().replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi, '');
  res.end(content);
});
await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
const base = `http://127.0.0.1:${server.address().port}`;
const evidence = fs.mkdtempSync(path.join(os.tmpdir(), 'rent-simplification-'));
let browser;
try {
  browser = await chromium.launch({ headless: true, executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe' });
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
  const page = await context.newPage();
  page.on('pageerror', error => errors.push(error.message));
  await page.route('**/*', route => route.request().url().startsWith(base) ? route.continue()
    : route.fulfill({ status: 200, contentType: 'text/css', body: '' }));
  await page.goto(base + '/project.html');
  await page.evaluate(() => {
    document.getElementById('welcome-overlay').hidden = true;
    // Map tiles/geocoding are outside this UI test; dialog behavior remains native.
    const layer = () => ({ addTo() { return this; }, bindPopup() { return this; }, on() {}, clearLayers() {} });
    window.L = {
      map: () => ({ setView() { return this; }, on() {}, invalidateSize() {}, getZoom() { return 8; }, removeLayer() {} }),
      layerGroup: layer, tileLayer: layer, geoJson: layer, circle: layer, circleMarker: layer, marker: layer, divIcon: () => ({})
    };
  });
  await page.route('**/data/TaiwanMap(District).json', route => route.fulfill({ json: { features: [] } }));
  await page.route('**/data/taiwan_rental_data.json', route => route.fulfill({ json: [] }));
  await page.addScriptTag({ path: path.join(root, 'js/common/storage.js') });
  await page.addScriptTag({ path: path.join(root, 'js/common/map-services.js') });
  for (const name of ['project', 'form-controller', 'prediction-ui', 'prediction-service', 'history', 'favorites', 'rent-distribution', 'map', 'overpass-service', 'lifeanalysis']) {
    await page.addScriptTag({ path: path.join(root, `js/prediction/${name}.js`) });
  }
  await page.addScriptTag({ path: path.join(root, 'js/common/ui-effects.js') });
  await page.addScriptTag({ path: path.join(root, 'js/common/tabs-controller.js') });
  await page.addScriptTag({ path: path.join(root, 'js/common/app-init.js') });
  await page.evaluate(async () => {
    await initCitySelectors(); initDynamicFeeInputs(); initFormReset(); initTernarySelectInteractions(); initInteractionBindings();
    initResultTabs(); initLifeAnalysisControl();
  });
  assert.equal(await page.locator('#月管理費').count(), 1);
  assert.equal(await page.locator('#月管理費').isDisabled(), true);
  await page.selectOption('#need_management', '1');
  await page.fill('#月管理費', '0');
  assert.equal(await page.locator('#月管理費').evaluate(el => el.checkValidity()), true);
  await page.selectOption('#gender_limit_cb', '1');
  await page.selectOption('#gender_limit', '限女');
  await page.selectOption('#citySelect', '臺北市');
  await page.selectOption('#districtSelect', { index: 1 });
  await page.fill('#所在樓層', '9');
  await page.fill('#建物樓高', '3');
  page.once('dialog', dialog => dialog.dismiss());
  await page.click('#resetFormBtn');
  assert.equal(await page.inputValue('#所在樓層'), '9');
  page.once('dialog', dialog => dialog.accept());
  await page.click('#resetFormBtn');
  assert.equal(await page.inputValue('#所在樓層'), '1');
  assert.equal(await page.locator('#所在樓層').evaluate(el => el.validity.valid), true);
  assert.equal(await page.inputValue('#need_management'), '');
  assert.equal(await page.locator('#月管理費').isDisabled(), true);
  assert.equal(await page.locator('#gender_limit').isDisabled(), true);
  assert.equal(await page.locator('#districtSelect').isDisabled(), true);
  await page.evaluate(() => syncInputsToForm({ city: '臺北市', district: '臺北市中正區', need_management_value: '1',
    gender_limit_value: '1', mgmt_fee: 0, gender_limit_detailed: '限男' }));
  assert.equal(await page.inputValue('#月管理費'), '0');
  assert.equal(await page.inputValue('#gender_limit'), '限男');
  await page.locator('#need_management').focus();
  await page.keyboard.press('ArrowDown');
  assert.equal(await page.locator('#need_management').evaluate(el => el === document.activeElement), true);
  await page.locator('#addressInput').click();
  await page.locator('#need_management').hover();
  assert.equal(await page.locator('#need_management').getAttribute('size'), '3');
  await page.locator('#刊登者類型').hover();
  await page.waitForFunction(() => document.getElementById('need_management').size === 1);
  assert.equal(await page.locator('#need_management').getAttribute('size'), '1');

  for (const [trigger, dialog, close] of [
    ['historyBtn', 'sidebar', 'closeHistoryBtn'], ['favoriteBtn', 'sidebar', 'closeFavoritesBtn'],
    ['openMapBtn', 'mapModal', 'closeMapBtn'], ['rent-distributeBtn', 'distributeModal', 'closeDistributeBtn']
  ]) {
    await page.click('#' + trigger);
    assert.equal(await page.locator('#' + dialog).evaluate(el => el.matches(':modal')), true);
    assert.equal(await page.locator('#' + dialog).evaluate(el => el.scrollWidth <= el.clientWidth), true);
    for (let i = 0; i < 6; i++) {
      await page.keyboard.press('Tab');
      assert.equal(await page.evaluate(id => document.activeElement === document.body
        || document.getElementById(id).contains(document.activeElement), dialog), true);
    }
    const scroll = await page.evaluate(() => scrollY);
    await page.mouse.move(12, 400);
    await page.mouse.wheel(0, 500);
    await page.waitForTimeout(100);
    assert.equal(await page.evaluate(() => scrollY), scroll);
    await page.screenshot({ path: path.join(evidence, dialog + '-' + trigger + '.png') });
    await page.keyboard.press('Escape');
    assert.equal(await page.locator('#' + dialog).evaluate(el => el.open), false);
    assert.equal(await page.locator('#' + trigger).evaluate(el => el === document.activeElement), true);
    await page.click('#' + trigger);
    await page.click('#' + close);
    assert.equal(await page.locator('#' + dialog).evaluate(el => el.open), false);
    await page.click('#' + trigger);
    await page.mouse.click(12, 400);
    assert.equal(await page.locator('#' + dialog).evaluate(el => el.open), false);
  }

  await page.click('#life-tab-button');
  await page.fill('#coordinateDisplay', '25.03752, 121.5644');
  await page.evaluate(() => {
    window.lifeQueryCalls = 0;
    window.requestOverpassData = (query, { signal, onStage }) => {
      window.lifeQueryCalls++;
      onStage('fallback');
      return new Promise((resolve, reject) => {
        window.finishLifeQuery = resolve;
        window.failLifeQuery = reject;
        signal.addEventListener('abort', () => reject(signal.reason), { once: true });
      });
    };
  });
  await page.click('#lifeanalysis-btn');
  assert.equal(await page.locator('#lifeanalysis-btn').isDisabled(), true);
  assert.equal(await page.locator('#life-query-progress').evaluate(el => el.value), 40);
  assert.equal(await page.locator('#mini-map').isVisible(), false);
  assert.match(await page.locator('#life-query-status').innerText(), /備援/);
  await page.evaluate(() => { void fetchLifeCircleData(25.03752, 121.5644); });
  assert.equal(await page.evaluate(() => window.lifeQueryCalls), 1);
  await page.screenshot({ path: path.join(evidence, 'life-progress.png') });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.locator('#life-map-panel').scrollIntoViewIfNeeded();
  assert.equal(await page.locator('#life-map-panel').evaluate(el => el.getBoundingClientRect().right <= innerWidth), true);
  await page.screenshot({ path: path.join(evidence, 'life-progress-mobile.png') });
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.evaluate(() => window.finishLifeQuery({ elements: [
    { lat: 25.0375, lon: 121.5644, tags: { highway: 'bus_stop' } },
    { center: { lat: 25.0375, lon: 121.5644 }, tags: { shop: 'supermarket' } },
    { lat: 25.0375, lon: 121.5644, tags: { amenity: 'restaurant' } },
    { lat: 25.0375, lon: 121.5644, tags: { amenity: 'cafe' } },
    { lat: 25.0375, lon: 121.5644, tags: { amenity: 'clinic' } },
    { lat: 25.0375, lon: 121.5644, tags: { amenity: 'atm' } },
    { lat: 25.0375, lon: 121.5644, tags: { leisure: 'park' } }, { lat: 25.0375, lon: 121.5644 }
  ] }));
  await page.waitForFunction(() => document.getElementById('life-map-panel').dataset.state === 'ready');
  assert.equal(await page.locator('#life-query-progress').evaluate(el => el.value), 100);
  assert.equal(await page.locator('#life-map-loading').isVisible(), false);
  assert.equal(await page.locator('#mini-map').isVisible(), true);
  assert.deepEqual(await page.locator('#life-badges b').allTextContents(), ['1', '1', '1', '1', '1', '1', '1']);
  await page.click('#lifeanalysis-btn');
  assert.equal(await page.evaluate(() => window.lifeQueryCalls), 1);
  await page.fill('#coordinateDisplay', '24.8, 121');
  await page.click('#lifeanalysis-btn');
  await page.evaluate(() => window.failLifeQuery(new Error('test outage')));
  await page.waitForFunction(() => document.getElementById('life-map-panel').dataset.state === 'error');
  assert.equal(await page.locator('#lifeanalysis-btn').isDisabled(), false);
  assert.equal(await page.locator('#life-query-progress').isVisible(), false);
  assert.match(await page.locator('#lifeanalysis-btn').innerText(), /重試/);
  assert.deepEqual(await page.locator('#life-badges b').allTextContents(), Array(7).fill('--'));
  await page.fill('#coordinateDisplay', '25.03752, 121.5644');
  await page.click('#lifeanalysis-btn');
  assert.equal(await page.evaluate(() => window.lifeQueryCalls), 2);
  assert.deepEqual(await page.locator('#life-badges b').allTextContents(), Array(7).fill('1'));
  // A superseded query must not overwrite a newer location or clear its loading state.
  await page.fill('#coordinateDisplay', '24.8, 121');
  await page.click('#lifeanalysis-btn');
  await page.fill('#coordinateDisplay', '24.9, 121');
  await page.evaluate(() => { void fetchLifeCircleData(24.9, 121); });
  assert.equal(await page.locator('#lifeanalysis-btn').isDisabled(), true);
  await page.evaluate(() => window.finishLifeQuery({ elements: [] }));
  await page.waitForFunction(() => document.getElementById('life-map-panel').dataset.state === 'ready');
  assert.deepEqual(await page.locator('#life-badges b').allTextContents(), Array(7).fill('0'));

  await page.goto(base + '/market-trends.html');
  await page.waitForFunction(() => window.currentTrendResult?.forecast?.length > 0);
  await page.waitForFunction(() => document.getElementById('trend-chart').revealAnimation?.playState === 'finished');
  await page.click('#trend-play');
  await page.waitForFunction(() => document.getElementById('trend-month-value').textContent.includes('模擬'));
  await page.click('#trend-play');
  await page.locator('#trend-month').focus();
  await page.keyboard.press('ArrowRight');
  assert.equal(await page.locator('#trend-chart rect').evaluateAll(nodes => nodes.every(node => !node.getAttribute('width')?.includes('NaN'))), true);
  await page.selectOption('#city-select', '11');
  await page.waitForFunction(() => window.currentTrendResult?.region?.code === 11);
  await page.waitForFunction(() => document.getElementById('trend-chart').revealAnimation?.playState === 'finished');
  await page.screenshot({ path: path.join(evidence, 'market.png'), fullPage: true });

  await page.evaluate(base => localStorage.setItem('rentPredict:lastStrategyRequest:v2', JSON.stringify({
    schema_version: 'rent-predict-strategy-request-2.0', strategy_api_url: base + '/strategy/simulate',
    request: { city_code: 17, lower_rent_2023: 14586, point_rent_2023: 19641, upper_rent_2023: 27974,
      coverage: .9, model_version: 'Model paper final v3' }
  })), base);
  await page.goto(base + '/rental-strategy.html');
  await page.locator('#strategy-results').waitFor({ state: 'visible' });
  await page.locator('#revenue-chart').scrollIntoViewIfNeeded();
  await page.waitForFunction(() => document.getElementById('revenue-chart').revealAnimation?.playState === 'finished');
  assert.equal(await page.locator('#revenue-chart clipPath rect').evaluate(el => getComputedStyle(el).transform), 'none');
  await page.setViewportSize({ width: 1100, height: 900 });
  await page.waitForTimeout(180);
  assert.equal(await page.locator('#revenue-chart clipPath rect').evaluate(el => getComputedStyle(el).transform), 'none');
  await page.screenshot({ path: path.join(evidence, 'strategy.png'), fullPage: true });
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.reload();
  await page.locator('#strategy-results').waitFor({ state: 'visible' });
  assert.equal(await page.locator('#revenue-chart').evaluate(el => el.revealAnimation === undefined), true);
  assert.equal(await page.locator('#revenue-chart clipPath rect').evaluate(el => getComputedStyle(el).transform), 'none');
  assert.deepEqual(errors, []);
  console.log('PASS: reset/cancel/defaults, zero fee, immediate favorite restore, keyboard select, four native dialogs, life progress/failure/retry/cache/cancellation/mobile, trend playback, WAAPI completion/cancellation/resize, reduced motion.');
  console.log('Evidence:', evidence);
} finally {
  await browser?.close();
  await new Promise(resolve => server.close(resolve));
}
