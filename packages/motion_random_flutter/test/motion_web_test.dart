@TestOn('browser')
library;

import 'dart:async';
import 'dart:convert';
import 'dart:js_interop';
import 'dart:js_interop_unsafe';

import 'package:flutter_test/flutter_test.dart';
import 'package:motion_random_flutter/motion_random_flutter.dart';
import 'package:web/web.dart' as web;

@JS('window.DeviceMotionEvent')
external JSObject get motionConstructor;

void main() {
  test('requests permission and captures browser vectors on Flutter Web',
      () async {
    final oldPermission = motionConstructor['requestPermission'];
    addTearDown(() => motionConstructor['requestPermission'] = oldPermission);
    final requested = Completer<void>();
    motionConstructor['requestPermission'] = (() {
      requested.complete();
      return Future.value('granted'.toJS).toJS;
    }).toJS;

    final capture = captureMotion(duration: const Duration(milliseconds: 250));
    await requested.future;
    await Future<void>.delayed(Duration.zero);
    web.window.dispatchEvent(web.DeviceMotionEvent(
        'devicemotion',
        web.DeviceMotionEventInit(
          accelerationIncludingGravity:
              web.DeviceMotionEventAccelerationInit(x: 1.25, y: 0, z: 9.75),
          rotationRate: web.DeviceMotionEventRotationRateInit(
              alpha: 4, beta: 5, gamma: 6),
        )));

    final trace = await capture.result;
    expect(trace.source, 'browser-devicemotion');
    expect(trace.rotationComponents, ['alpha', 'beta', 'gamma']);
    expect(trace.samples.single.acceleration?.toJson(), [1.25, 0, 9.75]);
    expect(trace.samples.single.rotationRate?.toJson(), [4, 5, 6]);
    final token = generateMotionBoundToken(trace.samples);
    expect(base64Url.decode(base64Url.normalize(token)).length, 32);
    expect(generateToken(), matches(RegExp(r'^[A-Za-z0-9_-]{43}$')));
  });

  test('cancels while waiting for the browser permission prompt', () async {
    final oldPermission = motionConstructor['requestPermission'];
    addTearDown(() => motionConstructor['requestPermission'] = oldPermission);
    final permission = Completer<JSString>();
    motionConstructor['requestPermission'] =
        (() => permission.future.toJS).toJS;
    final capture = captureMotion(duration: const Duration(seconds: 1));
    final canceled = expectLater(capture.result, throwsStateError);
    capture.cancel();
    await canceled;
    permission.complete('granted'.toJS);
  });
}
