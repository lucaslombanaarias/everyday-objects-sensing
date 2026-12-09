"""Prior project estimator and common signal analysis functions."""
import csv

import numpy as np
from scipy import signal

from filter_core import EQ_HZ, FS, apply

SPAN = np.arange(round(-0.060 * FS), round(0.185 * FS))
TAPER = signal.windows.tukey(SPAN.size, 0.2)
EVAL_NFFT = 16384
SPECTRUM_HZ = np.fft.rfftfreq(EVAL_NFFT, 1 / FS)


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
