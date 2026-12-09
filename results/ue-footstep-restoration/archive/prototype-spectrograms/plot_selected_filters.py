"""Make three-column figures for the final wood and carpet filter choices."""
from pathlib import Path
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy import signal

repo, filter_dir, output = map(Path, sys.argv[1:])
sys.path[:0] = [str(filter_dir), str(repo / "src")]
from everyday_sensing import impacts, transfer
from validate_footstep_filter import FS, SPAN, trial, segments

plt.rcParams.update({
    "font.family": "DejaVu Sans", "text.color": "#182b49",
    "axes.labelcolor": "#182b49", "axes.titlecolor": "#182b49",
    "xtick.color": "#314357", "ytick.color": "#314357",
})
raw = repo / "data/controlled/raw/2026-11-30"
analysis = repo / "data/controlled/analysis/2026-11-30"


def spectrogram(waves, length, nfft, high_hz):
    freq, time, z = signal.stft(
        waves - waves.mean(axis=-1, keepdims=True), fs=FS, window="hann",
        nperseg=length, noverlap=length - 96, nfft=nfft,
        boundary=None, padded=False, axis=-1, scaling="psd",
    )
    show = freq <= high_hz
    power = np.mean(abs(z[:, show, :])**2, axis=0)
    return freq[show], time + SPAN[0] / FS, power


def plot(floor, blocks, short_filter_label, zoom):
    max_hz = 400 if zoom else 8000
    length, nfft = (3072, 8192) if zoom else (384, 1536)
    all_specs = [[spectrogram(waves, length, nfft, max_hz) for waves in row] for row in blocks]
    ref = max(row[0][2].max() for row in all_specs)
    fig, axes = plt.subplots(3, 3, figsize=(11.6, 7.3), layout="constrained",
                             sharex=True, sharey=True)
    titles = ("Bare sensor", "UE enclosed sensor", "Filtered UE")
    for i, (axes_row, specs) in enumerate(zip(axes, all_specs)):
        for j, (ax, (freq, time, power)) in enumerate(zip(axes_row, specs)):
            ylabel = "Frequency (Hz)" if zoom else "Frequency (kHz)"
            scale = 1 if zoom else 1000
            shown = 10 * np.log10(np.maximum(power / ref, 1e-14))
            im = ax.pcolormesh(time, freq / scale, shown, cmap="magma", shading="auto",
                               vmin=-35 if zoom else -65, vmax=3, rasterized=True)
            ax.set_xlim(-0.026, 0.149)
            ax.set_ylim(50 if zoom else 0, max_hz / scale)
            ax.set_xticks([0, .05, .10, .15])
            ax.set_yticks([100, 200, 300, 400] if zoom else [0, 2, 4, 6, 8])
            ax.axvline(0, color="white", alpha=0.35, lw=0.65, ls=":")
            if zoom:
                for edge in (100, 200):
                    ax.axhline(edge, color="white", alpha=0.42, lw=0.65, ls=":")
            low_hz = 50 if zoom else 0
            f_idx = np.flatnonzero((freq > 0) & (freq >= low_hz) & (freq <= max_hz))
            t_idx = np.flatnonzero((time >= -0.026) & (time <= 0.150))
            visible_power = power[np.ix_(f_idx, t_idx)]
            peak_f, peak_t = np.unravel_index(visible_power.argmax(), visible_power.shape)
            peak_hz, peak_time = freq[f_idx[peak_f]], time[t_idx[peak_t]]
            ax.scatter(peak_time, peak_hz / scale, s=86, facecolors="none",
                       edgecolors="#101820", linewidths=3.1, zorder=5, clip_on=False)
            ax.scatter(peak_time, peak_hz / scale, s=86, facecolors="none",
                       edgecolors="#71f3ed", linewidths=1.55, zorder=6, clip_on=False)
            offset_x = 8 if peak_time <= 0.103 else -8
            offset_y = 10 if peak_hz <= 0.82 * max_hz else -10
            ax.annotate(f"{peak_hz:.0f} Hz", (peak_time, peak_hz / scale),
                        xytext=(offset_x, offset_y), textcoords="offset points",
                        ha="left" if offset_x > 0 else "right",
                        va="bottom" if offset_y > 0 else "top",
                        color="#a6fffa", fontsize=8, fontweight="bold", zorder=7,
                        bbox=dict(boxstyle="round,pad=0.28", facecolor="#111827",
                                  edgecolor="#71f3ed", alpha=0.92, linewidth=0.6))
            print(f"{floor} {'zoom' if zoom else 'full'} {i+1} m "
                  f"{titles[j]}: {peak_hz:.2f} Hz at {peak_time:.3f} s")

            ax.set_title(f"{titles[j]}  |  {i+1} m", fontsize=10)
            if j == 0:
                ax.set_ylabel(ylabel, fontsize=10)
    fig.supxlabel("Time from impact onset (s)", fontsize=11)
    caption = "50–400 Hz detail" if zoom else "0–8 kHz"
    fig.suptitle(f"{floor.capitalize()}  |  {short_filter_label}  |  {caption}",
                 fontsize=16, fontweight="bold")
    cb = fig.colorbar(im, ax=axes, shrink=0.84, pad=0.018)
    cb.set_label("PSD relative to bare peak (dB)", fontsize=10)
    name = "footstep-band" if zoom else "full-band"
    fig.savefig(output / f"{floor}_spectrogram_{name}.png", dpi=220)
    plt.close(fig)


assert (raw / "wood_bare_drop4in_1m_01.mat").is_file()
with np.load(filter_dir / "ue_filter_48kHz.npz") as coeffs:
    for floor, key, label in (("wood", "wood", "Low-pass + EQ"), ("carpet", "lowpass", "Low-pass only")):
        blocks = []
        for r in (1, 2, 3):
            bare = trial(raw, analysis, floor, "bare", r, impacts, transfer)
            ue = trial(raw, analysis, floor, "module", r, impacts, transfer)
            row = [segments(bare), segments(ue), segments(ue, coeffs[key])]
            assert all(a.shape == (5, len(SPAN)) and np.isfinite(a).all() for a in row)
            blocks.append(row)
        for mode in (False, True):
            plot(floor, blocks, label, mode)
