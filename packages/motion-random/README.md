# @derdeno/motion-random

Generate 32-byte tokens in a browser or Node.js, capture foreground phone motion, and optionally incorporate a trace into a token. The package is ESM and includes TypeScript declarations. It uses Web Crypto directly.

## Install from a local checkout

```sh
npm install /path/to/PassKey-Mobile-Algo/packages/motion-random
```

## Generate a token

```js
import { generateToken } from '@derdeno/motion-random';

const token = generateToken();
```

Use a secure browser context or Node.js 20+. The result is a 43-character, unpadded Base64url string.

## Capture and use motion in a browser

```js
import {
  captureBrowserMotion,
  generateMotionBoundToken,
} from '@derdeno/motion-random';

async function tokenFromTap(signal) {
  const trace = await captureBrowserMotion({ durationMs: 10_000, signal });
  return generateMotionBoundToken(trace.samples);
}
```

Call `tokenFromTap` directly from a click or tap handler so browsers that require permission can prompt the user. For cancellation, pass an `AbortController` signal and call `abort()` when the caller closes or navigates away. A denied permission, loss of foreground visibility, or a full window with no usable readings causes the capture to reject. The duration can be 1–60,000 ms.

Each returned sample captures a complete acceleration vector (including gravity, in m/s²), a complete rotation vector (in deg/s), or both. Browser rotation fields retain the `alpha, beta, gamma` order. `tMs` describes callback receipt relative to the window start. The event count includes events whose readings were unusable. The library collects and returns readings in memory.

## Interoperability and security

`encodeMotion(samples)` uses the prototype’s [v1 binary encoding](../../README.md#token-format), shared with the Flutter package. Pass ordered arrays of three finite values and use `null` or omission for an unavailable vector. A prototype trace’s `trials[n].samples` can be passed directly.

The default token comes from platform randomness. The motion-bound token uses a fresh platform-generated HMAC-SHA-256 key and binds the output to the supplied trace. Both modes return the same output length and rely on platform randomness for security. For WebAuthn passkeys, use your platform’s authenticator.

Run `npm test` from this directory. The [MIT License](LICENSE) permits commercial use and requires retaining the copyright and permission notices in copies or substantial portions.
