"""Rebuild the Nov. 30 UE-alone/bare magnitude response from the raw MAT files."""
import argparse
import csv
from pathlib import Path
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FixedLocator, FixedFormatter, NullLocator
import numpy as np
from scipy import signal

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("repo", type=Path)
parser.add_argument("output", type=Path)
args = parser.parse_args()
sys.path.insert(0, str(args.repo / "src"))
from everyday_sensing import impacts, transfer

day = "2026-11-30"
raw = args.repo / "data" / "controlled" / "raw" / day
analysis = args.repo / "data" / "controlled" / "analysis" / day
args.output.mkdir(parents=True, exist_ok=True)
bands = transfer.third_octave_bands()
hz, lower, upper = bands
floors = ("wood", "carpet")
distances = (1, 2, 3)
rng = np.random.default_rng(20261130)


def read_trial(trial_id):
    meta, counts, fs = impacts.load_trial(raw / f"{trial_id}.json")
    assert meta["checks"]["ok"] and meta["checks"]["clipped_samples"] == 0
    return meta, transfer.highpass(counts, fs), fs


def read_events(trial_id):
    path = analysis / f"events_{trial_id}.csv"
    if not path.exists():
        return []
    with path.open(newline="") as stream:
        return list(csv.DictReader(stream))


def band_noise(x, fs, event_times):
    spectra = transfer.noise_spectra(x, fs, event_times)
    if not spectra:
        raise ValueError("No valid quiet windows")
    return transfer.band_energies(np.mean(spectra, axis=0), fs, bands), len(spectra)


def impact_rows(floor, condition, distance):
    trial_id = f"{floor}_{condition}_drop4in_{distance}m_01"
    meta, x, fs = read_trial(trial_id)
    events = read_events(trial_id)
    picked = []
    for event in sorted(events, key=lambda event: -float(event["peak_db"])):
        t = float(event["t_s"])
        if all(abs(t - other) >= 0.6 for other in picked):
            picked.append(t)
        if len(picked) == meta["impacts_made"]:
            break
    assert len(picked) == meta["impacts_made"] == 5
    energies = []
    for t in sorted(picked):
        onset = transfer.find_onset(x, fs, t)
        spectrum = transfer.impact_spectrum(x, fs, onset)
        assert spectrum is not None, (trial_id, t)
        energies.append(transfer.band_energies(spectrum, fs, bands))
    # Use quiet sections of every impact recording for a consistent comparison,
    # including wood bare, for which no separate baseline was recorded.
    noise, quiet_count = band_noise(x, fs, [float(event["t_s"]) for event in events])
    baseline = raw / f"{floor}_{condition}_drop4in_noise_01.json"
    baseline_noise = None
    if baseline.exists():
        _, bx, bfs = read_trial(baseline.stem)
        baseline_noise, _ = band_noise(
            bx, bfs, [float(event["t_s"]) for event in read_events(baseline.stem)]
        )
    return np.asarray(energies), noise, quiet_count, baseline_noise, sorted(picked)


def estimate_floor(floor):
    rows = []
    audits = []
    estimates, boots, minimum_snr, baseline_snr = [], [], [], []
    for distance in distances:
        cells = [impact_rows(floor, condition, distance) for condition in ("bare", "module")]
        corrected, resampled, snrs, sensitivity = [], [], [], []
        for condition, (energy, noise, quiet_count, baseline, picked) in zip(("bare", "module"), cells):
            mean = energy.mean(axis=0)
            corrected.append(mean - noise)
            indices = rng.integers(0, len(energy), (10000, len(energy)))
            resampled.append(energy[indices].mean(axis=1) - noise)
            snrs.append(10 * np.log10(mean / noise))
            alternate_noise = baseline if baseline is not None else noise
            sensitivity.append(10 * np.log10(mean / alternate_noise))
            audits.append((floor, condition, distance, quiet_count, *picked))
        with np.errstate(divide="ignore", invalid="ignore"):
            estimates.append(10 * (np.log10(corrected[1]) - np.log10(corrected[0])))
            boots.append(10 * (np.log10(resampled[1]) - np.log10(resampled[0])))
        minimum_snr.append(np.minimum(*snrs))
        baseline_snr.append(np.minimum(*sensitivity))
    estimates, boots = np.asarray(estimates), np.asarray(boots)
    minimum_snr, baseline_snr = np.asarray(minimum_snr), np.asarray(baseline_snr)
    for i, center in enumerate(hz):
        valid = minimum_snr[:, i] >= 6
        e = estimates[:, i]
        b = boots[:, :, i]
        primary = np.mean(e[valid]) if valid.all() else np.nan
        # Average the matched-distance dB ratios with equal weight. Keep the
        # set of distances fixed in the bootstrap to estimate the same quantity.
        primary_ci = np.nanpercentile(b.mean(axis=0), [2.5, 97.5]) if valid.all() else [np.nan] * 2
        one_m_ci = np.nanpercentile(b[0], [2.5, 97.5]) if valid[0] else [np.nan] * 2
        rows.append(dict(
            floor=floor, center_hz=center, lower_hz=lower[i], upper_hz=upper[i],
            h_db=primary, ci95_low_db=primary_ci[0], ci95_high_db=primary_ci[1],
            insertion_loss_db=-primary,
            loss_target_point=("yes" if primary >= -3 else "no") if valid.all() else "",
            loss_target_ci=("meets" if primary_ci[0] >= -3 else
                            "exceeds" if primary_ci[1] < -3 else "inconclusive") if valid.all() else "",
            h_1m_db=e[0] if valid[0] else np.nan,
            h_1m_ci95_low_db=one_m_ci[0], h_1m_ci95_high_db=one_m_ci[1],
            h_2m_db=e[1] if valid[1] else np.nan, h_3m_db=e[2] if valid[2] else np.nan,
            distance_spread_db=np.ptp(e) if valid.all() else np.nan,
            min_snr_1m_db=minimum_snr[0, i], min_snr_2m_db=minimum_snr[1, i],
            min_snr_3m_db=minimum_snr[2, i], radii_at_6db=int(valid.sum()),
            radii_at_10db=int((minimum_snr[:, i] >= 10).sum()),
            radii_at_6db_alternate_noise=int((baseline_snr[:, i] >= 6).sum()),
        ))
    return rows, audits


