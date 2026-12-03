# motion_random_flutter

Generate platform-random tokens in Flutter and optionally capture motion from Android, iOS, or browser sensors. The package shares the prototype’s binary trace encoding with the JavaScript library.

## Install from a local checkout

Add this dependency to your app’s `pubspec.yaml`.

```yaml
dependencies:
  motion_random_flutter:
    path: /path/to/PassKey-Mobile-Algo/packages/motion_random_flutter
```

Use Flutter 3.19+ and Dart 3.3+. Native sensor builds inherit the requirements of [sensors_plus](https://pub.dev/packages/sensors_plus#requirements). Include a purpose string for `NSMotionUsageDescription` in your iOS app’s `Info.plist`. For Flutter Web, use HTTPS or localhost.

## Generate a token

```dart
import 'package:motion_random_flutter/motion_random_flutter.dart';

final token = generateToken();
```

The token is a 43-character, unpadded Base64url encoding of 32 bytes from `Random.secure()`. Baseline tokens work independently of sensor access.

## Capture and use motion

```dart
import 'package:motion_random_flutter/motion_random_flutter.dart';

Future<String> tokenFromTap() async {
  final capture = captureMotion(duration: const Duration(seconds: 10));
  final trace = await capture.result;
  return generateMotionBoundToken(trace.samples);
}
```

Start capture directly from a tap handler to allow the browser permission prompt. Keep the `MotionCapture` handle if you need to call `cancel()` from your app’s cancel action or on disposal. A canceled or interrupted capture, denied permission, or a window with no usable readings completes with an error. The duration can be 1–60,000 ms.

Acceleration includes gravity and uses m/s². Rotation uses deg/s. On Android and iOS, the library preserves native `x, y, z` ordering and emits one record per sensor callback. On Flutter Web, it preserves the browser’s `alpha, beta, gamma` rotation order. Each trace labels its source and component order. Compare readings across sources only after verifying the axis mapping. `MotionTrace.toJson()` exports a trace and `MotionSample.fromJson()` accepts individual samples from the prototype.

## Interoperability and security

`encodeMotion()` uses the [same encoding as the JavaScript package](../../README.md#token-format). Timestamps and metadata are excluded from the bytes used by HMAC. The motion-bound token uses a fresh 32-byte key from `Random.secure()`, so repeated traces yield fresh tokens. The token’s security relies on platform randomness. The capture code returns readings in memory for the caller to handle.

Run `flutter test` from this directory for the protocol test vector and mocked native sensor tests. Run `flutter test --platform chrome test/motion_web_test.dart` to exercise browser capture with simulated sensor events on SDKs that support the Chrome test runner. The [MIT License](LICENSE) permits commercial use and requires retaining the copyright and permission notices in copies or substantial portions.
