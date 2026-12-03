const prefix = new TextEncoder().encode('phone-motion-token-v1\0');
const bytesPerSample = 49;

function platformCrypto() {
  const crypto = globalThis.crypto;
  if (!crypto?.getRandomValues || globalThis.isSecureContext === false) {
    throw new Error('Secure platform randomness requires HTTPS, localhost, or a supported Node.js runtime.');
  }
  return crypto;
}

function base64Url(bytes) {
  return btoa(String.fromCharCode(...bytes)).replaceAll('+', '-').replaceAll('/', '_').replace(/=+$/, '');
}

function isVector(value) {
  return Array.isArray(value) && value.length === 3 &&
    Number.isFinite(value[0]) && Number.isFinite(value[1]) && Number.isFinite(value[2]);
}

/** Encode ordered samples using the prototype's v1 binary format. */
export function encodeMotion(samples) {
  if (!Array.isArray(samples) || !samples.length) {
    throw new TypeError('At least one motion sample is required.');
  }
  const bytes = new Uint8Array(prefix.length + samples.length * bytesPerSample);
  const view = new DataView(bytes.buffer);
  bytes.set(prefix);
  let offset = prefix.length;

  for (const sample of samples) {
    const { acceleration = null, rotationRate = null } = sample ?? {};
    if ((!acceleration && !rotationRate) ||
        (acceleration !== null && !isVector(acceleration)) ||
        (rotationRate !== null && !isVector(rotationRate))) {
      throw new TypeError('Each motion sample needs at least one finite three-component vector.');
    }
    bytes[offset++] = (acceleration ? 1 : 0) | (rotationRate ? 2 : 0);
    for (const vector of [acceleration, rotationRate]) {
      for (let axis = 0; axis < 3; axis++) {
        view.setFloat64(offset, vector?.[axis] || 0, false);
        offset += 8;
      }
    }
  }
  return bytes;
}

/** Generate an unpadded Base64url token from 32 platform-random bytes. */
export function generateToken() {
  return base64Url(platformCrypto().getRandomValues(new Uint8Array(32)));
}

/** Bind the output to the samples with HMAC-SHA-256 and a fresh platform-generated key. */
export async function generateMotionBoundToken(samples) {
  const { subtle } = platformCrypto();
  if (!subtle) throw new Error('Motion-bound tokens require Web Crypto HMAC.');
  const message = encodeMotion(samples);
  const key = await subtle.generateKey({ name: 'HMAC', hash: 'SHA-256', length: 256 }, false, ['sign']);
  return base64Url(new Uint8Array(await subtle.sign('HMAC', key, message)));
}

function readVector(source, keys) {
  if (!source) return null;
  const values = keys.map(key => source[key]);
  return isVector(values) ? values : null;
}

/** Request browser motion access from a user gesture and record one foreground window. */
export async function captureBrowserMotion({ durationMs = 10_000, signal } = {}) {
  if (!Number.isInteger(durationMs) || durationMs < 1 || durationMs > 60_000) {
    throw new RangeError('Motion capture duration must be between 1 and 60000 ms.');
  }
  const { window, document, DeviceMotionEvent } = globalThis;
  if (!globalThis.isSecureContext || !window || !document || typeof DeviceMotionEvent !== 'function') {
    throw new Error('Browser motion capture requires a secure page and DeviceMotionEvent support.');
  }
  if (document.hidden) throw new Error('Keep the browser tab visible during motion capture.');

  return new Promise((resolve, reject) => {
    const samples = [];
    let eventCount = 0;
    let timer;
    let startedAt;
    let settled = false;

    function finish(error) {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      signal?.removeEventListener('abort', abort);
      window.removeEventListener('devicemotion', record);
      window.removeEventListener('pagehide', leave);
      document.removeEventListener('visibilitychange', checkVisibility);
      if (error !== undefined) reject(error);
      else if (!samples.length) reject(new Error('No usable motion readings arrived.'));
      else resolve({
        source: 'browser-devicemotion',
        rotationComponents: ['alpha', 'beta', 'gamma'],
        captureDurationMs: durationMs,
        eventCount,
        samples
      });
    }

    function abort() {
      finish(signal.reason ?? new DOMException('Motion capture canceled.', 'AbortError'));
    }

    function leave() {
      finish(new Error('Motion capture ended because the page became hidden.'));
    }

    function checkVisibility() {
      if (document.hidden) leave();
    }

    function record(event) {
      const tMs = performance.now() - startedAt;
      if (tMs >= durationMs) return;
      eventCount++;
      const acceleration = readVector(event.accelerationIncludingGravity, ['x', 'y', 'z']);
      const rotationRate = readVector(event.rotationRate, ['alpha', 'beta', 'gamma']);
      if (acceleration || rotationRate) samples.push({ tMs, acceleration, rotationRate });
    }

    async function start() {
      if (typeof DeviceMotionEvent.requestPermission === 'function' &&
          await DeviceMotionEvent.requestPermission() !== 'granted') {
        throw new Error('Motion permission was denied.');
      }
      if (settled) return;
      if (document.hidden) {
        leave();
        return;
      }
      startedAt = performance.now();
      window.addEventListener('devicemotion', record);
      window.addEventListener('pagehide', leave);
      document.addEventListener('visibilitychange', checkVisibility);
      timer = setTimeout(finish, durationMs);
    }

    if (signal?.aborted) abort();
    else {
      signal?.addEventListener('abort', abort, { once: true });
      void start().catch(error => finish(error ?? new Error('Could not access motion sensors.')));
    }
  });
}
