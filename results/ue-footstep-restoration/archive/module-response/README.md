# Universal enclosure response — November 30, 2026

Compare the universal enclosure (UE) alone with the taped bare sensor. The operator confirmed one VPU, one sensor spot per floor, and matching drop points. The mass of about 1 kg was dropped by hand from 4 inches. Each floor has one recording per condition at each of 1, 2, and 3 m, with five selected primary impacts per recording.

## Estimate

The script recomputes band energies from raw MAT recordings. It uses the repository’s detection event list and selects the five strongest peaks separated by at least 0.6 s, locates their onsets in the raw signal, and uses a 50 ms window with full weight at onset and an exponential tail. It high-passes the recordings at 100 Hz and uses one-third-octave centers from 125 Hz to 8 kHz. Quiet sections from each impact recording supply the noise estimate. The table also checks the signal-to-noise gate against dedicated recordings where available. Wood bare has no dedicated noise baseline, and its 3 m recording contributes only three quiet windows.

At each distance, H(dB) = 10 log10[(mean UE band energy − UE noise energy) / (mean bare band energy − bare noise energy)]. Both conditions must clear their noise by at least 6 dB. The main curve is the equal-weight mean of the three matched-distance ratios and requires all three distances to clear the gate. This average corresponds to a geometric mean of the linear energy ratios. The 1 m result is also given separately. Insertion loss is −H, so positive insertion loss means attenuation. The 3 dB target is an attenuation limit, so a gain passes that criterion even when it substantially changes the spectrum.

The 95% bootstrap intervals use 10,000 independent drop resamples within each condition and distance. They quantify repeatability within the recorded blocks. They do not include independent setup-to-setup uncertainty, hand-drop force differences, or uncertainty in noise-floor estimation. The bands are assessed individually. There was no repeated bare block or simultaneous reference. The estimate is an empirical magnitude ratio for this test, with no measured phase or coherence. It covers UE alone. Decorative covers were outside this analysis.

## Files

- UE_Response_2026-11-30.png — floor-specific curves and drop-bootstrap intervals.
- UE_Band_Response_2026-11-30.csv — band edges, response and loss, 3 dB checks, per-distance ratios, and noise checks. Empty numeric cells indicate an estimate that was withheld.
- UE_Selected_Impacts_2026-11-30.csv — selected event times and number of quiet windows per recording.
- estimate_ue_response.py — rerun with Python, NumPy, SciPy, Matplotlib, and the pulled repository at commit 4f3696b or later with the same data. Pass the repository root and an output directory as the two positional arguments.

For feature correction on the same floor, subtract H from UE band-energy features expressed in dB, or multiply linear band energy by 10^(−H/10). Bands with missing values have no pooled correction. This package provides band estimates and leaves the waveform inverse unvalidated.
