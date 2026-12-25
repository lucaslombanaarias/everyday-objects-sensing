# Analysis results

Run every command from the repo root. All recordings are in `data/controlled/`.

## Footstep detection

```
python scripts/step_detection_range.py
```

35 walking trials from 2026-10-21, reviewed by hand. The enclosed sensor was in the plant base, before we had the universal module. A step counts as detected if it is at least 14 dB above background.

| Floor | Sensor | 1 m | 2 m | 3 m |
|---|---|---|---|---|
| Wood | Bare and enclosed | all | all | all |
| Carpet | Bare | 30 of 30 | 29 of 30 | 24 of 29 |
| Carpet | Enclosed | 30 of 30 | 25 of 30 | 21 of 30 |

Fitting step level against distance on carpet puts 90% detection at about 2.5 m bare and 2.1 m enclosed. Treat those as estimates. We only walked at 1, 2 and 3 m, and the enclosed estimate is a little optimistic since we measured 83% at 2 m.

## Ice and water classifier

```
python scripts/toilet_ice_vs_pour.py
```

A logistic regression on 8 features of each detected event. Ice stands in for stool and water for urine.

| Training data | Test data | Correct |
|---|---|---|
| All 2026-11-04 trials, three sensor positions | 2026-11-11 trials | 99 of 99 |
| 2026-11-04 trials with one held out | The held-out trial | 209 of 212 |
| 2026-11-04 trials behind the seat only | 2026-11-11 trials | 82 of 99 |

The 2026-11-04 sensor was bare. On 2026-11-11 it was in an enclosure behind the seat, and the test set was 15 ice drops and 84 pour events. Training on all three positions made a big difference.

Ice and water were recorded in separate trials, so a drop during a pour is untested.

The trained model is in [models/toilet_ice_vs_pour.json](../../models/toilet_ice_vs_pour.json). If you change the features, tags or trials, rerun the script and commit the new file. `tests/test_toilet_model.py` fails if they don't match.

![Ice drops against a water pour](../figures/poster_toilet_model.png)

## Enclosure transfer function

```
python scripts/transfer_function.py data/controlled/raw/<date>
```

This compares each setup to the bare sensor under the same drops, in third-octave bands from 125 Hz to 8 kHz. The method is in `everyday_sensing.transfer`:

1. Take the spectrum of each impact over about 50 ms, which ends before the drop stand bounces.
2. Subtract the background noise and skip any band less than 10 dB above it.
3. Average the difference from the bare sensor over all distances. Resampling the drops gives the 95% intervals.

`transfer.correction_fir` turns the result into a filter that undoes the enclosure's effect, with boost capped at 12 dB.

### Universal module, 2026-11-30

A mass of about 1 kg dropped by hand from 4 in, 5 drops each at 1, 2 and 3 m. The bare sensor was taped down and the module rested on the floor.

| Floor | Module vs bare | Vase vs module | Plant base vs module |
|---|---|---|---|
| Wood | Within 3 dB up to 630 Hz. +15 to +19 dB at 1.6 to 2 kHz. -12 dB at 4 kHz | +15 dB at 200 to 250 Hz. -9 to -16 dB from 800 Hz | Within 3 dB at 160 Hz and 250 to 400 Hz. -10 to -15 dB from 800 Hz |
| Carpet | Within 3 dB up to 315 Hz. -4 to -12 dB from 400 Hz to 3 kHz | +16 to +19 dB from 125 to 500 Hz. -7 to -12 dB from 2 kHz | +5 to +10 dB from 125 to 630 Hz. Within 3 dB from 2 kHz |

One correction can't cover both enclosures. Each one needs its own for each floor. The vase boosts 200 to 250 Hz on both floors, so that boost comes from the vase.

Results at a single distance vary by a median of 5 to 10 dB per band. Values are in `data/controlled/analysis/2026-11-30/transfer_function.csv`.

### Earlier enclosures

| Date | Test | Enclosure vs bare |
|---|---|---|
| 2026-10-21 | Wood, 4 in drops | -11 to -13 dB at 125 to 160 Hz. -14 to -16 dB at 1 to 1.3 kHz. +4 to +10 dB from 2.5 kHz |
| 2026-10-21 | Carpet, 4 in drops | +5 to +6 dB at 125 to 160 Hz. -10 dB at 630 Hz. +3 to +9 dB from 2.5 kHz, with wide intervals |
| 2026-10-18 | Tile, stomps | -11 to -18 dB up to 400 Hz. +12 to +16 dB at 1 to 1.6 kHz |

On wood, walking trials match the drops within 0.9 dB (median, 500 Hz to 5 kHz). On carpet they differ by 10 to 21 dB from 500 Hz to 1.6 kHz, so walking doesn't confirm the carpet drops.

These sessions had only 3 drops per distance and the results were noisy. The procedure now asks for 10.

![Transfer function of the 2026-10-21 enclosure on wood](../../data/controlled/figures/2026-10-21/transfer_function_wood_drop4in.png)

## Drop stand bounce

```
python scripts/drop_bounce.py
```

The time to the first bounce gives how springy the floor is. With the bare sensor, the median coefficient of restitution is 0.25 on carpet and 0.40 on wood.

On wood it was 0.50 in the enclosed block (Mann-Whitney p = 0.005). The sensor can't affect the bounce from 1 to 3 m away, so the drops themselves differed a little between the two blocks. Some of the wood difference may come from that.

## Decimation filter

We record at 48 kHz and reduce it to 1,500 Hz with a linear-phase FIR filter. It passes up to 500 Hz with at most 0.1 dB of ripple and cuts at least 96 dB from 750 Hz. The shaded band is the sensor's resonance at 4 to 5 kHz.

![Decimation filter magnitude response](../figures/filter_response.png)

Without the filter, a 4.2 kHz tone shows up as a false 300 Hz signal.

![Aliasing of a 4.2 kHz tone with and without the filter](../figures/aliasing_demo.png)

## Poster figures

`python scripts/plot_poster_figures.py` makes the figures for the [trade show poster](../poster/ME470_Trade_Show_Poster.pptx).
