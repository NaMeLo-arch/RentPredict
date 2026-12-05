import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

const source = fs.readFileSync('frontend/js/common/map-services.js', 'utf8');
function services(protocol = 'http:') {
  let now = 10000;
  const calls = [];
  const notices = [];
  const context = vm.createContext({
    window: {}, location: { protocol }, URLSearchParams, AbortSignal,
    Date: { now: () => now },
    setTimeout: (resolve, delay) => { now += delay; resolve(); },
    document: {
      createElement: () => ({ setAttribute() {} }),
      querySelector: () => ({ after: notice => notices.push(notice) })
    },
    L: { layerGroup: () => 'empty', tileLayer: (url, options) => ({ url, options }) },
    fetch: async (url, options) => {
      calls.push({ url, options, at: now });
      return { ok: true, json: async () => ({ address: { state: '臺北市', suburb: '信義區' } }) };
    }
  });
  vm.runInContext(source, context);
  return { api: context.window.RentMaps, calls, notices, context };
}

const { api, calls, context } = services();
const layer = api.baseLayer();
assert.equal(layer.url, 'https://tile.openstreetmap.org/{z}/{x}/{y}.png');
assert.equal(layer.options.referrerPolicy, 'strict-origin-when-cross-origin');
assert.match(layer.options.attribution, /openstreetmap.org\/copyright/);
const one = api.geocode('reverse', { lat: 25, lon: 121, zoom: '18' });
const duplicate = api.geocode('reverse', { lat: 25, lon: 121, zoom: '18' });
assert.equal(one, duplicate);
await Promise.all([one, api.geocode('search', { q: '臺北市', countrycodes: 'tw', limit: '1' })]);
assert.equal(calls.length, 2);
assert.ok(calls[1].at - calls[0].at >= 1000);
assert.equal(new URL(calls[1].url).searchParams.get('addressdetails'), '1');
assert.equal(new URL(calls[1].url).searchParams.get('accept-language'), 'zh-TW');
context.fetch = async () => ({ ok: false, status: 429 });
await assert.rejects(api.geocode('search', { q: 'error' }), /HTTP 429/);
context.fetch = async () => ({ ok: true, json: async () => [] });
await api.geocode('search', { q: 'error' }); // Failed responses must not stay cached.
context.fetch = async () => ({ ok: true, json: async () => ({ error: 'No address' }) });
await assert.rejects(api.geocode('reverse', { lat: 0, lon: 0 }), /No address/);

const file = services('file:');
assert.equal(file.api.baseLayer(), 'empty');
assert.match(file.notices[0].textContent, /Open with Live Server/);
await assert.rejects(file.api.geocode('reverse', {}), /Live Server/);
assert.equal(file.calls.length, 0);

// Exercise actual administrative matching against the project's city dataset.
const cities = { value: '', appendChild() {}, querySelectorAll: () => [] };
const districts = { value: '', appendChild() {}, set innerHTML(value) { this.value = ''; } };
const forms = vm.createContext({ window: {}, document: {
  getElementById: id => id === 'citySelect' ? cities : districts,
  createElement: () => ({})
} });
vm.runInContext(fs.readFileSync('frontend/js/prediction/form-controller.js', 'utf8'), forms);
forms.window.syncDropdownsByAddress({ state: '臺北市', suburb: '信義區' });
forms.applyCityData(JSON.parse(fs.readFileSync('frontend/data/city.json', 'utf8')));
assert.equal(cities.value, '臺北市');
assert.equal(districts.value, '臺北市信義區');
for (const [address, city, district] of [
  [{ county: '新竹縣', city: '竹北市', suburb: '某里' }, '新竹縣', '新竹縣竹北市'],
  [{ county: '新竹市', suburb: '東區' }, '新竹市', '新竹市東區'],
  [{ city: '台北市', borough: '萬華區' }, '臺北市', '臺北市万華區'],
  [{ state: '嘉義縣', town: '民雄鄉' }, '嘉義縣', '嘉義縣民雄鄉'],
  [{ city: '新北市', city_district: '板橋區' }, '新北市', '新北市板橋區']
]) {
  forms.window.syncDropdownsByAddress(address);
  assert.equal(cities.value, city);
  assert.equal(districts.value, district);
}
forms.window.syncDropdownsByNames('', '');
assert.equal(cities.value, '新北市');
assert.equal(districts.value, '新北市板橋區');
forms.window.syncDropdownsByAddress({ city: '臺北市' });
assert.equal(cities.value, '臺北市');
assert.equal(districts.value, '');
forms.window.syncDropdownsByAddress({ state: '未知城市', suburb: '中正區' });
assert.equal(cities.value, '臺北市');
assert.equal(districts.value, '');
forms.window.RentMaps = { isFile: true };
await forms.initCitySelectors();
assert.equal(cities.disabled, true);
assert.equal(districts.disabled, true);
console.log('PASS: OSM settings, file guard, geocoding cache/rate/errors, and administrative matching.');
