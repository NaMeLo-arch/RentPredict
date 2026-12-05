import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

const calls = [];
const responses = [];
const context = vm.createContext({
  window: {}, console: { warn() {} },
  fetch: async (url, options) => {
    calls.push({ url, options });
    options.signal?.throwIfAborted();
    const result = responses.shift();
    if (result instanceof Error) throw result;
    return result;
  }
});
vm.runInContext(fs.readFileSync('frontend/js/prediction/overpass-service.js', 'utf8'), context);
const request = context.window.requestOverpassData;
const ok = data => ({ ok: true, json: async () => data });
responses.push({ ok: false, status: 503 }, ok({ elements: [] }));
const stages = [];
await request('test', { onStage: stage => stages.push(stage) });
assert.deepEqual(stages, ['request', 'fallback', 'received']);
assert.match(calls[0].url, /overpass.private.coffee/);
assert.match(calls[1].url, /overpass-api.de/);
responses.push(ok({ elements: [] }));
await request('another');
assert.match(calls[2].url, /overpass-api.de/);
assert.ok(calls.every(({ options }) => options.signal === undefined));

responses.push(ok({ elements: [], remark: 'runtime error: Query timed out' }), ok({ unexpected: [] }));
await assert.rejects(request('partial'), /不完整/);
responses.push(new DOMException('timeout', 'TimeoutError'), ok({ elements: [] }));
await request('timeout');
const providedController = new AbortController();
responses.push(ok({ elements: [] }));
await request('provided signal', { signal: providedController.signal });
assert.equal(calls.at(-1).options.signal, providedController.signal);
const before = calls.length;
const controller = new AbortController();
controller.abort();
await assert.rejects(request('cancelled', { signal: controller.signal }), { name: 'AbortError' });
assert.equal(calls.length, before);

context.fetch = async (url, { signal }) => new Promise((resolve, reject) => {
  calls.push({ url });
  signal.addEventListener('abort', () => reject(signal.reason), { once: true });
});
const activeController = new AbortController();
const active = request('cancel active', { signal: activeController.signal });
activeController.abort();
await assert.rejects(active, { name: 'AbortError' });
assert.equal(calls.length, before + 1); // Cancellation must not trigger another endpoint.
console.log('PASS: no automatic timeout, caller cancellation, network-error fallback, preferred endpoint, and partial-data rejection.');
