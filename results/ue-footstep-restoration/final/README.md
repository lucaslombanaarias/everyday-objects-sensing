# Universal enclosure footstep restoration

The module-alone profile for wood reduced error against the bare-sensor spectrum at all three held-out distances. The carpet profile preserves the 100–200 Hz band and attenuates higher frequencies. Carpet testing gave no convincing improvement in 100–200 Hz similarity from either low-pass or equalization.

## Apply the filter

Install NumPy and SciPy. Extract the archive and run from its top-level directory, replacing the input and output filenames. The converter expects the nominal 48 kHz, single-channel VPU MAT format with `counts` and `fs_hz`. Use the profile for the floor under the module alone.

```powershell
python restore_ue.py enclosed.mat wood_corrected.mat --floor wood
python restore_ue.py enclosed.mat carpet_filtered.mat --floor carpet
```

The symmetric 4,097-tap FIR uses centered offline convolution with reflective padding, preserves sample count and recording time indexing, and writes floating-point counts to a new file. Interpretation near the first or last 43 ms can depend on boundary padding. The corresponding causal FIR has a 42.7 ms group delay at 48 kHz. The low-pass is essentially flat through 200 Hz and rolls off toward 350 Hz. High-frequency rejection deliberately makes the output band-limited.

## Held-out results

All values are errors in dB against the **raw bare-sensor reference**. The table gives the mean across three held-out distances, weighting each distance equally.

| Module alone | Metric | Raw enclosure | Low-pass | Previous filter | Selected filter |
|---|---|---:|---:|---:|---:|
| Wood | Walking-weighted spectral error | 2.91 | 2.91 | 2.49 | **2.26** |
| Wood | Absolute total 100–200 Hz energy error | 2.41 | 2.41 | 1.60 | **0.96** |
| Wood | Active 100–200 Hz spectrogram error | 3.71 | 3.72 | 3.46 | **3.29** |
| Carpet | Walking-weighted spectral error | 1.87 | 1.87 | 1.87 | 1.87 |
| Carpet | Absolute total 100–200 Hz energy error | 1.24 | 1.24 | 1.24 | 1.24 |
| Carpet | Active 100–200 Hz spectrogram error | 2.74 | 2.74 | 2.74 | 2.74 |

On wood the selected procedure reduced the primary error by 22%, compared with the raw enclosure, and by 9% compared with the previous mild EQ. The equal-weight spectral error also fell on average from 3.24 to 3.02 dB, although it increased from 3.31 to 4.03 dB at 2 m. This means the improvement depends in part on which frequencies matter for the application. The spectrogram error improved at all three wood distances. The mean 100–200 Hz band energy error fell by 60%.

Carpet at 3 m retained about 2.68 dB of band-energy deficit. The low-pass on either floor suppresses kilohertz content, including content that was also present in the bare reference. Use the carpet profile when the goal includes suppressing off-band energy. For 100–200 Hz matching alone, the raw carpet signal performed about as well.

The cover comparison tests separately fitted filters for the honeycomb vase and potted plant base. The carpet vase improved from 16.25 to 10.77 dB of spectral error and remained far from bare. The plant base worsened on both floors under the tested selection procedure. The supplied deployment profiles are for the module alone.

## Data and method

- **Actual footsteps, October 21.** The independently recorded bare-sensor walking trials supply the frequency weights. The analysis uses 169 reviewed footsteps across 17 recordings on wood and carpet at 1, 2, and 3 m. It excludes the inconclusive wood 3 m recording. Each step contributes its relative 100–200 Hz spectral shape. The method averages steps within recording, then recordings within distance, then distances within floor. The final weights are half measured and half uniform so that quieter frequencies still count.
- **Final universal enclosure, November 30.** The test contains 120 hand-dropped impacts across 24 recordings, covering bare, module alone, vase, and plant base on both floors at three distances. The module-alone comparison uses 60 of those impacts across 12 recordings. Select the five strongest detector events at least 0.6 s apart, refine onset, and average the powers of 245 ms windows spanning −60 to +185 ms. Use window-matched quiet sections to estimate noise. Learn bare-to-enclosed energy ratios in eight 12.5 Hz bands only where both signals clear noise by at least 6 dB across the training distances.
- **Model selection.** Compare low-pass alone with smoothed half- and full-strength inverse EQ, with and without allowing the other mounts to temper the correction. Penalize disagreement between training distances, shrink gains in bands with less footstep energy, cap the modeled EQ at +3/−6 dB, and favor simpler models unless a candidate cuts inner validation error by more than 0.15 dB. Each outer test holds out the whole distance for every mount and its bare reference. The other two distances select the method in an inner leave-one-distance-out check and fit the outer-fold coefficients. The previous wood EQ is also refit on training distances only. After scoring, all three distances produce the supplied deployment coefficients. The final wood choice is the half inverse and the final carpet choice is low-pass.
- **Scoring.** The primary measurement is the weighted mean absolute dB error across the eight 100–200 Hz bands against raw bare. The total-energy score first sums powers across the band, then measures the absolute dB difference. The spectrogram score uses bare bins within 20 dB of the local bare maximum in 100–200 Hz from −20 to +120 ms. Each figure shares a bare reference level within each comparison. The spectrogram illustration uses the 1 m fold for both floors.

The November recordings were sequential hand drops on one test day. They support in-band magnitude and time–frequency comparisons, with three held-out distance groups per floor. They cannot establish phase recovery, point-by-point waveform recovery, or performance with a new installation. The older walking data define the frequency weighting. There are no matched final-module walking recordings or classifier runs in these results.

## Files and reproduction

- `UE_Held_Out_Error.png` shows the main result per distance. `UE_Held_Out_Spectra.png` and `UE_Held_Out_Spectrograms.png` show the differences directly.
- `UE_Filter_Design.png` shows the full-data filter response and walking weights. `UE_Cover_Comparison.png` shows how performance differs by mounting configuration.
- `Held_Out_Metrics.csv`, `Filter_Selection.csv`, `Band_Estimates.csv`, `Walking_Source.csv`, and `Drop_Onsets.csv` document the measurements and decisions. A blank or NaN inverse estimate means the band failed the signal-to-noise gate.
- The converter uses `UE_FIR_48kHz.npz` and `filter_core.py`. To reproduce the analysis, install Matplotlib as well and point the command at the project repository containing the October 21 and November 30 data, verified at commit `dc08067`.

```powershell
python validate.py path/to/everyday-objects-sensing path/to/output
```
