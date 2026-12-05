import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

const source = fs.readFileSync('frontend/js/common/page-navigation.js', 'utf8');
const base = 'http://localhost:8877/';
function page(file, opener = null) {
  const location = new URL(file, base);
  return {
    location: { href: location.href, pathname: location.pathname,
      replace(url) { this.href = url; this.replacements++; }, replacements: 0 },
    opener, closed: false, focusCount: 0, name: '',
    focus() { this.focusCount++; }
  };
}
function setup({ file = 'market-trends.html', opener = null, named = null } = {}) {
  const current = page(file, opener);
  const opens = [];
  const assignments = [];
  current.open = (...args) => { opens.push(args); return named; };
  current.location.assign = url => assignments.push(url);
  let handler;
  const document = { addEventListener: (type, fn) => { assert.equal(type, 'click'); handler = fn; } };
  vm.runInNewContext(source, { window: current, document, URL, Set });
  return {
    current, opens, assignments,
    click(overrides = {}) {
      const link = { href: base + 'project.html', target: 'rentpredict-prediction' };
      const event = { button: 0, defaultPrevented: false,
        target: { closest: () => link },
        preventDefault() { this.defaultPrevented = true; }, ...overrides };
      handler(event);
      event.link = link;
      return event;
    }
  };
}

// A directly opened (even unnamed) prediction parent must be reused without navigation.
for (const file of ['market-trends.html', 'rental-strategy.html']) {
  const original = page('project.html?source=original#result');
  original.formSentinel = { area: 25, rent: 20866 };
  const { opens, click } = setup({ file, opener: original });
  const event = click();
  assert.equal(event.defaultPrevented, false, 'native link activation must remain enabled');
  assert.equal(event.link.href, base + 'project.html?source=original#result');
  assert.equal(event.link.target, 'rentpredict-prediction');
  assert.equal(opens.length, 0);
  assert.equal(original.name, 'rentpredict-prediction');
  assert.equal(original.focusCount, 0, 'do not rely on advisory Window.focus()');
  assert.equal(original.location.replacements, 0);
  assert.equal(original.location.href, base + 'project.html?source=original#result');
  assert.deepEqual(original.formSentinel, { area: 25, rent: 20866 });
}

const original = page('project.html');
const market = page('market-trends.html', original);
const chained = setup({ file: 'rental-strategy.html', opener: market });
const chainedEvent = chained.click();
assert.equal(chainedEvent.link.href, base + 'project.html#rentpredict-return');
assert.equal(chainedEvent.defaultPrevented, false);
assert.equal(original.focusCount, 0);
assert.equal(market.focusCount, 0);
assert.equal(chained.opens.length, 0);

const existingNamed = page('project.html');
const existing = setup({ named: existingNamed });
const existingEvent = existing.click();
assert.equal(existingEvent.link.href, base + 'project.html#rentpredict-return');
assert.equal(existingEvent.defaultPrevented, false);
assert.equal(existing.opens.length, 1);
assert.equal(existingNamed.location.replacements, 0);
assert.equal(existingNamed.focusCount, 0);

// Repeated returns retain a non-empty fragment and never request a document reload.
existingNamed.location.href = existingEvent.link.href;
assert.equal(existing.click().link.href, existingEvent.link.href);

const blank = page('about:blank');
const fresh = setup({ named: blank });
const freshEvent = fresh.click();
assert.equal(fresh.opens.length, 1);
assert.equal(blank.location.replacements, 0);
assert.equal(freshEvent.link.href, base + 'project.html');
assert.equal(freshEvent.link.target, 'rentpredict-prediction');
assert.equal(freshEvent.defaultPrevented, false);

const blocked = setup();
const blockedEvent = blocked.click();
assert.deepEqual(blocked.assignments, []);
assert.equal(blockedEvent.link.target, '_self');
assert.equal(blockedEvent.defaultPrevented, false);

const modified = setup();
for (const key of ['ctrlKey', 'metaKey', 'shiftKey', 'altKey']) {
  assert.equal(modified.click({ [key]: true }).defaultPrevented, false);
}
assert.equal(modified.click({ button: 1 }).defaultPrevented, false);
assert.equal(modified.click({ target: { closest: () => null } }).defaultPrevented, false);
assert.equal(modified.opens.length, 0);

const closed = page('project.html');
closed.closed = true;
const closedFallback = setup({ opener: closed, named: page('about:blank') });
closedFallback.click();
assert.equal(closed.focusCount, 0);
assert.equal(closedFallback.opens.length, 1);

const crossOrigin = { closed: false, get location() { throw new Error('SecurityError'); } };
const safeFallback = setup({ opener: crossOrigin, named: page('about:blank') });
assert.doesNotThrow(() => safeFallback.click());
assert.equal(safeFallback.opens.length, 1);

const cycle = page('market-trends.html');
cycle.opener = cycle;
const cycleFallback = setup({ opener: cycle, named: page('about:blank') });
cycleFallback.click();
assert.equal(cycleFallback.opens.length, 1);

for (const [file, name] of Object.entries({
  'project.html': 'rentpredict-prediction',
  'market-trends.html': 'rentpredict-market',
  'rental-strategy.html': 'rentpredict-strategy'
})) {
  assert.equal(setup({ file }).current.name, name);
  const html = fs.readFileSync('frontend/' + file, 'utf8');
  assert.equal((html.match(/src="js\/common\/page-navigation\.js"/g) || []).length, 1);
}
console.log('Navigation passed: direct/chained opener, preserve input/result, named reuse, new/blocked tab, modifiers, closed/cross-origin/cyclic opener, all page identities.');
console.log('Native activation passed: default click not canceled; non-empty same-document hash; no Window.focus or forced location replacement.');
