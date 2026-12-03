import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/foundation.dart';
import 'package:flutter/widgets.dart';
import 'package:sensors_plus/sensors_plus.dart';

import 'motion_types.dart';

const motionSource = 'native-sensors';
const rotationComponents = ['x', 'y', 'z'];

void requireSecureContext() {}

Future<Stream<MotionSample>> openMotionStream() async {
  if (defaultTargetPlatform != TargetPlatform.android &&
      defaultTargetPlatform != TargetPlatform.iOS) {
    throw UnsupportedError(
        'Native motion capture is available on Android and iOS.');
  }
  final binding = WidgetsFlutterBinding.ensureInitialized();
  final state = binding.lifecycleState;
  if (state != null && state != AppLifecycleState.resumed) {
    throw StateError('Keep the app active during motion capture.');
  }

  final subscriptions = <StreamSubscription<dynamic>>[];
  final failed = <String>{};
  late final StreamController<MotionSample> controller;
  final observer = _ForegroundObserver(() {
    if (controller.hasListener) {
      controller.addError(StateError(
          'Motion capture ended because the app left the foreground.'));
    }
  });

  void fail(String sensor, Object error, StackTrace stack) {
    if (controller.hasListener && failed.add(sensor) && failed.length == 2) {
      controller.addError(error, stack);
    }
  }

  controller = StreamController<MotionSample>(
    onListen: () {
      binding.addObserver(observer);
      try {
        subscriptions.add(accelerometerEventStream().listen(
          (event) => controller.add(MotionSample(
              acceleration: MotionVector(event.x, event.y, event.z))),
          onError: (Object error, StackTrace stack) =>
              fail('acceleration', error, stack),
        ));
        subscriptions.add(gyroscopeEventStream().listen(
          (event) {
            const toDegrees = 180 / math.pi;
            controller.add(MotionSample(
                rotationRate: MotionVector(
              event.x * toDegrees,
              event.y * toDegrees,
              event.z * toDegrees,
            )));
          },
          onError: (Object error, StackTrace stack) =>
              fail('rotation', error, stack),
        ));
      } catch (error, stack) {
        controller.addError(error, stack);
      }
    },
    onCancel: () async {
      binding.removeObserver(observer);
      await Future.wait(
          subscriptions.map((subscription) => subscription.cancel()));
    },
  );
  return controller.stream;
}

final class _ForegroundObserver extends WidgetsBindingObserver {
  _ForegroundObserver(this.onBackground);
  final void Function() onBackground;

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state != AppLifecycleState.resumed) onBackground();
  }
}
