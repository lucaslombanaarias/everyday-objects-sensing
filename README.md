# everyday-objects-sensing

AI Design Catalog prototype (live site): https://lucaslombanaarias.github.io/everyday-objects-sensing/

## Open the dashboard

The dashboard is the app that shows the sensor live and records trials. It runs on the laptop, not on a website.

1. Plug the sensor board into the laptop's USB port.
2. Open the `everyday-objects-sensing` folder and double-click **`dashboard.bat`**.
3. Wait up to a minute for the window to appear. It finds the board by itself.

If it does not start, the black window stays open and says why. First time on this laptop? Follow [Setting up a new laptop](#setting-up-a-new-laptop) once first.

## Setting up a new laptop

To record with the PCM dashboard on a Windows laptop that has never run this repo. The board keeps its firmware, so the Arduino IDE is only needed to reflash it.

1. Install Python 3.14 or newer (the package requires it) and Git, then close PowerShell and open a new window so both are on the PATH:

   ```
   winget install Python.Python.3.14
   winget install Git.Git
   ```

   With the python.org installer instead, tick "Add python.exe to PATH" on its first screen. If `python` then opens the Microsoft Store, Python is not on the PATH yet: open a new window, or use `py` in place of `python`.

2. Clone the repo:

   ```
   git clone https://github.com/lucaslombanaarias/everyday-objects-sensing.git
   cd everyday-objects-sensing
   ```

3. Plug in the board and double-click `dashboard.bat` in the repo folder. The first time, it installs the requirements (`python -m pip install -r requirements.txt`, into a `.venv` there if one exists, else into that Python). It then finds the board by itself: the "USB Serial Device" with `VID:PID=303A:1001`, never the other ports (often Bluetooth). For a desktop shortcut, right-click `dashboard.bat` > Show more options > Send to > Desktop (create shortcut).

   The window can take half a minute to appear: on a slower laptop, importing `scipy.signal` alone takes about 30 s, and 2.5 minutes the first time after installing. From a terminal, `python tools/dashboard/vpu_pcm_dashboard.py` does the same; add `--port COM5` for a given port, or `--port SIM` to run without a board.

To share that laptop's trials (the Share button in the dashboard's Recordings tab, or `python scripts/share_trials.py`; see [the dashboard README](tools/dashboard/README.md)), git needs a name and email once, and the first push asks you to sign in to GitHub:

```
git config --global user.name "<name>"
git config --global user.email "<email>"
```

## everyday_sensing (Python package): Development

These instructions are only for the `everyday_sensing` Python package in `src/everyday_sensing/`, not the rest of the repository.

Install (from the repo root, ideally in a virtual environment):

```
pip install -r requirements.txt
```

Run lint and tests:

```
ruff check .
pytest -q
```

Regenerate the decimation filter report in `results/decimation_filter/`:

```
python -m everyday_sensing.filter_report
```

Regenerate the slide figures in `docs/figures/`:

```
python scripts/plot_filter_figures.py
```

and the floor test slide figures (bare against enclosed):

```
python scripts/plot_floor_slides.py
```

## Wavelet transform (MATLAB)

`matlab/wavelet/` has the Morlet wavelet transform code from Prof. Vakakis's lab, with an example. See [its README](matlab/wavelet/README.md) for how to run it on a trial and compare two floors.

## Recording data

For floor tests (drops, stomps, steps and walking at set distances, on different floors and mounts), follow the [floor test procedure](docs/testing/floor_procedure.md). For the universal module's transfer function, follow the [transfer function procedure](docs/testing/transfer_function_procedure.md).

Flash `firmware/vpu_pcm_stream` to the XIAO ESP32-C6 (see [its README](firmware/vpu_pcm_stream/README.md)), close the Arduino Serial Monitor and any dashboard, then record one trial per command from the repo root:

```
python -m acquisition.record --port COM3 --trial-id <id> --duration <s> --excitation-type ball_drop --impacts 1 --mount-method putty_wax --excitation-point P1 --distance-m <m> --drop-height-cm <cm> --tip <tip> --floor-material <material> --baseline-noise-id <noise trial> --operator <initials> --fw-commit <commit>
```

Ambient baseline with no excitation:

```
python -m acquisition.record --port COM3 --trial-id d1_noise_01 --duration 30 --noise-only --mount-method tape
```

The recorder refuses to start (before opening the port) unless the trial has:

