/// Secure platform-generated tokens and optional foreground motion capture.
library;

import 'dart:async';
import 'dart:convert';
import 'dart:math';
import 'dart:typed_data';

import 'package:crypto/crypto.dart';

import 'src/motion_types.dart';
import 'src/platform_native.dart'
    if (dart.library.js_interop) 'src/platform_web.dart' as platform;

export 'src/motion_types.dart';

final _prefix = ascii.encode('phone-motion-token-v1\x00');
const _bytesPerSample = 49;

/// Encode ordered samples using the prototype's v1 binary format.
Uint8List encodeMotion(List<MotionSample> samples) {
  if (samples.isEmpty)
    throw ArgumentError('At least one motion sample is required.');
  final bytes = Uint8List(_prefix.length + _bytesPerSample * samples.length);
  final view = ByteData.sublistView(bytes);
  bytes.setAll(0, _prefix);
  var offset = _prefix.length;

  for (final sample in samples) {
    final acceleration = sample.acceleration;
    final rotation = sample.rotationRate;
    if ((acceleration == null && rotation == null) ||
        acceleration?.isFinite == false ||
        rotation?.isFinite == false) {
      throw ArgumentError(
          'Each motion sample needs at least one finite three-component vector.');
    }
    bytes[offset++] =
        (acceleration == null ? 0 : 1) | (rotation == null ? 0 : 2);
    for (final vector in [acceleration, rotation]) {
      for (final axis in vector?.toJson() ?? const [0.0, 0.0, 0.0]) {
        view.setFloat64(offset, axis == 0 ? 0.0 : axis, Endian.big);
        offset += 8;
      }
    }
  }
  return bytes;
}

Uint8List _secureBytes() {
  platform.requireSecureContext();
  final random = Random.secure();
  return Uint8List.fromList(List.generate(32, (_) => random.nextInt(256)));
}

String _base64Url(List<int> bytes) =>
    base64UrlEncode(bytes).replaceAll('=', '');

/// Generate an unpadded Base64url token from 32 platform-random bytes.
String generateToken() => _base64Url(_secureBytes());

/// Bind the output to the samples with HMAC-SHA-256 and a fresh platform-generated key.
String generateMotionBoundToken(List<MotionSample> samples) {
  final message = encodeMotion(samples);
  final key = _secureBytes();
  return _base64Url(Hmac(sha256, key).convert(message).bytes);
}

/// A foreground capture that can be canceled when its caller no longer needs it.
final class MotionCapture {
  MotionCapture._(this.result, this._cancel);

  final Future<MotionTrace> result;
  final void Function() _cancel;

  void cancel() => _cancel();
}

/// Start a bounded capture. On the web, call directly from a user gesture.
MotionCapture captureMotion({Duration duration = const Duration(seconds: 10)}) {
  if (duration < const Duration(milliseconds: 1) ||
      duration > const Duration(minutes: 1)) {
    throw RangeError('Motion capture duration must be between 1 and 60000 ms.');
  }
  final canceled = Completer<void>();
  return MotionCapture._(_collect(duration, canceled.future), () {
    if (!canceled.isCompleted) canceled.complete();
  });
}

Future<MotionTrace> _collect(Duration duration, Future<void> canceled) async {
  Future<T> untilCanceled<T>(Future<T> operation) => Future.any([
        operation,
        canceled.then<T>((_) => throw StateError('Motion capture canceled.')),
      ]);

  final stream = await untilCanceled(platform.openMotionStream());
  final samples = <MotionSample>[];
  final finished = Completer<void>();
  final clock = Stopwatch()..start();
  var eventCount = 0;
  final subscription = stream.listen(
    (sample) {
      final micros = clock.elapsedMicroseconds;
      if (micros >= duration.inMicroseconds) return;
      eventCount++;
      final acceleration =
          sample.acceleration?.isFinite == true ? sample.acceleration : null;
      final rotation =
          sample.rotationRate?.isFinite == true ? sample.rotationRate : null;
      if (acceleration != null || rotation != null) {
        samples.add(MotionSample(
            acceleration: acceleration,
            rotationRate: rotation,
            tMs: micros / 1000));
      }
    },
    onError: (Object error, StackTrace stack) {
      if (!finished.isCompleted) finished.completeError(error, stack);
    },
    onDone: () {
      if (!finished.isCompleted)
        finished.completeError(StateError('The motion stream closed early.'));
    },
  );
  final timer = Timer(duration, () {
    if (!finished.isCompleted) finished.complete();
  });
  try {
    await untilCanceled(finished.future);
  } finally {
    timer.cancel();
    await subscription.cancel();
  }

  if (samples.isEmpty) throw StateError('No usable motion readings arrived.');
  return MotionTrace(
    source: platform.motionSource,
    rotationComponents: platform.rotationComponents,
    captureDurationMs: duration.inMicroseconds / 1000,
    eventCount: eventCount,
    samples: samples,
  );
}
