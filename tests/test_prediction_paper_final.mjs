import assert from "node:assert/strict";
import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import { createRequire } from "node:module";
const require = createRequire(import.meta.url);
const { chromium } = require("playwright");
const root = path.resolve("frontend");
const html = fs.readFileSync(path.join(root, "project.html"), "utf8")
  .replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi, "");
const strategyHtml = fs.readFileSync(path.join(root, "rental-strategy.html"), "utf8")
  .replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi, "");
const server = http.createServer((req, res) => {
  if (req.url === "/" || req.url === "/strategy-test") {
    res.setHeader("Content-Type", "text/html; charset=utf-8");
    res.end(req.url === "/" ? html : strategyHtml);
    return;
  }
  const file = path.resolve(root, "." + decodeURIComponent(req.url.split("?")[0]));
  if (!file.startsWith(root + path.sep) || !fs.existsSync(file) || !fs.statSync(file).isFile()) {
    res.writeHead(404).end(); return;
  }
  if (file.endsWith(".css")) res.setHeader("Content-Type", "text/css");
  res.end(fs.readFileSync(file));
});
await new Promise(resolve => server.listen(0, "127.0.0.1", resolve));
let browser;
try {
  browser = await chromium.launch({
    headless: true,
    executablePath: process.env.TEST_CHROME_PATH || "C:/Program Files/Google/Chrome/Application/chrome.exe",
  });
  const context = await browser.newContext({ reducedMotion: "reduce" });
  const page = await context.newPage();
  await page.route("**/*", route => route.request().url().startsWith("http://127.0.0.1:")
    ? route.continue() : route.abort());
  await page.goto(`http://127.0.0.1:${server.address().port}/`);
  for (const file of ["project.js", "prediction-ui.js", "form-controller.js", "prediction-service.js", "favorites.js"]) {
    await page.addScriptTag({ path: path.join(root, "js/prediction", file) });
  }
  await page.evaluate(() => {
    window.updateLocation = async () => { document.getElementById("location").textContent = "測試物件"; };
    window.updateHeartStatus = () => {};
    window.setHouseImage = () => {};
    window.closeSidebar = () => {};
    window.readLocalList = key => JSON.parse(localStorage.getItem(key) || "[]");
    window.writeLocalList = (key, data) => { localStorage.setItem(key, JSON.stringify(data)); return true; };
    window.parseCoordinateInput = () => ({ lat: 25.03, lng: 121.52 });
    window.alert = message => { throw new Error(message); };
    document.getElementById("citySelect").add(new Option("臺北市", "臺北市", true, true));
    const district = document.getElementById("districtSelect");
    district.add(new Option("中正區", "臺北市中正區", true, true));
    district.disabled = false;
    document.getElementById("coordinateDisplay").value = "25.03,121.52";
    document.getElementById("坪數").value = "15";
    document.getElementById("所在樓層").value = "2";
    document.getElementById("建物樓高").value = "5";
    initDynamicFeeInputs();
  });
  const base = {
    status: "success", model_version: "Model paper final v3", data_version: "Data paper final v1",
    schema_version: 3, quantile_crossing_policy: "raw_quantile_endpoints", cpi_factor: 1.1,
    point_pred_raw: 10000, point_pred_2026: 11000,
    interval_lower_raw: 8000, interval_upper_raw: 12000,
    interval_lower_2026: 8800, interval_upper_2026: 13200,
    interval_width_raw: 4000, interval_width_2026: 4400,
    coverage_level: 0.9, interval_is_empty: false, strategy_compatible: true,
  };
  let response = base;
  let payload;
  await page.route("**/predict", async route => {
    payload = route.request().postDataJSON();
    await route.fulfill({ contentType: "application/json", body: JSON.stringify(response) });
  });
  const predict = () => page.evaluate(() => predictRent());

  await predict();
  assert.equal(payload["需要管理費？"], null);
  assert.equal(payload["月管理費"], null);
  assert.equal(payload["有性別限制？"], null);
  assert.equal(payload["性別限制"], null);
  assert.equal(payload["需要停車費？"], null);
  assert.equal(payload.coverage, 0.9);
  assert.match(await page.locator("#price-interval").innerText(), /90%/);
  assert.equal(await page.locator("#strategy-demo-link").getAttribute("aria-disabled"), "false");

  await page.evaluate(() => {
    for (const id of ["need_management", "gender_limit_cb", "need_parking"]) {
      const select = document.getElementById(id);
      select.value = "0"; select.dispatchEvent(new Event("change"));
    }
  });
  await predict();
  assert.equal(payload["需要管理費？"], 0);
  assert.equal(payload["月管理費"], 0);
  assert.equal(payload["有性別限制？"], 0);
  assert.equal(payload["性別限制"], "不限");
  assert.equal(payload["需要停車費？"], 0);

  await page.evaluate(() => {
    for (const id of ["need_management", "gender_limit_cb", "need_parking"]) {
      const select = document.getElementById(id);
      select.value = "1"; select.dispatchEvent(new Event("change"));
    }
    document.getElementById("月管理費").value = "1500";
    document.getElementById("gender_limit").value = "限女";
  });
  await predict();
  assert.equal(payload["需要管理費？"], 1);
  assert.equal(payload["月管理費"], 1500);
  assert.equal(payload["有性別限制？"], 1);
  assert.equal(payload["性別限制"], "限女");
  const stored = await page.evaluate(() => JSON.parse(localStorage.getItem("rentPredict:lastStrategyRequest:v2")));
  assert.equal(stored.request.model_version, base.model_version);
  assert.equal(stored.request.coverage, 0.9);
  assert.equal(stored.schema_version, "rent-predict-strategy-request-2.0");
  assert.equal(stored.request.property_type, payload["物件類型"]);
  assert.equal(stored.request.run_mode, "web");

  response = { ...base, interval_is_empty: true, interval_width_raw: 0, interval_width_2026: 0,
    interval_lower_raw: 10000, interval_upper_raw: 10000,
    interval_lower_2026: 11000, interval_upper_2026: 11000, strategy_compatible: false };
  await predict();
  assert.match(await page.locator("#price-interval").innerText(), /本次預測區間為空/);
  assert.equal(await page.locator("#strategy-demo-link").getAttribute("href"), null);
  assert.equal(await page.evaluate(() => localStorage.getItem("rentPredict:lastStrategyRequest:v2")), null);
  await page.evaluate(() => saveToFavorite("測試物件", "11000"));
  const favorite = await page.evaluate(() => JSON.parse(localStorage.getItem("addressFavorites"))[0]);
  assert.equal(favorite.intervalIsEmpty, true);
  await page.evaluate(() => { clearPredictionIntervals(); displayFavorites(); });
  await page.locator("#favoritesList .fav-card").first().dispatchEvent("click");
  assert.match(await page.locator("#price-interval").innerText(), /本次預測區間為空/);

  response = { ...base, interval_lower_raw: -200, interval_lower_2026: -220,
    interval_width_raw: 12200, interval_width_2026: 13420, strategy_compatible: false };
  await predict();
  assert.match(await page.locator("#price-interval").innerText(), /本次區間包含負值/);
  assert.match(await page.locator("#price-interval").innerText(), /-220/);
  assert.equal(await page.locator("#strategy-demo-link").getAttribute("aria-disabled"), "true");

  // A valid nonempty interval need not contain the point prediction.
  response = { ...base, point_pred_raw: 15000, point_pred_2026: 16500 };
  await predict();
  assert.equal(await page.locator("#strategy-demo-link").getAttribute("aria-disabled"), "true");
  assert.equal(await page.evaluate(() => localStorage.getItem("rentPredict:lastStrategyRequest:v2")), null);

  const validation = await page.evaluate(base => {
    const rejected = data => { try { validatePredictionResponse(data); return false; } catch { return true; } };
    return {
      oldVersion: rejected({ ...base, model_version: "Model final", data_version: "Data final" }),
      missingVersion: rejected({ ...base, model_version: undefined }),
      missingState: rejected({ ...base, interval_is_empty: undefined }),
      nullRent: rejected({ ...base, point_pred_raw: null }),
      wrongCoverage: rejected({ ...base, coverage_level: 0.95 }),
    };
  }, base);
  assert.ok(Object.values(validation).every(Boolean));

  const strategyPage = await page.context().newPage();
  await strategyPage.route("**/*", route => route.request().url().startsWith("http://127.0.0.1:")
    ? route.continue() : route.abort());
  await strategyPage.route("**/strategy/jobs", route => route.fulfill({
    contentType: "application/json", body: JSON.stringify({ status: "unavailable", message: "測試不執行模型" }),
  }));
  await strategyPage.goto(`http://127.0.0.1:${server.address().port}/strategy-test`);
  await strategyPage.addScriptTag({ path: path.join(root, "js/common/visual-utils.js") });
  await strategyPage.addScriptTag({ path: path.join(root, "js/rental-strategy/rental-strategy.js") });
  const strategyValidation = await strategyPage.evaluate(stored => {
    const key = "rentPredict:lastStrategyRequest:v2";
    localStorage.setItem(key, JSON.stringify({ ...stored, request: { ...stored.request, model_version: "Model final" } }));
    const rejectedOld = readSavedStrategyRequest() === null;
    localStorage.setItem(key, JSON.stringify(stored));
    return { rejectedOld, acceptsNew: readSavedStrategyRequest() !== null };
  }, stored);
  assert.ok(strategyValidation.rejectedOld && strategyValidation.acceptsNew);
  await strategyPage.evaluate(() => initializeStrategyPage());
  await page.evaluate(() => clearSavedStrategyRequest("測試清除舊物件"));
  await strategyPage.waitForFunction(() => savedStrategyRequest === null);
  assert.match(await strategyPage.locator("#strategy-state-title").innerText(), /尚未有可模擬的物件/);
  console.log("PASS: three-state payloads, new version checks, coverage, empty/negative intervals, favorites and strategy eligibility.");
} finally {
  await browser?.close();
  await new Promise(resolve => server.close(resolve));
}

