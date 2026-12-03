/// A three-component vector in the order reported by the capture source.
final class MotionVector {
  const MotionVector(this.first, this.second, this.third);

  factory MotionVector.fromJson(Object? value) {
    if (value is List &&
        value.length == 3 &&
        value.every((axis) => axis is num && axis.isFinite)) {
      return MotionVector((value[0] as num).toDouble(),
          (value[1] as num).toDouble(), (value[2] as num).toDouble());
    }
    throw const FormatException('Expected three finite vector components.');
  }

  final double first;
  final double second;
  final double third;

  bool get isFinite => first.isFinite && second.isFinite && third.isFinite;

  List<double> toJson() => [first, second, third];
}

/// Acceleration includes gravity in m/s². Rotation rate is in deg/s.
final class MotionSample {
  const MotionSample({this.acceleration, this.rotationRate, this.tMs});

  factory MotionSample.fromJson(Map<String, Object?> value) {
    final acceleration = value['acceleration'];
    final rotationRate = value['rotationRate'];
    final time = value['tMs'];
    if (time != null && (time is! num || !time.isFinite || time < 0)) {
      throw const FormatException(
          'Expected a non-negative finite callback time.');
    }
    return MotionSample(
      acceleration:
          acceleration == null ? null : MotionVector.fromJson(acceleration),
      rotationRate:
          rotationRate == null ? null : MotionVector.fromJson(rotationRate),
      tMs: (time as num?)?.toDouble(),
    );
  }

  final MotionVector? acceleration;
  final MotionVector? rotationRate;

  /// Optional callback time in milliseconds relative to capture start.
  final double? tMs;

  Map<String, Object?> toJson() => {
        if (tMs != null) 'tMs': tMs,
        'acceleration': acceleration?.toJson(),
        'rotationRate': rotationRate?.toJson(),
      };
}

/// A completed foreground capture, with rotation component names and callback timing.
final class MotionTrace {
  MotionTrace({
    required this.source,
    required List<String> rotationComponents,
    required this.captureDurationMs,
    required this.eventCount,
    required List<MotionSample> samples,
  })  : rotationComponents = List.unmodifiable(rotationComponents),
        samples = List.unmodifiable(samples);

  final String source;
  final List<String> rotationComponents;
  final double captureDurationMs;
  final int eventCount;
  final List<MotionSample> samples;

  Map<String, Object?> toJson() => {
        'source': source,
        'rotationComponents': rotationComponents,
        'captureDurationMs': captureDurationMs,
        'eventCount': eventCount,
        'samples': samples.map((sample) => sample.toJson()).toList(),
      };
}