def show_curves(results):
    fig, axes = plt.subplots(2, 1, figsize=(10, 7), sharex=True, layout="constrained")
    colors = {"wood": "#135ba1", "carpet": "#ad461b"}
    ticks = [125, 250, 500, 1000, 2000, 4000, 8000]
    for ax, floor in zip(axes, floors):
        rows = results[floor]
        values = lambda key: [row[key] for row in rows]
        ax.fill_between(hz, values("ci95_low_db"), values("ci95_high_db"),
                        color=colors[floor], alpha=0.17, label="95% drop-bootstrap interval")
        ax.plot(hz, values("h_db"), "o-", ms=4, lw=2, color=colors[floor], label="1–3 m mean")
        ax.plot(hz, values("h_1m_db"), "--", lw=1.25, color="#454752", label="1 m only")
        ax.axhline(0, lw=0.8, color="#717681")
        ax.axhline(-3, lw=1, color="#9c3154", linestyle=":", label="3 dB loss target")
        ax.set_xscale("log", base=2)
        ax.set_xlim(116, 8700)
        ax.xaxis.set_major_locator(FixedLocator(ticks))
        ax.xaxis.set_major_formatter(FixedFormatter(["125", "250", "500", "1k", "2k", "4k", "8k"]))
        ax.xaxis.set_minor_locator(NullLocator())
        ax.set_title(floor.capitalize(), loc="left", fontweight="bold")
        ax.set_ylabel("UE / bare (dB)")
        ax.grid(alpha=0.2)
        ax.legend(loc="best", frameon=False, fontsize=9, ncols=2)
    axes[-1].set_xlabel("One-third-octave center frequency (Hz)")
    fig.suptitle("Universal enclosure alone against the bare sensor", fontweight="bold")
    fig.savefig(args.output / "UE_Response_2026-11-30.png", dpi=200)
    plt.close(fig)


results, audit = {}, []
for floor in floors:
    results[floor], floor_audit = estimate_floor(floor)
    audit.extend(floor_audit)
rows = [row for floor in floors for row in results[floor]]
with (args.output / "UE_Band_Response_2026-11-30.csv").open("w", newline="") as stream:
    writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows({k: ("" if np.isnan(v) else f"{v:.4f}") if isinstance(v, float) else v
                      for k, v in row.items()} for row in rows)
with (args.output / "UE_Selected_Impacts_2026-11-30.csv").open("w", newline="") as stream:
    writer = csv.writer(stream)
    writer.writerow(("floor", "condition", "distance_m", "quiet_windows", *[f"event_{i}_s" for i in range(1, 6)]))
    writer.writerows(audit)
show_curves(results)
for floor, floor_rows in results.items():
    print(floor)
    for row in floor_rows:
        print(f"{row['center_hz']:7.0f} {row['h_db']:+6.2f} [{row['ci95_low_db']:+6.2f}, "
              f"{row['ci95_high_db']:+6.2f}] 1m={row['h_1m_db']:+6.2f} spread={row['distance_spread_db']:4.1f}"
              f" valid={row['radii_at_6db']}/{row['radii_at_10db']}/{row['radii_at_6db_alternate_noise']}"
              f" {row['loss_target_ci']}")
