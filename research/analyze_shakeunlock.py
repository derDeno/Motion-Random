"""Reproduce the ShakeUnlock secondary analysis using the two official source files."""

import argparse
from collections import Counter, defaultdict
import csv
from hashlib import file_digest
from itertools import pairwise
import json
from math import floor, isfinite
from pathlib import Path
import random
from statistics import mean, quantiles

PHONE_MODELS = {"GTI9505", "XT1032"}
BIN_WIDTHS = (0.1, 1.0)
ANALYSES = {
    "primary": (0, 10_000, True),
    "trimmed": (1_000, 9_000, True),
    "gap_tolerant": (0, 10_000, False),
}
MAX_GAP_MS = 250
RESAMPLES = 10_000
SEED = 5144


def phone_trials(metadata, recordings):
    with metadata.open(encoding="utf-8-sig", newline="") as stream:
        seen = set()
        for row in csv.DictReader(stream):
            if row["device_Model"] not in PHONE_MODELS or row["Sensor_Type"] != "Accel":
                continue
            key = row["subject_ID"], row["try_ID"]
            filename = row["file_Name"]
            if key in seen or Path(filename).name != filename:
                raise ValueError(f"Unexpected metadata entry for trial {key}.")
            seen.add(key)
            yield key[0], row["device_Model"], recordings / filename


def load_trace(path):
    measurements = []
    with path.open(encoding="utf-8-sig") as stream:
        for line in stream:
            if not line.strip():
                continue
            timestamp, *fields = line.split()
            vector = tuple(map(float, fields))
            if len(vector) != 3 or not all(isfinite(value) for value in vector):
                raise ValueError(f"Invalid acceleration record in {path.name}.")
            measurements.append((int(timestamp), vector))
    if not measurements:
        return []
    origin = measurements[0][0]
    return [(timestamp - origin, vector) for timestamp, vector in measurements]


def eligible(trace):
    if any(right[0] < left[0] for left, right in pairwise(trace)):
        return [], "timestamp moved backwards"
    window = [(timestamp, vector) for timestamp, vector in trace if timestamp < 10_000]
    if not window or window[-1][0] < 9_500:
        return [], "under 9.5 seconds of coverage"
    return window, None


def has_long_gap(trace):
    return any(right[0] - left[0] > MAX_GAP_MS for left, right in pairwise(trace))


def quantize_vector(vector, width):
    scale = round(1 / width)
    return tuple(floor(value * scale + 0.5) for value in vector)


def window_metrics(trace, start, stop, width):
    symbols = [
        (time, quantize_vector(vector, width))
        for time, vector in trace if start <= time < stop
    ]
    edges = [
        left[1] == right[1] for left, right in pairwise(symbols)
        if 0 < right[0] - left[0] <= MAX_GAP_MS
    ]
    return len({symbol for _, symbol in symbols}), mean(edges)


def summarize(pairs):
    """Resample participants as blocks, preserving the pairing across grid widths."""
    rng = random.Random(SEED)
    by_metric = {name: [] for name in ("fine", "whole", "difference")}
    for _ in range(RESAMPLES):
        sample = rng.choices(pairs, k=len(pairs))
        fine, whole = (mean(values) for values in zip(*sample))
        for key, value in (("fine", fine), ("whole", whole), ("difference", whole - fine)):
            by_metric[key].append(value)
    fine_mean, whole_mean = (mean(values) for values in zip(*pairs))
    estimates = dict(fine=fine_mean, whole=whole_mean, difference=whole_mean - fine_mean)
    summary = {}
    for label, value in estimates.items():
        percentiles = quantiles(by_metric[label], n=1000, method="inclusive")
        summary[label] = {"mean": value, "ci95": [percentiles[24], percentiles[974]]}
    return summary


def analyze(metadata, recordings):
    results = {name: defaultdict(list) for name in ANALYSES}
    available = Counter()
    retained = {name: Counter() for name in ANALYSES}
    excluded = Counter()
    subjects = set()
    for participant, device, file in phone_trials(metadata, recordings):
        subjects.add(participant)
        available[device] += 1
        trace, reason = eligible(load_trace(file))
        if reason:
            excluded[reason] += 1
            continue
        has_gap = has_long_gap(trace)
        if has_gap:
            excluded["gap over 250 ms"] += 1
        for name, (start, stop, strict) in ANALYSES.items():
            if strict and has_gap:
                continue
            stats = [window_metrics(trace, start, stop, width) for width in BIN_WIDTHS]
            results[name][participant].append(stats)
            retained[name][device] += 1

    windows = {}
    for name, people in results.items():
        start, stop, strict = ANALYSES[name]
        by_metric = []
        for index in (0, 1):
            pairs = [
                tuple(mean(trial[grid][index] for trial in trials) for grid in range(2))
                for _, trials in sorted(people.items())
            ]
            by_metric.append(summarize(pairs))
        windows[name] = {
            "relative_window_ms": [start, stop],
            "exclude_trials_with_gaps_over_250_ms": strict,
            "phone_trials_retained": dict(retained[name]),
            "participants_retained": len(people),
            "distinct_vectors_per_trial": by_metric[0],
            "previous_vector_match_fraction": by_metric[1],
        }
    with metadata.open("rb") as stream:
        metadata_sha256 = file_digest(stream, "sha256").hexdigest()
    return {
        "dataset": "u'smile ShakeUnlock 2014, original acceleration recordings",
        "metadata_sha256": metadata_sha256,
        "phone_trials_available": dict(available),
        "trials_excluded_from_primary": dict(excluded),
        "participants_available": len(subjects),
        "bin_widths_m_per_s2": list(BIN_WIDTHS),
        "bootstrap_resamples": RESAMPLES,
        "bootstrap_seed": SEED,
        "analyses": windows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("metadata", type=Path)
    parser.add_argument("recordings", type=Path)
    args = parser.parse_args()
    print(json.dumps(analyze(args.metadata, args.recordings), indent=2))


if __name__ == "__main__":
    main()
