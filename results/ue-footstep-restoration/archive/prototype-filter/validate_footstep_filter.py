"""Fit full-data FIRs, validate with leave-one-distance-out tests, and make figures."""
import argparse
import csv
from pathlib import Path
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy import signal

from footstep_filter import EQ_HZ, FS, apply, conservative_eq, design

FLOORS = ("wood", "carpet")
DISTANCES = (1, 2, 3)
METHODS = ("Bare + low-pass", "UE raw", "UE low-pass", "UE low-pass + EQ")
COLORS = ("#182b49", "#bf5538", "#81909a", "#007a70")
DAY = "2026-11-30"
SPAN = np.arange(round(-0.060 * FS), round(0.185 * FS))
TAPER = signal.windows.tukey(SPAN.size, 0.2)
EVAL_NFFT = 16384
SPECTRUM_HZ = np.fft.rfftfreq(EVAL_NFFT, 1 / FS)
TF_DB_MIN = -34


def trial(raw, analysis, floor, condition, radius, impacts, transfer):
    name = f"{floor}_{condition}_drop4in_{radius}m_01"
    meta, x, fs = impacts.load_trial(raw / f"{name}.json")
    if not (fs == FS and meta["checks"]["ok"] and meta["checks"]["clipped_samples"] == 0):
        raise ValueError(f"Recording checks failed for {name}")
    with (analysis / f"events_{name}.csv").open(newline="") as stream:
        events = list(csv.DictReader(stream))
    chosen = []
    for event in sorted(events, key=lambda e: -float(e["peak_db"])):
        time = float(event["t_s"])
        if all(abs(time - other) >= 0.6 for other in chosen):
            chosen.append(time)
        if len(chosen) == meta["impacts_made"]:
            break
    hp = transfer.highpass(x, fs)
    onsets = np.array([transfer.find_onset(hp, fs, time) for time in sorted(chosen)])
    if len(onsets) != 5 or np.any(onsets + SPAN[0] < 0) or np.any(onsets + SPAN[-1] >= len(x)):
        raise ValueError(f"Impact selection failed for {name}")
    spectra = [transfer.impact_spectrum(hp, fs, onset) for onset in onsets]
    quiet = transfer.noise_spectra(hp, fs, [float(event["t_s"]) for event in events])
    bands = (EQ_HZ, EQ_HZ * 2**(-1 / 6), EQ_HZ * 2**(1 / 6))
    energy = transfer.band_energies(np.mean(spectra, axis=0), fs, bands)
    noise = transfer.band_energies(np.mean(quiet, axis=0), fs, bands)
    return np.asarray(x, float), onsets, energy, noise


def training_ratio(bare, module):
    _, _, bare_energy, bare_noise = bare
    _, _, ue_energy, ue_noise = module
    valid = (bare_energy >= 10**0.6 * bare_noise) & (ue_energy >= 10**0.6 * ue_noise)
    response = np.full(len(EQ_HZ), np.nan)
    response[valid] = 10 * np.log10(
        (ue_energy[valid] - ue_noise[valid]) / (bare_energy[valid] - bare_noise[valid])
    )
    return response


def segments(recording, taps=None):
    x, onsets, _, _ = recording
    if taps is not None:
        x = apply(x, taps)
    return x[onsets[:, None] + SPAN]


def spectra(segments):
    # Remove each segment's DC before the window and average drop powers.
    centered = segments - segments.mean(axis=-1, keepdims=True)
    return np.mean(np.abs(np.fft.rfft(centered * TAPER, n=EVAL_NFFT, axis=-1))**2, axis=0)


def time_frequency(segments):
    t = np.arange(segments.shape[-1]) / FS
    frequency, time, z = signal.stft(
        segments - segments.mean(axis=-1, keepdims=True), fs=FS, window="hann",
        nperseg=3072, noverlap=2880, nfft=8192, boundary=None, padded=False, axis=-1,
    )
    return frequency, time - t[-SPAN[0]], np.mean(np.abs(z)**2, axis=0)


def band_power(spectrum, lows, highs):
    return np.asarray([
        spectrum[..., (SPECTRUM_HZ >= lo) & (SPECTRUM_HZ < hi)].sum(axis=-1)
        for lo, hi in zip(lows, highs)
    ]).T


def db(value):
    return 10 * np.log10(np.maximum(value, np.finfo(float).tiny))


