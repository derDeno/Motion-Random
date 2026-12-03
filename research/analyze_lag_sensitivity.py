"""Compare repeat rates at fixed elapsed times in the browser pilot and ShakeUnlock."""

import argparse
from bisect import bisect_left, bisect_right
from collections import defaultdict
import json
from pathlib import Path
from statistics import mean

from analyze_shakeunlock import (
    BIN_WIDTHS,
    eligible,
    has_long_gap,
    load_trace,
    phone_trials,
    quantize_vector,
    summarize,
)

LAGS_MS = (20, 50, 100, 200)
TOLERANCE_MS = 5


def match_pairs(times, lag, tolerance):
    if not times:
        return 0, []
    first = bisect_left(times, times[0] + lag)
    pairs = []
    for current in range(first, len(times)):
        target = times[current] - lag
        right = bisect_left(times, target, 0, current)
        candidates = [i for i in (right - 1, right) if 0 <= i < current]
        earlier = min(candidates, key=lambda i: (abs(times[i] - target), times[i]))
        if abs(times[earlier] - target) <= tolerance:
            # At the chosen timestamp, use the most recently recorded earlier row.
            prior = bisect_right(times, times[earlier], 0, current) - 1
            pairs.append((prior, current))
    return len(times) - first, pairs


def trace_metrics(trace, lag):
    times, vectors = zip(*trace) if trace else ((), ())
    targets, pairs = match_pairs(times, lag, TOLERANCE_MS)
    rates = []
    for width in BIN_WIDTHS:
        symbols = [quantize_vector(vector, width) for vector in vectors]
        rates.append(mean(symbols[prior] == symbols[current] for prior, current in pairs) if pairs else None)
    return {
        "lagMs": lag,
        "targets": targets,
        "matchedPairs": len(pairs),
        "fineMatchFraction": rates[0],
        "wholeMatchFraction": rates[1],
    }


def browser_results(recordings):
    results = []
    for path in sorted(recordings.glob("*.json")):
        trial = json.loads(path.read_text(encoding="utf-8"))["trace"]["trials"][0]
        if trial["outcome"] != "completed":
            continue
        trace = [
            (sample["tMs"], sample["acceleration"]) for sample in trial["samples"]
            if sample["acceleration"] is not None
        ]
        results.append({
            "handset": trial["setup"],
            "condition": trial["condition"],
            "results": [trace_metrics(trace, lag) for lag in LAGS_MS],
        })
    return sorted(results, key=lambda trial: (trial["handset"], trial["condition"] == "shaking"))


def public_results(metadata, recordings):
    traces = defaultdict(list)
    for participant, _, path in phone_trials(metadata, recordings):
        trace, reason = eligible(load_trace(path))
        if not reason and not has_long_gap(trace):
            traces[participant].append([trace_metrics(trace, lag) for lag in LAGS_MS])

    results = []
    for index, lag in enumerate(LAGS_MS):
        estimates = []
        targets = matches = 0
        for participant in sorted(traces):
            trials = [trial[index] for trial in traces[participant]]
            targets += sum(trial["targets"] for trial in trials)
            matches += sum(trial["matchedPairs"] for trial in trials)
            usable = [trial for trial in trials if trial["matchedPairs"]]
            if usable:
                estimates.append((
                    mean(trial["fineMatchFraction"] for trial in usable),
                    mean(trial["wholeMatchFraction"] for trial in usable),
                ))
        results.append({
            "lagMs": lag,
            "targets": targets,
            "matchedPairs": matches,
            "participantsWithMatches": len(estimates),
            "estimates": summarize(estimates),
        })
    return {
        "trials": sum(map(len, traces.values())),
        "participants": len(traces),
        "results": results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("browser_data", type=Path)
    parser.add_argument("shakeunlock_metadata", type=Path)
    parser.add_argument("shakeunlock_recordings", type=Path)
    args = parser.parse_args()
    if not args.browser_data.is_dir() or not args.shakeunlock_recordings.is_dir():
        parser.error("Pass the local browser recorder data and extracted ShakeUnlock directories.")

    summary = {
        "lagToleranceMs": TOLERANCE_MS,
        "binWidthsMps2": list(BIN_WIDTHS),
        "browserPilot": browser_results(args.browser_data),
        "shakeunlock": public_results(args.shakeunlock_metadata, args.shakeunlock_recordings),
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
