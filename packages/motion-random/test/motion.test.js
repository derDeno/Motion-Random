import assert from 'node:assert/strict';
import { createHmac } from 'node:crypto';
import { test } from 'node:test';
import { captureBrowserMotion, encodeMotion, generateMotionBoundToken, generateToken } from '../index.js';

const sample = { acceleration: [1.25, 0, 9.75], rotationRate: null };
const expected = '2s-PVhf-lE4kUuLXQOsFd1dPoy9PkpcCEpDv92Vd8OU';

test('matches the prototype HMAC vector and omits timestamps and negative zero', () => {
  const payload = encodeMotion([sample]);
  assert.equal(createHmac('sha256', Buffer.alloc(32, 0x42)).update(payload).digest('base64url'), expected);
  assert.deepEqual(encodeMotion([{ ...sample, acceleration: [1.25, -0, 9.75], tMs: 99 }]), payload);

  const withRotation = encodeMotion([sample, { rotationRate: [0.5, -12, 42] }]);
  assert.deepEqual(withRotation.slice(0, payload.length), payload);
  assert.equal(withRotation[payload.length], 2);
  assert.equal(new DataView(withRotation.buffer).getFloat64(payload.length + 25), 0.5);
});

test('rejects empty or incomplete samples', async () => {
  for (const samples of [[], [{}], [null], [{ rotationRate: [NaN, 0, 0] }], [{ acceleration: new Array(3) }]]) {
    assert.throws(() => encodeMotion(samples), TypeError);
  }
  await assert.rejects(generateMotionBoundToken([]), TypeError);
});

test('generates fresh 32-byte tokens in Node.js', async () => {
  const values = [generateToken(), generateToken(), await generateMotionBoundToken([sample]), await generateMotionBoundToken([sample])];
  for (const value of values) {
    assert.match(value, /^[A-Za-z0-9_-]{43}$/);
    assert.equal(Buffer.from(value, 'base64url').length, 32);
  }
  assert.equal(new Set(values).size, values.length);
});

function browser(t, requestPermission = async () => 'granted') {
  const window = new EventTarget();
  const document = Object.assign(new EventTarget(), { hidden: false });
  let activeListeners = 0;
  const add = window.addEventListener.bind(window);
  const remove = window.removeEventListener.bind(window);
  const registered = new Set();

  window.addEventListener = (name, listener) => {
    if (name === 'devicemotion' && !registered.has(listener)) {
      registered.add(listener);
      activeListeners++;
    }
    add(name, listener);
  };
  window.removeEventListener = (name, listener) => {
    if (name === 'devicemotion' && registered.delete(listener)) activeListeners--;
    remove(name, listener);
  };

  const globals = { window, document, isSecureContext: true, DeviceMotionEvent: class { static requestPermission = requestPermission; } };
  for (const [key, value] of Object.entries(globals)) {
    const original = Object.getOwnPropertyDescriptor(globalThis, key);
    Object.defineProperty(globalThis, key, { value, configurable: true });
    t.after(() => original ? Object.defineProperty(globalThis, key, original) : delete globalThis[key]);
  }
  return {
    document, listeners: () => activeListeners,
    send(values) { window.dispatchEvent(Object.assign(new Event('devicemotion'), values)); }
  };
}

test('collects one row per valid event and removes its listener', async t => {
  const simulation = browser(t);
  const result = captureBrowserMotion({ durationMs: 50 });
  await Promise.resolve();
  simulation.send({ accelerationIncludingGravity: { x: 1.25, y: 0, z: 9.75 } });
  simulation.send({ accelerationIncludingGravity: { x: null, y: 0, z: 0 } });
  simulation.send({ rotationRate: { alpha: 4, beta: 5, gamma: 6 } });
  const trace = await result;
  assert.equal(trace.eventCount, 3);
  assert.deepEqual(trace.rotationComponents, ['alpha', 'beta', 'gamma']);
  assert.deepEqual(trace.samples.map(({ tMs, ...values }) => values), [
    sample, { acceleration: null, rotationRate: [4, 5, 6] }
  ]);
  assert.equal(simulation.listeners(), 0);
});

test('cleans up on permission denial, abort while awaiting permission, and hiding', async t => {
  let answer;
  const simulation = browser(t, () => answer);
  answer = Promise.resolve('denied');
  await assert.rejects(captureBrowserMotion({ durationMs: 10 }), /permission was denied/);
  const controller = new AbortController();
  answer = new Promise(() => {});
  const aborted = captureBrowserMotion({ durationMs: 10, signal: controller.signal });
  controller.abort();
  await assert.rejects(aborted, { name: 'AbortError' });
  assert.equal(simulation.listeners(), 0);

  answer = Promise.resolve('granted');
  const hidden = captureBrowserMotion({ durationMs: 500 });
  await Promise.resolve();
  simulation.document.hidden = true;
  simulation.document.dispatchEvent(new Event('visibilitychange'));
  await assert.rejects(hidden, /page became hidden/);
  assert.equal(simulation.listeners(), 0);
});
