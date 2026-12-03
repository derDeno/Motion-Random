import 'dart:async';
import 'dart:convert';

import 'package:crypto/crypto.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:motion_random_flutter/motion_random_flutter.dart';

void main() {
  const sample = MotionSample(acceleration: MotionVector(1.25, 0, 9.75));

  test('matches the prototype HMAC vector and ignores timestamps', () {
    final bytes = encodeMotion([sample]);
    final tag = Hmac(sha256, List.filled(32, 0x42)).convert(bytes).bytes;
    expect(base64UrlEncode(tag).replaceAll('=', ''),
        '2s-PVhf-lE4kUuLXQOsFd1dPoy9PkpcCEpDv92Vd8OU');
    const changed =
        MotionSample(acceleration: MotionVector(1.25, -0.0, 9.75), tMs: 98);
    expect(encodeMotion([changed]), bytes);
    final second = encodeMotion(
        [sample, const MotionSample(rotationRate: MotionVector(0.5, -12, 42))]);
    expect(second.sublist(0, bytes.length), bytes);
    expect(second[bytes.length], 2);
  });

  test('reads prior JSON samples and rejects malformed vectors', () {
    expect(
        encodeMotion([
          MotionSample.fromJson({
            'acceleration': [1.25, 0, 9.75]
          })
        ]),
        encodeMotion([sample]));
    expect(
        () => MotionSample.fromJson({
              'acceleration': [0, 0]
            }),
        throwsFormatException);
    expect(() => encodeMotion([]), throwsArgumentError);
    expect(() => generateMotionBoundToken([const MotionSample()]),
        throwsArgumentError);
    expect(
        () => encodeMotion(
            [const MotionSample(rotationRate: MotionVector(double.nan, 0, 0))]),
        throwsArgumentError);
  });

  test('generates fresh 32-byte tokens', () {
    final tokens = {
      generateToken(),
      generateToken(),
      generateMotionBoundToken([sample]),
      generateMotionBoundToken([sample])
    };
    expect(tokens.length, 4);
    for (final token in tokens) {
      expect(token, matches(RegExp(r'^[A-Za-z0-9_-]{43}$')));
      expect(base64Url.decode(base64Url.normalize(token)).length, 32);
    }
  });

  TestWidgetsFlutterBinding.ensureInitialized();
  const acceleration = 'dev.fluttercommunity.plus/sensors/accelerometer';
  const rotation = 'dev.fluttercommunity.plus/sensors/gyroscope';
  const codec = StandardMethodCodec();

  Future<void> testNativeCapture({required bool cancel}) async {
    debugDefaultTargetPlatformOverride = TargetPlatform.android;
    addTearDown(() => debugDefaultTargetPlatformOverride = null);
    final messenger =
        TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
    messenger.setMockMethodCallHandler(
        const MethodChannel('dev.fluttercommunity.plus/sensors/method'),
        (_) async => null);
    final listens = [Completer<void>(), Completer<void>()];
    final stops = <String>{};
    for (final (index, channel) in [acceleration, rotation].indexed) {
      messenger.setMockMethodCallHandler(MethodChannel(channel), (call) async {
        if (call.method == 'listen') listens[index].complete();
        if (call.method == 'cancel') stops.add(channel);
        return null;
      });
    }

    final capture = captureMotion(duration: const Duration(milliseconds: 150));
    final result =
        cancel ? expectLater(capture.result, throwsStateError) : capture.result;
    await Future.wait(listens.map((listen) => listen.future));
    if (cancel) {
      capture.cancel();
      await result;
    } else {
      await messenger.handlePlatformMessage(acceleration,
          codec.encodeSuccessEnvelope([1.25, 0.0, 9.75, 0.0]), null);
      await messenger.handlePlatformMessage(
          rotation,
          codec.encodeSuccessEnvelope([3.141592653589793, 0.0, 0.0, 0.0]),
          null);
      final trace = await capture.result;
      expect(trace.source, 'native-sensors');
      expect(trace.rotationComponents, ['x', 'y', 'z']);
      expect(trace.eventCount, 2);
      expect(trace.samples[0].acceleration?.toJson(), [1.25, 0, 9.75]);
      expect(trace.samples[0].rotationRate, isNull);
      expect(trace.samples[1].rotationRate?.first, closeTo(180, 0.000001));
      expect(trace.samples[1].acceleration, isNull);
    }
    await Future<void>.delayed(Duration.zero);
    expect(stops, {acceleration, rotation});
  }

  test('collects native accelerometer and gyro callbacks and unsubscribes',
      () => testNativeCapture(cancel: false));
  test('unsubscribes on cancellation', () => testNativeCapture(cancel: true));
}