- `--mount-method`: `tape`, `putty_wax`, `loose` or `preloaded`, on every trial.
- `--excitation-type`: `drop_stand`, `ball_drop`, `single_step`, `double_step`, `walking`, `stomp`, `ice_drop` (ice cubes dropped into a toilet bowl) or `water_pour` (water poured into a toilet bowl, the stream trials), unless `--noise-only`.
- `--impacts`: the number of impacts made, 1 or more, unless `--noise-only` (noise-only trials record 0) or `water_pour` (a pour is not a number of impacts; impacts made stays null).

Optional: `--excitation-point` (the fixed impact point ID on this floor), `--distance-m` (the sensor radius, impact point to sensor center), `--drop-height-cm` and `--tip`, `--floor-material`, and `--baseline-noise-id` (the noise-only trial recorded as this block's baseline). Sidecars written before these fields existed still load: missing fields read as null, and old values such as excitation `footsteps` are kept as they are.

Each trial writes three files to `data/raw/<date>/` (not committed):

- `<trial-id>.csv`: `sample_index` (device counter, so lost samples show as jumps), `host_time_s` (arrival time of the sample's frame), `counts` (int16 PCM; PDM full scale is +-32768).
- `<trial-id>.json`: all metadata flags, the repo and firmware commits, and the sanity checks. `start_time` is the host time of the first sample, to the millisecond (`meta_version` 2; earlier sidecars have it to the second, taken when recording started).
- `<trial-id>.mat`: the same signal, `fs_hz`, and `meta` and `checks` structs for MATLAB.

The checks are printed after every trial: CRC errors, counter gaps and missing samples, device DMA overflows, clipped samples, and the sample rate measured against the host clock. The command exits non-zero if any of them fail. `python -m acquisition.record --help` lists all metadata flags.

The PCM dashboard (`tools/dashboard/vpu_pcm_dashboard.py`, see [its README](tools/dashboard/README.md)) does the same from a form, and analyzes each trial as soon as it is stopped.

To analyze a day of trials from the command line:

```
python -m everyday_sensing.impacts data/raw/<date>
```

### Detection criterion (det-v1)

An event is a local maximum of the RMS over a 5 ms detection window of the signal high-passed at 100 Hz (4th-order Butterworth, causal), evaluated 1000 times per second, that is at least 14 dB above the noise baseline; of peaks closer together than 0.25 s only the highest is kept. The baseline is the median detection level of the latest noise-only trial recorded at or before the trial (skipping its first 1 s), or the quietest 2 s of the trial if there is none. These values are frozen in `everyday_sensing.impacts.DETECTION` as version `det-v1`. The 50 ms levels in 100 to 500 Hz, 500 to 2000 Hz and 2 to 8 kHz are reported per event as features only and are not used for detection.

### Outputs

The analysis never writes into `data/raw/`. It writes to `data/analysis/<date>/` (not committed):

- `impacts_counts.csv`: one row per trial with impacts made, found, the difference, the number of edge events, and how many events carry each tag. Noise-only trials are included with 0 made: every event found in them is a false alarm (measured against the trial's own baseline, which is what det-v1 gives for a noise-only trial), and `false_alarms_per_min` is their rate. On the 10/14 noise trials this is 1.3 to 2.0 per minute.
- `events_<trial>.csv`, for every trial including noise-only ones: one row per event: `event`, `t_s` (seconds from the first sample; it falls 1 ms after the start of the 5 ms window at the peak), `timestamp` (start time plus `t_s`), `peak_db` (above the baseline), `flag` (`edge` if within 1.0 s of the start or end of the recording; flagged, never dropped), and `annotation` (`unreviewed` until tagged `true_impact`, `walk_in_out`, `other_noise` or `unknown`). Re-analysis keeps the tags of events at the same time.
- `<trial>.analysis.json`: the detection config and version, the baseline used, made against found, and the events.
- `impacts_trials.csv` (one row per event with its feature levels) and `impacts_summary.csv` (per excitation and distance).

Every CSV row carries `detection_version` and `detection_config`. `--baseline <trial-id>` measures every trial against one noise-only trial, and `--threshold-db` changes the threshold; such runs are labeled as modified and go to a subfolder (for example `threshold_16dB/`), so they never overwrite the det-v1 outputs or their tags.

## Decimation filter figures

Recordings are captured at 48 kHz and decimated by 32 to 1,500 Hz through a linear-phase Kaiser FIR (passband edge 500 Hz, ripple <= 0.1 dB, attenuation >= 96 dB from 750 Hz). All numbers on the figures are computed from the designed taps.

Magnitude response of the filter against the spec, with the sensor's datasheet resonance band (4 to 5 kHz) shaded:

![Decimation filter magnitude response](docs/figures/filter_response.png)

A synthetic 4.2 kHz tone decimated naively (top) folds to 300 Hz, inside the kept band; through the filter and `decimate()` (bottom) it is suppressed:

![Aliasing of a 4.2 kHz tone with and without the filter](docs/figures/aliasing_demo.png)

## Enclosure transfer function

What a sensor package (the universal module, the module inside an enclosure, or an older pocket enclosure) does to the signal, per third-octave band from 125 Hz to 8 kHz, against the bare sensor under the same drops: `scripts/transfer_function.py`, with the method in `everyday_sensing.transfer`. How to record a session for it, and how to name the trials, is in the [transfer function procedure](docs/testing/transfer_function_procedure.md).

```
python scripts/transfer_function.py data/controlled/raw/<date>
```

- **Window.** Each impact's spectrum comes from a window flat from 2 ms before the onset, decaying to exp(-3) at 50 ms: the response window of impact testing. It ends before the drop stand's first bounce (51 ms at the earliest, `drop_bounce.py`). `compare_conditions.py` uses a 100 ms Hann window starting 10 ms before the detection peak, which puts the onset at a weight of about 0.1.
- **H.** Per radius, the mean band energy of the condition over the bare sensor's, each less its own noise (the same window over the quiet parts of its trials), in dB; then the mean over radii. Bands where either condition is under 10 dB above its noise are left out. 95% intervals by resampling the drops.
- **Universal or not.** With a `module` block and `module-<enclosure>` blocks, each enclosure is also compared with the module alone. Where every enclosure is within 3 dB of the module (or the bare-against-bare null test's error, if larger), one transfer function stands for all of them.
- **Correction.** `transfer.correction_fir` and `transfer.apply_correction` turn H into a linear-phase FIR that brings a recording through the package back to what the bare sensor would have recorded, with the boost capped at 12 dB.

**2026-11-30, the universal module** (`data/controlled/raw/2026-11-30`; module resting on the floor, bare sensor taped, a mass of about 1 kg dropped by hand from 4 in, 5 drops per recording at 1, 2 and 3 m, 15 drops per condition; no bare-2 block, so the tolerance is the 3 dB default):

| Floor | Module against bare | Vase against module | Plant base against module | One transfer function for both? |
|---|---|---|---|---|
| Wood | within 3 dB up to 630 Hz; +15 to +19 dB at 1.6 to 2 kHz; -12 dB at 4 kHz | +15 dB at 200 to 250 Hz; -9 to -16 dB from 800 Hz | within 3 dB at 160 Hz and 250 to 400 Hz; -10 to -15 dB from 800 Hz | no band |
| Carpet | within 3 dB up to 315 Hz; -4 to -12 dB from 400 Hz to 3 kHz | +16 to +19 dB from 125 to 500 Hz; -7 to -12 dB from 2 kHz | +5 to +10 dB from 125 to 630 Hz; within 3 dB from 2 kHz | 1 kHz only |

So one transfer function does not stand for both enclosures: each enclosure adds its own filter on top of the module, and the per-enclosure, per-floor transfer functions (`transfer` rows in `analysis/2026-11-30/transfer_function.csv`) are what to correct with. The vase's boost at 200 to 250 Hz appears on both floors (+15 dB on wood, +18 to +19 dB on carpet, against the module), so it belongs to the vase, not the floor. One band's per-radius values spread over a median 5 to 10 dB. Figures: `figures/2026-11-30/transfer_function_<floor>_drop4in.png`.

On the earlier bare-against-enclosed sessions (an older pocket enclosure, not the module) it gives:

| Session | Floor, excitation | H of the enclosure against bare |
|---|---|---|
| 2026-10-21 | wood, 4 in drops (9 against 10) | -11 to -13 dB at 125 to 160 Hz, -14 to -16 dB at 1 to 1.3 kHz, +4 to +10 dB from 2.5 kHz |
| 2026-10-21 | carpet, 4 in drops (9 against 9) | +5 to +6 dB at 125 to 160 Hz, -10 dB at 630 Hz, +3 to +9 dB from 2.5 kHz with wide intervals |
| 2026-10-18 | tile, stomps (55 against 60) | -11 to -18 dB up to 400 Hz, +12 to +16 dB at 1 to 1.6 kHz |

On wood the walking trials give the same H as the drops within 0.9 dB (median over the bands from 500 Hz to 5 kHz, 2.0 dB at most), so the wood result is the enclosure and not the change in the drop stand's bounce between the two blocks that `drop_bounce.py` found. On carpet the walks and the drops differ by 10 to 21 dB from 500 Hz to 1.6 kHz, where the enclosed walks' intervals are up to 37 dB wide, so the carpet drops are not checked this way. With 3 drops per radius, one band's per-radius values spread over a median 7.4 dB on wood and 12.6 dB on carpet, so the procedure asks for 10 per radius. The three rows differ so much in shape that a pocket enclosure's transfer function is specific to its floor and setup, which is what the universal module is meant to fix. The tile row is stomps and a vase base enclosure; which enclosure was used on 2026-10-21 is not in its records.

![Transfer function of the 2026-10-21 enclosure against the bare sensor, wood, 4 in drops](data/controlled/figures/2026-10-21/transfer_function_wood_drop4in.png)

## Course reports and presentations

The ME 470 reports (proposal, mid-semester status, final), the instructors' feedback on them, the three graded presentations, and the weekly progress slides are in [docs/reports](docs/reports/README.md), [docs/presentations](docs/presentations/), and [docs/weekly-progress](docs/weekly-progress/).

## Trade show poster analysis (2026-11-17)

The poster as printed is [docs/poster/ME470_Trade_Show_Poster.pptx](docs/poster/ME470_Trade_Show_Poster.pptx) (32 x 40 in).

Three analyses made for the poster from trials already in `data/controlled/`, and the poster's figures. Each script prints the numbers it finds; its docstring gives the method and what the result does not show.

```
python scripts/step_detection_range.py
python scripts/toilet_ice_vs_pour.py
python scripts/drop_bounce.py
python scripts/plot_poster_figures.py
```

- **How far away a step is detected** (`step_detection_range.py`, the 35 hand-reviewed walking trials of 2026-10-21). Steps at or above the det-v1 threshold: on wood every step at 1, 2 and 3 m, bare and enclosed; on carpet, bare 30 of 30, 29 of 30 and 24 of 29, enclosed 30 of 30, 25 of 30 and 21 of 30. A fit of step level against log distance puts the distance for 90% of steps on carpet at about 2.5 m bare and 2.1 m enclosed. Only 1, 2 and 3 m were walked, so those two distances are estimates between measured points, and the enclosed one sits above what was measured at 2 m (83%).
- **Ice drop against water pour** (`toilet_ice_vs_pour.py`, with `everyday_sensing.event_classifier`). A logistic regression on 8 features of each det-v1 event, trained on the 2026-11-04 trials (bare sensor, three positions), labels 99 of 99 events of the 2026-11-11 trials (sensor enclosed behind the seat, mounted loose; 15 ice drops and 84 pour events). With each 2026-11-04 trial held out in turn it labels 209 of 212. Trained on the 2026-11-04 behind-seat trials alone it labels 82 of 99, so training across positions matters. The script writes the model trained on all of 2026-11-04 to [models/toilet_ice_vs_pour.json](models/toilet_ice_vs_pour.json) (the 8 features, each one's mean, scale and coefficient, and the intercept); `tests/test_toilet_model.py` refits it from the trials and fails while the file differs, so after a change to the features, the fit, the tags or the trials, run the script again and commit the file. The drops are the events tagged `true_impact`, 5 per ice trial. Ice and water were recorded in separate trials, so a drop during a pour is not tested.
- **Bounce of the drop stand** (`drop_bounce.py`, the 4 in drops of 2026-10-21). The time from the impact to the first bounce gives the restitution of the floor: a median of 0.25 on carpet and 0.40 on wood with the bare sensor. On wood it is 0.40 in the bare block and 0.50 in the enclosed block (Mann-Whitney p = 0.005). The sensor is 1 to 3 m from the drop and cannot change the bounce, so the excitation differed between those two blocks, and a bare-against-enclosed difference on wood is not the enclosure alone.

`plot_poster_figures.py` writes the five figures to `docs/figures/poster_*.png`, sized and lettered for a 32 x 40 in print. The ice-against-pour figure:

![Ice drops against a water pour: the signal, each event, and the test on a new session](docs/figures/poster_toilet_model.png)
