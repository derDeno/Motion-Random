"""Summarize one local browser study directory without counting aborted trials as measurements."""

import argparse
from collections import Counter, defaultdict
from itertools import pairwise
import json
from pathlib import Path
from statistics import median

from analyze_shakeunlock import window_metrics


def describe(samples, sensor):
    observed = [(sample["tMs"], sample[sensor]) for sample in samples if sample[sensor] is not None]
    deltas = [right[0] - left[0] for left, right in pairwise(observed) if right[0] > left[0]]
    summary = {"readings": len(observed)}
    if deltas:
        summary.update(
            spanMs=observed[-1][0] - observed[0][0],
            medianCallbackGapMs=median(deltas),
            maxCallbackGapMs=max(deltas),
        )
    if sensor == "acceleration":
        summary["unroundedDistinctVectors"] = len({tuple(vector) for _, vector in observed})
        summary.update(quantized_window(observed, 0, 10_000))
        trimmed = quantized_window(observed, 1_000, 9_000)
        if trimmed:
            summary["trimmedWindow"] = trimmed
    return summary


def quantized_window(observed, start, stop):
    window = [(time, vector) for time, vector in observed if start <= time < stop]
    comparable_pairs = sum(0 < right[0] - left[0] <= 250 for left, right in pairwise(window))
    if not comparable_pairs:
        return {}
    summary = {"comparablePairs": comparable_pairs}
    for label, width in (("tenth", 0.1), ("whole", 1.0)):
        distinct, matches = window_metrics(window, start, stop, width)
        summary[label] = {"distinctVectors": distinct, "previousVectorMatchFraction": matches}
    return summary


def describe_device(records):
    conditions = defaultdict(set)
    for record in records:
        if "whole" in record["acceleration"]:
            conditions[record["sessionId"]].add(record["condition"])
    return {
        "attemptOutcomes": dict(Counter(record["outcome"] for record in records)),
        "accelerationPairedSessions": sorted(
            session for session, names in conditions.items() if names == {"stationary", "shaking"}
        ),
        "trials": sorted(records, key=lambda record: record["receivedAt"]),
    }


def summarize(data):
    devices = defaultdict(list)
    for path in sorted(data.glob("*.json")):
        saved = json.loads(path.read_text(encoding="utf-8"))
        trace = saved["trace"]
        trial = trace["trials"][0]
        devices[trial["setup"]].append({
            "trialId": trial["trialId"],
            "sessionId": trace["sessionId"],
            "receivedAt": saved["receivedAt"],
            "condition": trial["condition"],
            "outcome": trial["outcome"],
            "motionEvents": trial["eventCount"],
            "acceleration": describe(trial["samples"], "acceleration"),
            "rotationRate": describe(trial["samples"], "rotationRate"),
        })

    return {
        "source": "browser-devicemotion",
        "totalAttempts": sum(map(len, devices.values())),
        "devices": {label: describe_device(records) for label, records in sorted(devices.items())},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path, help="The recorder's data directory")
    parser.add_argument("--paper", action="store_true", help="Omit trial identifiers and exact receipt times")
    args = parser.parse_args()
    if not args.data.is_dir():
        parser.error("Pass the existing data directory created by the recorder.")
    summary = summarize(args.data)
    if args.paper:
        for device in summary["devices"].values():
            device["accelerationPairedSessionCount"] = len(device.pop("accelerationPairedSessions"))
            for record in device["trials"]:
                for field in ("trialId", "sessionId", "receivedAt"):
                    del record[field]
    print(json.dumps(summary, indent=2, ensure_ascii=False))