def score(floor, radius, eq, bare, module, lowpass, combined):
    blocks = [segments(bare, lowpass), segments(module), segments(module, lowpass),
              segments(module, combined)]
    powers = np.asarray([spectra(block) for block in blocks])
    tf_results = [time_frequency(block) for block in blocks]
    f, time, _ = tf_results[0]
    power_tf = np.asarray([result[2] for result in tf_results])
    scored_window = np.outer((f >= 100) & (f <= 200), (time >= -0.02) & (time <= 0.12))
    active = scored_window & (power_tf[0] >= power_tf[0][scored_window].max() / 100)
    band_db = db(band_power(powers, EQ_HZ * 2**(-1/6), EQ_HZ * 2**(1/6)))
    exact_db = db(band_power(powers, [100], [200])).ravel()
    high_db = db(band_power(powers, [1000], [8000])).ravel()
    rows = []
    for i in range(1, len(METHODS)):
        delta = band_db[i] - band_db[0]
        rows.append({
            "floor": floor, "test_distance_m": radius, "method": METHODS[i],
            "error_125hz_db": delta[0], "error_158hz_db": delta[1], "error_198hz_db": delta[2],
            "three_band_mae_db": np.mean(np.abs(delta)),
            "total_100_200hz_error_db": exact_db[i] - exact_db[0],
            "active_spectrogram_mae_db": np.mean(np.abs(
                db(power_tf[i][active]) - db(power_tf[0][active])
            )),
            "1_8khz_change_vs_raw_ue_db": high_db[i] - high_db[1],
            "training_eq_125hz_db": eq[0], "training_eq_158hz_db": eq[1],
            "training_eq_198hz_db": eq[2],
        })
    return rows, powers, (f, time, power_tf)


def plot_spectra(results, outfile):
    fig, axes = plt.subplots(2, 3, figsize=(13, 7), sharex=True, sharey=True, layout="constrained")
    for i, floor in enumerate(FLOORS):
        for j, radius in enumerate(DISTANCES):
            ax = axes[i, j]
            powers = results[(floor, radius)][0]
            ref = powers[0][(SPECTRUM_HZ >= 100) & (SPECTRUM_HZ <= 200)].max()
            ax.axvspan(100, 200, color="#d6eeea", alpha=0.65)
            for k, (p, label, color) in enumerate(zip(powers, METHODS, COLORS)):
                ax.plot(SPECTRUM_HZ, db(p / ref), label=label, color=color,
                        ls=("-","-","--","-")[k], lw=(1.7,1.2,1.6,1.8)[k])
            ax.set(xlim=(70, 450), ylim=(-40, 15), title=f"{floor.capitalize()} · held-out {radius} m")
            ax.grid(alpha=0.2)
            if j == 0:
                ax.set_ylabel("Power relative to bare peak (dB)")
            if i == 1:
                ax.set_xlabel("Frequency (Hz)")
    axes[0, 0].legend(frameon=False, fontsize=8, loc="lower left")
    fig.suptitle("How closely the filtered impacts match the bare spectrum", fontweight="bold")
    fig.savefig(outfile, dpi=185)
    plt.close(fig)


def plot_spectrograms(results, outfile):
    fig, axes = plt.subplots(2, 4, figsize=(13, 5.5), sharex=True, sharey=True, layout="constrained")
    for i, floor in enumerate(FLOORS):
        f, time, power = results[(floor, 1)][1]
        keep = (f >= 55) & (f <= 500)
        focus = (f >= 100) & (f <= 200)
        ref = power[0][focus].max()
        for j, (ax, label) in enumerate(zip(axes[i], METHODS)):
            im = ax.pcolormesh(time * 1000, f[keep], db(power[j][keep] / ref),
                               shading="auto", cmap="magma", vmin=TF_DB_MIN, vmax=4)
            ax.axhline(100, color="white", lw=0.65, ls=":", alpha=0.7)
            ax.axhline(200, color="white", lw=0.65, ls=":", alpha=0.7)
            ax.set(xlim=(-25, 135), ylim=(60, 490))
            if i == 0:
                ax.set_title(label, fontsize=10)
            if j == 0:
                ax.set_ylabel(f"{floor.capitalize()} · frequency (Hz)")
            if i == 1:
                ax.set_xlabel("Time from onset (ms)")
    fig.colorbar(im, ax=axes, shrink=0.91, label="Power relative to bare peak (dB)")
    fig.suptitle("Held-out 1 m impacts · average of five drops per condition", fontweight="bold")
    fig.savefig(outfile, dpi=185)
    plt.close(fig)


