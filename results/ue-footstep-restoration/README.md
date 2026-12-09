# Universal enclosure footstep filter

The [final 48 kHz filter](final/UE_FIR_48kHz.npz) is for the universal enclosure module alone. Use the wood profile for low-pass filtering with mild equalization. Use the carpet profile for low-pass filtering. The validation found essentially the same 100–200 Hz error on carpet before and after filtering.

## Apply the final filter

From the repository root in PowerShell, use Python 3.14 with the repository dependencies. Replace the example paths with an input MAT file and a new output path.

```powershell
python -m pip install -e .
$handoff = Join-Path $PWD 'results\ue-footstep-restoration'
python "$handoff\final\restore_ue.py" .\enclosed.mat .\wood_corrected.mat --floor wood
python "$handoff\final\restore_ue.py" .\enclosed.mat .\carpet_filtered.mat --floor carpet
```

The input must contain a single-channel `counts` vector and a scalar `fs_hz` of 48000. The converter loads the supplied coefficient bank by default. Pass `--coefficients` to use a regenerated bank. It writes floating-point counts with the original sample indexing and refuses to overwrite an existing file. The symmetric 4,097-tap FIR uses centered convolution with reflection at the edges. Padding can affect roughly 43 ms at each edge. Applying these coefficients causally would introduce 42.7 ms of group delay. The low-pass transition starts at 200 Hz and reaches the stopband around 350 Hz. On wood the final EQ adds about 1.5 dB near 125–130 Hz. See the [filter response and walking weights](final/UE_Filter_Design.png).

## Reproduce the results

Run the commands from the repository root after installing the dependencies above. The handoff was checked with Python 3.14.7, NumPy 2.5.4, SciPy 1.18.1, and Matplotlib 3.11.2. The commands write to a new review directory under the system temporary directory. They read the existing MAT recordings and event CSVs in `data/controlled`. Keep the October 21 and November 30 data and event tables together.

```powershell
$repo = (Get-Location).Path
$handoff = Join-Path $repo 'results\ue-footstep-restoration'
$out = Join-Path ([System.IO.Path]::GetTempPath()) ("ue-filter-reproduction-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path (Join-Path $out 'prototype-spectrograms') -Force | Out-Null

python "$handoff\final\validate.py" $repo "$out\final"
python "$handoff\archive\module-response\estimate_ue_response.py" $repo "$out\module-response"
python "$handoff\archive\prototype-filter\validate_footstep_filter.py" $repo "$out\prototype-filter"
python "$handoff\archive\prototype-spectrograms\plot_selected_filters.py" $repo "$out\prototype-filter" "$out\prototype-spectrograms"
```

Review the [final methodology](final/README.md), [filter choices by fold](final/Filter_Selection.csv), and [held-out metrics](final/Held_Out_Metrics.csv). The other CSVs preserve the walking-trial selection, impact onsets, and band-wise ratio estimates used by the calculation. The scripts implement the signal windows, noise gates, band-energy calculations, EQ regularization, and scoring.

The final fit uses October 21 bare walking data to weight the 100–200 Hz band and November 30 drop data to estimate the enclosure response. Each validation fold holds out the entire distance. The supplied coefficients are the deployment refit using all three distances. Averaged across the three held-out distances on wood, walking-weighted spectral error fell from 2.91 to 2.26 dB, total 100–200 Hz energy error fell from 2.41 to 0.96 dB, and active spectrogram error fell from 3.71 to 3.29 dB. Carpet walking-weighted error was 1.87 dB before and after filtering at the shown precision. These are controlled-impact results. The October walking trials supply weights, and there were no matched final-module walking or classifier-performance results.

| Final figure | What it shows |
| --- | --- |
| [Held-out error](final/UE_Held_Out_Error.png) | Raw enclosure and selected filter at 1, 2, and 3 m |
| [Held-out spectra](final/UE_Held_Out_Spectra.png) | Bare, raw enclosed, and corrected spectra at all test distances |
| [Held-out spectrograms](final/UE_Held_Out_Spectrograms.png) | Bare, raw enclosed, and corrected responses at 1 m |
| [Filter design](final/UE_Filter_Design.png) | Deployment gain and walking-derived weights |
| [Cover comparison](final/UE_Cover_Comparison.png) | Held-out error for the module, vase, and plant-base configurations |

## Project history

- [Module response](archive/module-response/README.md) contains the original noise-subtracted one-third-octave estimate, band table, bootstrap intervals, and plot. This is the separate November 30 exploratory calculation. The repository also tracks its original [transfer-function implementation](../../scripts/transfer_function.py) and [November transfer-function table](../../data/controlled/analysis/2026-11-30/transfer_function.csv).
- [Prototype filter](archive/prototype-filter/README.md) preserves the first 48 kHz candidate scripts, coefficients, results, and exploratory figures. The validation used low-passed bare as its reference. The final analysis uses raw bare.
- [Prototype spectrograms](archive/prototype-spectrograms/) preserve the original marked peaks at all three distances in both the footstep and full frequency ranges. These illustrations used the prototype coefficients fit with all distances. The held-out evidence for the final filter is in [final](final/).

The analysis inputs and the repository's earlier transfer-function work were already present at GitHub commit `9760463`. This handoff includes the original scripts, coefficient banks, figure files, and calculation CSVs recovered from the workspace. Duplicate exported ZIPs and file-transfer helpers are omitted. The plotted values in the chat are covered by the tracked metrics and original output files.
