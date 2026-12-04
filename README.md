# Phone motion experiment

How much unpredictability do phone accelerometer and gyroscope readings retain after the operating system and browser process them? [The single-file proof of concept](proof-of-concept.html) captures comparable trials and exports the readings for offline analysis. The browser demo exercises the capture and token designs for a future native app. The papers report a public-data reanalysis and a [two-handset browser pilot](research/README.md), and propose a native-versus-browser hardware study.

- **White paper** — [PDF](white%20paper.pdf) · [Word](white%20paper.docx)
- **ICAIIT 2027 manuscript** — [PDF](ICAIIT%202027%20-%20Author%20Copy.pdf) · [Word](ICAIIT%202027%20-%20Author%20Copy.docx)

## Libraries

| Package | Supported use |
| --- | --- |
| [`@derdeno/motion-random`](packages/motion-random/README.md) | JavaScript and TypeScript projects. Browser motion capture and token generation in browsers and Node.js. |
| [`motion_random_flutter`](packages/motion_random_flutter/README.md) | Flutter apps with native Android and iOS sensors or browser sensors on Flutter Web. |

Both packages provide platform-generated tokens, optional foreground motion capture, and the same versioned encoding. They can be installed from the checkout.

## License

The repository and both packages are available under the [MIT License](LICENSE.md). Commercial use, modification, and redistribution are permitted. Include the copyright and permission notices in all copies or substantial portions. Third-party dependencies and external datasets follow their own license terms.

## Run a trial

Serve `proof-of-concept.html` as a top-level page over HTTPS on a phone or tablet. Allow motion access when prompted. On the same device, alternate stationary and gently shaking trials. Each trial has a three-second setup period followed by a ten-second recording window. Keep the screen awake and the page visible. Download the traces before closing or reloading the tab.

For desktop testing, run `python -m http.server 8000 --bind 127.0.0.1` from this directory and open `http://localhost:8000/proof-of-concept.html`. The platform token works on a secure page even when motion data is unavailable. An HTTP LAN address does not provide the secure context needed for mobile motion access.

The table compares distinct vectors as delivered by the browser against the same vectors rounded to whole units. A larger count shows more observed variation. To quantify unpredictability, collect repeated trials across devices and browsers, then use a [NIST SP 800-90B](https://csrc.nist.gov/pubs/sp/800/90/b/final) non-IID assessment on documented quantizations of the original stream. Compare stationary, shaking, and repeatable movement conditions. Account for what an observer could know about the movement. Analyze timestamps separately and quantify any changes from filtering, rounding, rate limits, and correlations between samples or sensors.

## Trace format

- `phone-motion-traces-v1` records the source, setup and capture durations, component order and units, and a list of trials. Each trial records its condition, optional device label, number of in-window events, and samples in arrival order.
- Each sample contains relative `tMs` at callback receipt, `acceleration` with gravity in m/s², and `rotationRate` in degrees per second. Vectors contain three finite numbers or `null` when the browser did not supply a complete vector. Events missing both vectors contribute only to the event count. Browser rotation values preserve the API’s `alpha`, `beta`, `gamma` property order.
- Traces stay in page memory unless the user downloads them. The export contains sensor readings and the optional device label. It excludes tokens and HMAC keys.

## Token format

- **Platform baseline** uses `crypto.getRandomValues()` to draw 32 bytes.
- **Motion-bound** generates a fresh, non-extractable 256-bit Web Crypto HMAC key and computes HMAC-SHA-256 of the latest trial’s measurement vectors. The output is 32 bytes in both modes, encoded as unpadded Base64url. Security relies on the platform’s secure generator. The design makes no claim of extra security from motion or resilience to a failed generator. These are demo tokens. Use the platform authenticator to create a [passkey](https://www.w3.org/TR/webauthn-3/#credential-key-pair).

For a native port, the HMAC message starts with ASCII `phone-motion-token-v1` followed by one NUL byte. Append a 49-byte record for each accepted sample, in capture order. The first byte is a presence mask (bit 0 for acceleration, bit 1 for rotation rate). The next six fields are big-endian IEEE 754 binary64 values, acceleration first, then rotation, in the declared component order. Encode missing vector slots and negative zero as positive zero. Timestamps, trial labels, and device metadata are excluded from the message.

The interoperability test uses a key of 32 `0x42` bytes, one acceleration vector `[1.25, 0, 9.75]`, and rotation rate `null`. It produces the following token.

```text
2s-PVhf-lE4kUuLXQOsFd1dPoy9PkpcCEpDv92Vd8OU
```

## Native app path

- **Android** can record the `TYPE_ACCELEROMETER` and `TYPE_GYROSCOPE` streams through `SensorManager`. The accelerometer already reports m/s² including gravity. Convert gyroscope rad/s to degrees per second. Use `SecureRandom` and `Mac` with `HmacSHA256`. [Android motion sensors](https://developer.android.com/develop/sensors-and-location/sensors/sensors_motion) · [SecureRandom](https://developer.android.com/reference/java/security/SecureRandom) · [Mac](https://developer.android.com/reference/javax/crypto/Mac)
- **iOS** can record `CMAccelerometerData` and `CMGyroData` through `CMMotionManager`. Convert acceleration in g to m/s² by multiplying by 9.80665 and gyroscope rad/s to degrees per second. Use `SecRandomCopyBytes` and CryptoKit `HMAC<SHA256>`. [Core Motion](https://developer.apple.com/documentation/coremotion) · [SecRandomCopyBytes](https://developer.apple.com/documentation/security/secrandomcopybytes(_:_:_:)) · [CryptoKit HMAC](https://developer.apple.com/documentation/cryptokit/hmac)

Record one row per native sensor callback with the other vector absent when streams arrive independently. Record platform, sensor type, clock, and component order in the export. Before pooling native and browser readings, verify axis order, sign conventions, and sampling rate on each device. The native APIs expose a different processing path from the browser, so compare paired trials on the same handset to measure what the browser preserves.
