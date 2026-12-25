# Recording and analysis reference

Run every command from the repo root. Most people should use the [dashboard](../../tools/dashboard/README.md), which records the same data from a form. For how to run a test, see the [floor](floor_procedure.md) and [transfer function](transfer_function_procedure.md) procedures.

## Recording from the command line

Flash [`firmware/vpu_pcm_stream`](../../firmware/vpu_pcm_stream/README.md) to the XIAO ESP32-C6. Close the Arduino Serial Monitor and the dashboard, then run one command per trial:

```
python -m acquisition.record --port COM3 --trial-id <id> --duration <s> --excitation-type ball_drop --impacts 1 --mount-method putty_wax --distance-m <m> --floor-material <material>
```

Background noise only:

```
python -m acquisition.record --port COM3 --trial-id d1_noise_01 --duration 30 --noise-only --mount-method tape
```

| Flag | Required | Values |
|---|---|---|
| `--mount-method` | Always | `tape`, `putty_wax`, `loose`, `preloaded` |
| `--excitation-type` | Unless `--noise-only` | `drop_stand`, `ball_drop`, `single_step`, `double_step`, `walking`, `stomp`, `ice_drop`, `water_pour` |
| `--impacts` | Unless `--noise-only` or `water_pour` | Number of impacts made, 1 or more |
| `--distance-m` | No | Distance from the impact to the sensor |
| `--excitation-point` | No | ID of the impact point on the floor |
| `--drop-height-cm`, `--tip` | No | Drop stand settings |
| `--floor-material` | No | Floor type |
| `--baseline-noise-id` | No | Noise trial to use as the baseline |

`--help` lists the rest.

## Files from each trial

Saved to `data/raw/<date>/`, which is not committed.

| File | Contents |
|---|---|
| `<trial-id>.csv` | Sample index, arrival time, and 16-bit signal. Lost samples show up as jumps in the index |
| `<trial-id>.json` | Settings, firmware and repo versions, and check results |
| `<trial-id>.mat` | The same signal and settings for MATLAB |

After each trial the recorder checks for corrupted data, missing samples, overflows, clipping and a wrong sample rate. The command exits with an error if any check fails.

## Event detection

```
python -m everyday_sensing.impacts data/raw/<date>
```

These settings are saved in the code as `det-v1`:

1. High-pass the signal at 100 Hz (4th-order Butterworth).
2. Take the RMS over 5 ms windows, 1,000 times per second.
3. Count a peak as an event if it is at least 14 dB above background.
4. If peaks are less than 0.25 s apart, keep the highest.

Background is the median level of the latest noise-only trial recorded at or before the trial. If there isn't one, it is the quietest 2 s of the trial.

On the 10/14 noise trials this gave 1.3 to 2.0 false alarms per minute.

## Analysis files

Saved to `data/analysis/<date>/`, which is not committed.

| File | Contents |
|---|---|
| `impacts_counts.csv` | Impacts made and found for each trial, plus false alarms per minute |
| `events_<trial>.csv` | Time, level and tag of each event |
| `<trial>.analysis.json` | Settings, baseline and events |
| `impacts_trials.csv` | Every event with its levels in three frequency bands |
| `impacts_summary.csv` | Summary by excitation and distance |

Events start as `unreviewed`. You can tag them `true_impact`, `walk_in_out`, `other_noise` or `unknown`, and rerunning the analysis keeps the tags. Events within 1 s of the start or end are flagged `edge` but still counted.

`--baseline <trial-id>` and `--threshold-db` change the settings. Those runs save to their own subfolder and don't overwrite the `det-v1` results.

## Sharing trials from a new laptop

Set your name and email once. The first push asks you to sign in to GitHub.

```
git config --global user.name "<name>"
git config --global user.email "<email>"
```

## Regenerating figures

```
python -m everyday_sensing.filter_report
python scripts/plot_filter_figures.py
python scripts/plot_floor_slides.py
```

The first writes to `results/decimation_filter/`. The other two write to `docs/figures/`.