def verify_filters(filters):
    x = signal.unit_impulse(15001, "mid")
    delay = len(filters["lowpass"]) // 2
    freq = np.fft.rfftfreq(262144, 1 / FS)
    responses = {}
    for name, taps in filters.items():
        assert np.allclose(taps, taps[::-1], atol=1e-13, rtol=0)
        assert np.argmax(np.abs(apply(x, taps))) == len(x) // 2
        assert np.allclose(apply(x, taps)[len(x)//2-delay:len(x)//2+delay+1], taps, atol=1e-13)
        mag = np.abs(np.fft.rfft(taps, 262144))
        responses[name] = db(mag**2)
        assert responses[name][np.argmin(abs(freq - 2000))] < -60
    low = responses["lowpass"]
    assert np.max(np.abs(low[freq <= 200])) < 0.4
    assert np.max(low[freq >= 400]) < -45
    for name in FLOORS:
        assert np.max(np.abs((responses[name] - low)[freq <= 200])) < 3.05
    return freq, responses


def plot_filter(freq, responses, outfile):
    fig, axes = plt.subplots(1, 2, figsize=(11, 3.8), layout="constrained")
    for ax in axes:
        ax.axvspan(100, 200, color="#d6eeea", alpha=0.65)
        for label, color in (("lowpass", COLORS[2]), ("wood", COLORS[0]), ("carpet", COLORS[3])):
            name = {"lowpass":"Low-pass", "wood":"Wood + EQ", "carpet":"Carpet + EQ"}[label]
            ax.plot(freq, responses[label], label=name, color=color, lw=1.6)
        ax.set_xlabel("Frequency (Hz)")
        ax.set_ylabel("Filter gain (dB)")
        ax.grid(alpha=0.2)
    axes[0].set(xlim=(0, 220), ylim=(-1, 3), title="Passband and mild EQ")
    axes[1].set(xlim=(80, 8000), ylim=(-100, 5), xscale="log", title="High-frequency rejection")
    axes[0].legend(frameon=False, loc="upper left")
    fig.suptitle("Final 48 kHz filters fitted using all three distances", fontweight="bold")
    fig.savefig(outfile, dpi=185)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    sys.path.insert(0, str(args.repo / "src"))
    from everyday_sensing import impacts, transfer
    args.output.mkdir(parents=True, exist_ok=True)
    raw = args.repo / "data/controlled/raw" / DAY
    analysis = args.repo / "data/controlled/analysis" / DAY
    metrics, results = [], {}
    filters = {"lowpass": design(np.zeros(len(EQ_HZ)))[0]}
    lowpass = filters["lowpass"]
    for floor in FLOORS:
        bare = {r: trial(raw, analysis, floor, "bare", r, impacts, transfer) for r in DISTANCES}
        ue = {r: trial(raw, analysis, floor, "module", r, impacts, transfer) for r in DISTANCES}
        ratios = {r: training_ratio(bare[r], ue[r]) for r in DISTANCES}
        eq_all = conservative_eq(list(ratios.values()))
        filters[floor] = design(eq_all)[1]
        print(f"{floor} all-distance gain at {EQ_HZ.round(1)} Hz: {eq_all.round(2)} dB")
        for radius in DISTANCES:
            eq = conservative_eq([ratios[r] for r in DISTANCES if r != radius])
            _, combined = design(eq)
            rows, power, tf = score(floor, radius, eq, bare[radius], ue[radius], lowpass, combined)
            metrics.extend(rows)
            results[(floor, radius)] = (power, tf)
    frequency, responses = verify_filters(filters)
    np.savez_compressed(args.output / "ue_filter_48kHz.npz", fs_hz=FS, **filters)
    with (args.output / "held_out_validation.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(metrics[0]))
        writer.writeheader()
        writer.writerows({k: round(v, 5) if isinstance(v, (float, np.floating)) else v
                          for k, v in row.items()} for row in metrics)
    plot_spectra(results, args.output / "held_out_spectra.png")
    plot_spectrograms(results, args.output / "held_out_spectrograms.png")
    plot_filter(frequency, responses, args.output / "filter_response.png")
    for floor in FLOORS:
        for method in METHODS[1:]:
            rows = [row for row in metrics if row["floor"] == floor and row["method"] == method]
            print(floor, method, "three-band / spectrogram / total 100-200 Hz MAE:",
                  *[round(np.mean([abs(row[key]) for row in rows]), 3)
                    for key in ("three_band_mae_db", "active_spectrogram_mae_db",
                                "total_100_200hz_error_db")])
    print("Digitally verified gain at 200, 350, and 2000 Hz:")
    for name, response in responses.items():
        print(name, np.interp([200, 350, 2000], frequency, response).round(2))


if __name__ == "__main__":
    main()
