import 'dart:async';
import 'dart:js_interop';
import 'dart:js_interop_unsafe';

import 'package:web/web.dart' as web;

import 'motion_types.dart';

const motionSource = 'browser-devicemotion';
const rotationComponents = ['alpha', 'beta', 'gamma'];

@JS('window.DeviceMotionEvent')
external JSObject? get _motionConstructor;

void requireSecureContext() {
  if (!web.window.isSecureContext) {
    throw UnsupportedError('This operation requires HTTPS or localhost.');
  }
}

Future<Stream<MotionSample>> openMotionStream() async {
  requireSecureContext();
  final constructor = _motionConstructor;
  if (constructor == null)
    throw UnsupportedError('DeviceMotionEvent is unavailable.');
  if (web.document.hidden)
    throw StateError('Keep the browser tab visible during motion capture.');
  if (constructor['requestPermission'] != null) {
    final permission = await constructor
        .callMethod<JSPromise<JSString>>('requestPermission'.toJS)
        .toDart;
    if (permission.toDart != 'granted')
      throw StateError('Motion permission was denied.');
  }
  if (web.document.hidden)
    throw StateError('Keep the browser tab visible during motion capture.');

  late final StreamController<MotionSample> controller;
  final onMotion = ((web.Event event) {
    final motion = event as web.DeviceMotionEvent;
    final acceleration = motion.accelerationIncludingGravity;
    final rotation = motion.rotationRate;
    controller.add(MotionSample(
      acceleration: _vector(acceleration?.x, acceleration?.y, acceleration?.z),
      rotationRate: _vector(rotation?.alpha, rotation?.beta, rotation?.gamma),
    ));
  }).toJS;
  final onPageHide = ((web.Event _) {
    controller.addError(
        StateError('Motion capture ended because the page became hidden.'));
  }).toJS;
  final onVisibility = ((web.Event _) {
    if (web.document.hidden) {
      controller.addError(
          StateError('Motion capture ended because the page became hidden.'));
    }
  }).toJS;

  controller = StreamController<MotionSample>(
    onListen: () {
      web.window.addEventListener('devicemotion', onMotion);
      web.window.addEventListener('pagehide', onPageHide);
      web.document.addEventListener('visibilitychange', onVisibility);
    },
    onCancel: () {
      web.window.removeEventListener('devicemotion', onMotion);
      web.window.removeEventListener('pagehide', onPageHide);
      web.document.removeEventListener('visibilitychange', onVisibility);
    },
  );
  return controller.stream;
}

MotionVector? _vector(num? first, num? second, num? third) {
  if (first == null || second == null || third == null) return null;
  final vector =
      MotionVector(first.toDouble(), second.toDouble(), third.toDouble());
  return vector.isFinite ? vector : null;
}
