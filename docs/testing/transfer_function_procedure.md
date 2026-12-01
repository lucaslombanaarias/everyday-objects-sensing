# Enclosure transfer function: test procedure

How to record a session that gives the universal module's transfer function, and checks whether one transfer function stands for every enclosure the module fits into. The analysis is `scripts/transfer_function.py`; the method is in the docstring of `src/everyday_sensing/transfer.py`.

## What is measured

The same drops, recorded with the same VPU on the same floor spot, once per condition:

| Condition | What is on the floor |
|---|---|
| `bare` | The sensor alone, mounted as on 2026-10-21 (weight on top, mount `preloaded`). The reference. |
| `module` | The universal module alone. |
| `module-<enclosure>` | The module (sensor screwed into it) set snugly into that enclosure: `module-vase`, `module-plant`, `module-tray`, `module-base`, ... One condition per enclosure. |
| `bare-2` | The bare sensor again, recorded last. The null test: bare against bare should be 0 dB, and how far it is from 0 is the measurement's own error. |

The analysis gives, per third-octave band from 125 Hz to 8 kHz:

- H(module against bare): the universal transfer function.
- R(module-k against module) for every enclosure: what the enclosure adds on top of the module. Where every R is within 3 dB (or the null test's error, if larger), one transfer function stands for every enclosure in that band. Where one is not, that enclosure needs its own transfer function, which the analysis also gives (H of module-k against bare).

There is no force sensor: H is a ratio against the bare sensor, so the drop, the floor path and the VPU's own response cancel only if they are the same in every condition. Hence the rules below.

## Rules

1. **One VPU for the whole session.** Write its label in the dashboard's new **Sensor** field on every trial (for example `vpu-a`; put a piece of tape with the label on the board). Do not swap to the other VPU partway.
2. **One floor per session**, wood or tile first. Carpet is a second session: the transfer function is expected to differ by floor (on 2026-10-21 the old enclosure added about 6 dB at 125 to 160 Hz on carpet and took 11 dB away there on wood).
3. **Same sensor spot and drop points** for every condition. Tape the sensor's outline on the floor and mark the drop points at 1 m and 2 m.
4. **Same drop**: drop stand at 4 in, flat tip, the same mass. Fill in Drop height and Tip.
5. **One drop per trial**, Impacts made 1, with at least 1 s of quiet before and after the drop (10 of 18 drops on 2026-11-12 came within 1 s of the recording's start or end).
6. **10 drops per radius**, 20 per condition. On 2026-10-21, with 3 drops per radius, the per-radius values of one band spread over a median 7.4 dB on wood and 12.6 dB on carpet.
7. **A 60 s noise recording at the start of every condition**, with the package in place.

## Names

`<floor>_<condition>_<excitation>_<radius>m_<nn>`, and noise `<floor>_<condition>_<excitation>_noise_<nn>`. In the dashboard set the **ID prefix** to `<floor>_<condition>_drop4in` for each condition; the dashboard adds the radius (or `noise`) and the number.

| Trial | ID |
|---|---|
| Bare noise | `wood_bare_drop4in_noise_01` |
| Bare, 1 m, first drop | `wood_bare_drop4in_1m_01` |
| Module in the vase, 2 m, seventh drop | `wood_module-vase_drop4in_2m_07` |
| Second bare block, noise | `wood_bare-2_drop4in_noise_01` |

Lower case, no spaces, underscores only between the parts, hyphens only inside the condition. Floor first, then condition. Do not use `control` for the drop stand (2026-11-12), `base` for a noise recording (it is also an enclosure and a toilet position), or an enclosure name that does not say whether the module is in it.

## Order

| Block | ID prefix (wood) | Contents | Minutes, about |
|---|---|---|---|
| 1 | `wood_bare_drop4in` | 60 s noise, 10 drops at 1 m, 10 at 2 m | 10 |
| 2 | `wood_module_drop4in` | the same | 10 |
| 3 | `wood_module-vase_drop4in` | the same | 10 |
| 4 | `wood_module-plant_drop4in` | the same, and one block per further enclosure | 10 each |
| last | `wood_bare-2_drop4in` | the same | 10 |

Fill in Floor, Drop height, Tip, Sensor and Impacts made (1) once; the form keeps them between trials. Per block: Excitation `noise only` for the noise recording, then `drop_stand` and the Sensor radius for the drops; Mount `preloaded` for the bare blocks. Write in the Notes of each block how the module is held and the enclosure's mass.

## Analysis

```
python scripts/transfer_function.py data/controlled/raw/<date>
```

It prints H per band for every condition, the null test and every enclosure's R, and writes `transfer_function.csv` to `data/controlled/analysis/<date>/` and `transfer_function_<floor>_drop4in.png` to `data/controlled/figures/<date>/`. In the CSV, the module's `transfer` rows say per band whether one transfer function stands for every enclosure (`universal`), and each `residual` row whether that enclosure is within the tolerance.

To bring a recording made through the module back to what the bare sensor would have recorded:

```python
from everyday_sensing import transfer
centres, h = transfer.load_tf("data/controlled/analysis/<date>/transfer_function.csv",
                              "wood", "module")
fir = transfer.correction_fir(centres, h, 48000.0)
x_bare_equivalent = transfer.apply_correction(x, fir)
```

The correction stops at 12 dB of boost and cannot bring back signal that fell below the noise. For band-level features, subtract H (in dB) band by band instead.
