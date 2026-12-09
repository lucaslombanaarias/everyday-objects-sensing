"""Render the holdout results with common reference levels for fair comparisons."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from filter_core import FS
from legacy_reference import SPECTRUM_HZ, db
from validate import DISTANCES, EDGES, FLOORS, MOUNTS, NAMES

BARE, RAW, BASELINE, CORRECTED, TARGET = "#192b42", "#bd5236", "#6c7886", "#007f75", "#d9efeb"

plt.rcParams.update({
    "font.family": "DejaVu Sans", "text.color": BARE, "axes.labelcolor": BARE,
    "axes.titlecolor": BARE, "xtick.color": BARE, "ytick.color": BARE,
    "axes.spines.top": False, "axes.spines.right": False, "axes.spines.left": False,
    "axes.edgecolor": "#c3cbd2", "axes.titleweight": "bold",
})


def save(fig, output, title):
    fig.suptitle(title, fontsize=18, weight="bold")
    fig.savefig(output, dpi=185)
    plt.close(fig)


def metrics_plot(out, rows):
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.6), sharey=True, layout="constrained")
    index = {(r["floor"], r["mount"], r["held_out_m"], r["method"]): r for r in rows}
    x = np.arange(3)
    field = "walk_weighted_band_mae_db"
    for ax, floor in zip(axes, FLOORS):
        for method, c, offset, label in ((NAMES[0], RAW, -.17, "Raw enclosure"),
                                         (NAMES[3], CORRECTED, .17, "Selected filter")):
            vals = [index[floor, "module", d, method][field] for d in DISTANCES]
            bars = ax.bar(x + offset, vals, width=.31, color=c, label=label, zorder=2)
            ax.bar_label(bars, fmt="%.2f", fontsize=8, padding=3)
        ax.set(title=floor.capitalize(), xticks=x, xticklabels=["1 m", "2 m", "3 m"],
               ylim=(0, 4.2), xlabel="Held-out distance")
        ax.grid(axis="y", color="#dce3e9", zorder=0)
    axes[0].set_ylabel("Walking-weighted 100–200 Hz error (dB)\nLower is closer to the bare sensor")
    axes[0].legend(loc="upper left", ncols=2, fontsize=8, frameon=False)
    save(fig, out / "UE_Held_Out_Error.png", "Module alone | 100–200 Hz error against the bare sensor")

    fig, axes = plt.subplots(1, 2, figsize=(12, 4.5), sharey=True, layout="constrained")
    for ax, floor in zip(axes, FLOORS):
        for method, c, offset, label in ((NAMES[0], RAW, -.17, "Raw enclosure"),
                                          (NAMES[3], CORRECTED, .17, "Selected filter")):
            vals = [np.mean([index[floor, mount, d, method][field] for d in DISTANCES])
                    for mount in MOUNTS]
            bars = ax.bar(x + offset, vals, width=.31, color=c, label=label, zorder=2)
            ax.bar_label(bars, fmt="%.2f", fontsize=9, padding=3)
        ax.set(title=floor.capitalize(), xticks=x, xticklabels=["Module alone", "Vase", "Plant base"],
               ylim=(0, 18.5))
        ax.grid(axis="y", color="#dce3e9", zorder=0)
    axes[0].set_ylabel("Walking-weighted 100–200 Hz error (dB)\nMean across three held-out distances")
    axes[0].legend(frameon=False)
    save(fig, out / "UE_Cover_Comparison.png", "The correction depends on the mount and the floor")


def spectrum_plot(out, powers):
    fig, axes = plt.subplots(2, 3, figsize=(12, 6.5), sharex=True, sharey=True, layout="constrained")
    target = (SPECTRUM_HZ >= 100) & (SPECTRUM_HZ < 200)
    for i, floor in enumerate(FLOORS):
        for j, distance in enumerate(DISTANCES):
            ax = axes[i, j]
            power = powers[floor, distance, "module"]
            ref = power[0][target].max()
            ax.axvspan(100, 200, color=TARGET, alpha=.75)
            for k, c, label, style in ((0, BARE, "Bare", "-"), (1, RAW, "Raw enclosure", "--"),
                                       (4, CORRECTED, "Selected filter", "-")):
                ax.plot(SPECTRUM_HZ, db(power[k] / ref), color=c, label=label, ls=style, lw=1.6)
            ax.set(title=f"{floor.capitalize()} · {distance} m", xlim=(65, 330), ylim=(-29, 7))
            ax.grid(alpha=.18)
            if j == 0:
                ax.set_ylabel("Power vs. bare band peak (dB)")
            if i == 1:
                ax.set_xlabel("Frequency (Hz)")
    axes[0, 0].legend(loc="lower left", fontsize=8, frameon=False)
    save(fig, out / "UE_Held_Out_Spectra.png", "Bare, enclosed, and corrected spectra at every held-out distance")


def spectrogram_plot(out, all_tf):
    fig, axes = plt.subplots(2, 3, figsize=(11.5, 5.8), sharex=True, sharey=True, layout="constrained")
    for i, floor in enumerate(FLOORS):
        f, t, power = all_tf[floor, 1, "module"]
        focus = (f >= 100) & (f <= 200)
        keep = (f >= 45) & (f <= 400)
        ref = power[0][focus].max()
        for j, (k, label) in enumerate(((0, "Bare"), (1, "Raw enclosure"), (4, "Selected filter"))):
            ax = axes[i, j]
            im = ax.pcolormesh(t * 1000, f[keep], db(power[k][keep] / ref),
                               cmap="magma", vmin=-32, vmax=5, shading="auto")
            for limit in (100, 200):
                ax.axhline(limit, color="white", lw=.65, ls=":", alpha=.8)
            ax.set(xlim=(-20, 120), ylim=(55, 400))
            if i == 0:
                ax.set_title(label)
            if j == 0:
                ax.set_ylabel(f"{floor.capitalize()} · frequency (Hz)")
            if i == 1:
                ax.set_xlabel("Time from impact onset (ms)")
    fig.colorbar(im, ax=axes, pad=.013, label="Power vs. bare band peak (dB)")
    save(fig, out / "UE_Held_Out_Spectrograms.png", "1 m holdout | Average of five impacts per condition")


def design_plot(out, filters, weights):
    fig, axes = plt.subplots(1, 2, figsize=(11.5, 4.2), layout="constrained")
    for floor, c in zip(FLOORS, (BARE, CORRECTED)):
        h = db(abs(np.fft.rfft(filters[f"{floor}_module"], 262144)) ** 2)
        hz = np.fft.rfftfreq(262144, 1 / FS)
        axes[0].plot(hz, h, color=c, lw=2, label=floor.capitalize())
        axes[1].stairs(100 * weights[floor], EDGES, color=c, lw=2, label=floor.capitalize())
    axes[0].axvspan(100, 200, color=TARGET, alpha=.7)
    axes[0].set(xlim=(65, 380), ylim=(-65, 5), xlabel="Frequency (Hz)",
                ylabel="Filter gain (dB)", title="Deployment filter · module alone")
    inset = axes[0].inset_axes([.16, .2, .43, .43])
    inset.axhline(0, color=BASELINE, lw=.6, ls=":")
    for floor, c in zip(FLOORS, (BARE, CORRECTED)):
        h = db(abs(np.fft.rfft(filters[f"{floor}_module"], 262144)) ** 2)
        inset.plot(hz, h, color=c, lw=1.5)
    inset.set(xlim=(100, 200), ylim=(-.25, 1.9), xticks=[100, 150, 200], yticks=[0, 1])
    inset.tick_params(labelsize=8)
    axes[1].set(xlabel="Frequency (Hz)", ylabel="Weight in the error score (%)",
                title="Weights informed by actual walking")
    for ax in axes:
        ax.grid(alpha=.18)
        ax.legend(frameon=False)
    save(fig, out / "UE_Filter_Design.png", "Filter response and the frequency bands emphasized by walking")


def render(out, rows, all_powers, all_tf, filters, weights):
    metrics_plot(out, rows)
    spectrum_plot(out, all_powers)
    spectrogram_plot(out, all_tf)
    design_plot(out, filters, weights)
