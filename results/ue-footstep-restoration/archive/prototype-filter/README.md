# Universal enclosure footstep filter

## Use the filter

The prototype is for the November 30 universal enclosure alone and nominal 48 kHz single-channel VPU recordings. It includes a low-pass and separate wood and carpet equalizers. Use combined on wood as the candidate and lowpass on carpet as the baseline supported by these tests. Keep the original recording for downstream comparisons.

Install NumPy and SciPy in your Python environment. From the extracted folder:

```powershell
python footstep_filter.py path/to/ue.mat path/to/ue_filtered.mat --floor wood --method combined
python footstep_filter.py path/to/ue.mat path/to/ue_filtered.mat --floor carpet --method lowpass
```

The output keeps the original sample count and sample rate and stores filtered counts as floating point. The centered 4,097-tap FIR is for offline analysis. It uses reflective padding at file boundaries. A causal implementation of these coefficients has about 42.7 ms of group delay at 48 kHz.

## Design and verification

- The low-pass is essentially flat through 200 Hz and rolls off toward 350 Hz. Its measured gain is −0.03 dB at 200 Hz and −48.5 dB at 350 Hz. It leaves content below 100 Hz in place. The EQ is only informed by the 125, 158, and 198 Hz measurements.
- At each EQ band, both training distances must agree in the sign of the UE/bare response. The inverse uses half the average dB magnitude, capped at ±3 dB. The continuous correction is tapered to unity outside the measured neighborhood. The full-data design yields about +1.1 dB at 125 Hz on wood and −0.7 dB near 200 Hz on carpet after FIR approximation.
- The validation script checks tap symmetry, verifies centered impulse alignment and tests the passband, stopband and EQ bounds. The held-out recordings also show suppression of 1–8 kHz energy after filtering. Those measured rejections depend on the analysis window and should not be taken as specifications for a hardware system.
- The full-data coefficients are supplied for future use. To estimate out-of-sample performance within this session, each validation fold builds the EQ from two distances and evaluates the third on the same floor. Three folds per floor cover 60 hand drops in 12 separate recordings. Each fold uses the bare sensor with the same low-pass as its reference so the match is evaluated against the desired band-limited signal.
- No matching bare and UE walking trials or classifier results are available for this session. This verifies controlled-impact performance on the same test day. It leaves generalization to real footsteps, other mounting locations or decorative covers open.

## Held-out metrics

Mean absolute errors in dB. Each value averages the three held-out distances. Band energies use onset-aligned 245 ms windows and powers averaged over five drops per condition. The three-band score uses the 125, 158, and 198 Hz one-third-octave bands. The spectrogram score uses the 100–200 Hz region from −20 to +120 ms, in bins within 20 dB of the bare reference peak in that region.

| Floor | Metric | Low-pass | Low-pass + EQ |
|---|---|---:|---:|
| Wood | 100–200 Hz total energy | 2.41 | 1.60 |
| Wood | Three-band energy | 3.10 | 2.66 |
| Wood | Spectrogram | 3.70 | 3.45 |
| Carpet | 100–200 Hz total energy | 1.24 | 1.63 |
| Carpet | Three-band energy | 1.26 | 1.28 |
| Carpet | Spectrogram | 2.74 | 2.71 |

## Reproduce the validation

Install Matplotlib in addition to NumPy and SciPy. Use the project repository at commit 4f3696b or later with the same November 30 data, event CSVs and analysis code.

```powershell
python validate_footstep_filter.py path/to/everyday-objects-sensing path/to/output
```

The package contains the filter implementation, fit coefficients, validation metrics and three figures. The spectra show every held-out distance. The spectrograms show the 1 m held-out folds, fixed in advance for both floors. Within each floor, all conditions share the same dB reference.
