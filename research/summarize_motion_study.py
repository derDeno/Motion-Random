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
        )
    if sensor == "acceleration" and any(delta <= 250 for delta in deltas):
        for label, width in (("tenth", 0.1), ("whole", 1.0)):
            distinct, matches = window_metrics(observed, 0, 10_000, width)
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
    args = parser.parse_args()
    if not args.data.is_dir():
        parser.error("Pass the existing data directory created by the recorder.")
    print(json.dumps(summarize(args.data), indent=2, ensure_ascii=False))
