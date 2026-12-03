# ShakeUnlock secondary analysis

This analysis measures how quantization changes the observed variation and repeat frequency of phone accelerometer readings during shaking. It uses existing Android recordings from the [u’smile ShakeUnlock database](https://usmile.at/downloads). Please credit [Findling et al.](https://doi.org/10.1109/TMC.2016.2582489) when using the data. The analysis uses the phone recordings only and excludes watch recordings.

## Reproduce the results

1. Download the [original acceleration metadata](https://usmile.at/datasets-authentication/shake-db/2014_usmile_shake_unlock/metadata_acceleration.csv) and [time-series archive](https://usmile.at/datasets-authentication/shake-db/2014_usmile_shake_unlock/usmile_shakeunlock2014_acceleration.7z) from u’smile. Extract the archive into a recordings directory. The raw recordings stay at the source.
2. With Python 3.11 or newer, run the following command from the repository root. The script prints the aggregate JSON to standard output.

```console
python research/analyze_shakeunlock.py path/to/metadata_acceleration.csv path/to/recordings
```

The published source files used for [the included results](shakeunlock_summary.json) had these SHA-256 digests.

| File | SHA-256 |
| --- | --- |
| `metadata_acceleration.csv` | `9dcf5a3bb236eb45a6322eab64dc159436f8c180c786d900c4e0ca9a75c67001` |
| `usmile_shakeunlock2014_acceleration.7z` | `47a6fe4299ad30ded9206738035d9c8e3641da616add32dd06cb9f07fe058ee0` |

## How to read the output

- The primary window starts at the first recorded timestamp and ends before 10,000 ms. It requires at least 9,500 ms of coverage, no backward timestamp jumps in the recording, and no gaps over 250 ms inside the window.
- Each axis uses nearest-grid rounding with ties toward positive infinity, matching the prototype’s whole-unit rounding rule. The 0.1 and 1.0 m/s² grids are applied to the same samples. The finer grid is an analytical comparison.
- The previous-vector match fraction is the share of adjacent rows with equal quantized triples when their timestamp gap is positive and at most 250 ms. Distinct-vector counts include all rows in the selected window.
- Trial metrics are averaged within participants, then participants are weighted equally. Intervals use a paired percentile bootstrap of participants with 10,000 resamples. The sensitivity checks trim one second from each end or retain recordings with long gaps while continuing to omit pairs that cross those gaps.

These are exploratory estimates for one historical shaking corpus. The two-phone browser pilot below adds a first within-handset comparison of rest and shaking. The follow-up study needs repeated trials and matched native and browser recordings. Use the same quantization and time-lag rules for both access paths, log dropped trials, and freeze the main outcome before examining new data.

## Local two-phone browser pilot

The local recorder uses the existing proof-of-concept page. It provides an HTTP certificate setup page and a separate HTTPS recorder. Both listen on one private IPv4 address and accept connections from the selected subnet. The certificate setup page carries only the public CA certificate. Keep the study link on the local network and share it with the devices taking part.

With Python 3.11 or newer and `cryptography>=42` installed, run the recorder from the repository root. Replace the sample address and subnet with the recorder computer’s LAN settings. Choose a writable state directory outside the Git checkout.

```console
python research/serve_motion_study.py --address 192.168.1.81 --lan 192.168.1.0/24 --state-dir ../motion-study
```

1. On each phone, open the HTTP setup URL printed by the server. Compare the certificate fingerprint with the one printed on the recorder. On iOS, install the downloaded profile and enable full trust in **Settings → General → About → Certificate Trust Settings**. On Android, install the download as a **CA certificate** in Settings. [Apple certificate trust instructions](https://support.apple.com/en-us/102390)
2. Open the full HTTPS study URL on both phones. Allow motion access. Enter a different device and browser label on each phone and keep each phone’s label and tab for all its trials.
3. Use a stationary and a shaking trial on each phone. Set the phone face up on a stable surface for stationary. For shaking, hold still during setup and move the phone gently once recording starts. Balance the starting order across the two devices when practical. Wait for save confirmation on each phone.

The recorder writes one JSON file per attempt under `data/` in its state directory. Each record includes the session, trial ID, condition, outcome, and relative callback times for complete recordings. Canceled or interrupted attempts carry metadata only. If a browser cannot send a trial, retry or download the JSON from the same tab before closing it. Remove the study CA certificate or profile from the phones after the study.

```console
python research/summarize_motion_study.py ../motion-study/data
python research/summarize_motion_study.py ../motion-study/data --paper
```

The summary lists attempts, sensor availability, callback spacing, and qualifying stationary and shaking pairs within the same tab session. The acceleration comparison uses the public-data quantization and previous-vector diagnostic. It also reports the central eight seconds as a check on the beginning and end of the gesture.

[The aggregate pilot results](browser_pilot_summary.json) generated with `--paper` cover four browser trials recorded on 3 December 2026 on a Pixel 9a and an iPhone 17 Pro Max. The manifest includes per-trial results and omits the session IDs, trial IDs, and exact receipt times. The source traces stay in the local recorder. The manuscript reports these as one stationary and one shaking trial per handset. The data support a descriptive comparison of those four traces.

## Fixed-lag sensitivity analysis

The [fixed-lag summary](lag_sensitivity_summary.json) covers the four local browser trials and the 232 ShakeUnlock trials that pass the primary inclusion criteria. To regenerate it, provide the browser recorder directory and the original ShakeUnlock inputs.

```console
python research/analyze_lag_sensitivity.py ../motion-study/data path/to/metadata_acceleration.csv path/to/recordings
```

For each retained callback, the analyzer looks for the nearest earlier vector to the target time at lags of 20, 50, 100, or 200 ms. It accepts a pair within ±5 ms. Ties favor the earlier timestamp. If several rows share that timestamp, it uses the latest eligible row at that time. The 0.1 and 1.0 m/s² grids use identical pairs. The output reports the number of eligible targets and matched pairs alongside the match rates, so coverage is visible. ShakeUnlock comparisons use participant-weighted means and paired participant-bootstrap intervals. The browser pilot reports rates separately for each recorded trace.
