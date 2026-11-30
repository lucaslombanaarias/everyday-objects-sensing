"""Enclosure transfer function: how much a sensor package changes what the VPU records,
band by band, measured against the bare sensor under the same excitation.

There is no force sensor, so this is a ratio and not a frequency response function. For a
condition (the module alone, the module inside an enclosure, an older pocket enclosure) and
the reference (the bare sensor), excited by the same drop stand at the same points and
recorded with the same VPU on the same floor spot,

    H(f) = E_condition(f) / E_reference(f)

where E is the energy spectrum of a drop, averaged over the drops. Everything the two runs
share cancels: the drop's force spectrum, the floor path from the impact to the sensor and
the VPU's own response (its 4.5 kHz resonance included). H is reported in dB per
third-octave band. Only the magnitude is estimated: the two conditions are recorded one
after the other, so there is no common time base for a phase.

The steps, one function each:

1. ``find_onset`` and ``impact_spectrum``: the response window of each impact. Flat from
   ``LEAD_S`` before the onset (after a 1 ms rise), then an exponential decay to
   exp(-``TAIL_DECAY``) at the end of a ``WINDOW_S`` window: the usual response window of
   impact testing. ``scripts/compare_conditions.py`` uses a 100 ms Hann window that starts
   10 ms before the detection peak, which puts the onset where the Hann weight is about
   0.1 and weights the ring-down over the impact, so a package that rings longer is
   weighted up. 50 ms ends before the drop stand's first bounce (51 ms after the impact at
   the earliest on 2026-10-21, ``scripts/drop_bounce.py``).
2. ``band_energies``: the energy of a window in third-octave bands from 125 Hz to 8 kHz.
   The VPU's specified band ends at 8 kHz, and below 111 Hz a 50 ms window has too few
   frequency bins for a band.
3. ``quiet_starts``: the same window over the quiet parts of each trial, so the noise
   floor is measured exactly as the signal is.
4. ``estimate``: per radius, mean band energy minus mean noise energy, condition over
   reference, in dB; then the mean over radii, so each radius counts once (the floor path
   changes with radius, the package does not, so the per-radius values are also a check).
   Bands where either condition is less than ``SNR_MIN_DB`` above its noise are left out
   (NaN). A 95% interval comes from resampling the drops of each radius (bootstrap).
5. ``universality``: with the module alone as M and the module inside enclosure k as Mk,
   R_k = H(Mk against M). One transfer function, H(M against bare), stands for every
   enclosure in a band when every |R_k| there is within the tolerance.
6. ``correction_fir`` and ``apply_correction``: a linear-phase FIR with the inverse of H,
   its boost capped, that brings a recording made through the package back to what the
   bare sensor would have recorded. It cannot bring back signal that fell below the noise.
"""

from __future__ import annotations

import csv
import warnings
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from scipy import signal

HIGHPASS_HZ = 100.0
"""As det-v1: a 4th-order Butterworth high-pass removes the 41 Hz building hum and DC."""
LEAD_S = 0.002
RISE_S = 0.001
WINDOW_S = 0.05
TAIL_DECAY = 3.0
"""The window falls to exp(-3), 5% in amplitude, at its end."""
NFFT = 8192
"""Zero padding to 5.9 Hz bins: smoother band sums, no new information."""
BAND_RANGE_HZ = (125.0, 8000.0)
SNR_MIN_DB = 10.0
"""A band counts for a condition when its mean energy is at least 10 dB above the noise's,
so the noise adds at most 0.4 dB before it is subtracted."""
ONSET_FRACTION = 0.1
ONSET_NOISE_FACTOR = 4.0
ONSET_GAP_S = 0.002
ONSET_SEARCH_S = 0.04
N_BOOT = 2000
TOLERANCE_DB = 3.0
"""Default for universality: the 3 dB insertion-loss target of the design proposal."""


# --------------------------------------------------------------------------- signal


def highpass(x, fs: float) -> np.ndarray:
    """The recording, high-passed as det-v1 does, with the filter started settled."""
    x = np.asarray(x, dtype=float)
    x = x - np.median(x)
    sos = signal.butter(4, HIGHPASS_HZ, "highpass", fs=fs, output="sos")
    zi = signal.sosfilt_zi(sos) * (x[0] if x.size else 0.0)
    return signal.sosfilt(sos, x, zi=zi)[0]


def find_onset(xh: np.ndarray, fs: float, t_s: float) -> int | None:
    """Sample where an impact starts. t_s is det-v1's time for it, the end of its loudest
    5 ms window. The peak is the largest |x| from 12 ms before t_s to 2 ms after; the onset
    is the start of the run of samples above max(10% of the peak, 4 x the noise level of the
    150 to 45 ms before the peak) that reaches the peak with no gap over 2 ms, looked for
    up to 40 ms back (on carpet, inside an enclosure, the loudest 5 ms come up to 28 ms
    after the onset). The noise level is a median-based RMS, so an earlier event inside
    that stretch does not raise it much."""
    lo = max(0, int(round((t_s - 0.012) * fs)))
    hi = min(xh.size, int(round((t_s + 0.002) * fs)) + 1)
    if hi <= lo:
        return None
    peak = lo + int(np.argmax(np.abs(xh[lo:hi])))
    pre = xh[max(0, peak - int(0.15 * fs)):max(0, peak - int(0.045 * fs))]
    noise_rms = float(np.median(np.abs(pre)) / 0.6745) if pre.size else 0.0
    thr = min(abs(xh[peak]),
              max(ONSET_FRACTION * abs(xh[peak]), ONSET_NOISE_FACTOR * noise_rms))
    start = max(0, peak - int(round(ONSET_SEARCH_S * fs)))
    above = start + np.flatnonzero(np.abs(xh[start:peak + 1]) >= thr)
    gap = int(round(ONSET_GAP_S * fs))
    onset = int(above[-1])
    for i in above[::-1]:
        if onset - i > gap:
            break
        onset = int(i)
    return onset


def response_window(fs: float) -> tuple[np.ndarray, int]:
    """The window and the sample in it where the onset goes."""
    n = int(round(WINDOW_S * fs))
    lead = int(round(LEAD_S * fs))
    rise = max(1, int(round(RISE_S * fs)))
    w = np.ones(n)
    w[:rise] = 0.5 - 0.5 * np.cos(np.pi * np.arange(rise) / rise)
    tau = (n - lead) / TAIL_DECAY
    w[lead:] = np.exp(-np.arange(n - lead) / tau)
    return w, lead


def window_spectrum(seg: np.ndarray, fs: float, w: np.ndarray) -> np.ndarray:
    """Energy spectrum of one windowed segment, counts^2 s^2 per bin."""
    return np.abs(np.fft.rfft(w * seg, NFFT) / fs) ** 2


def impact_spectrum(xh: np.ndarray, fs: float, onset: int) -> np.ndarray | None:
    w, lead = response_window(fs)
    start = onset - lead
    if start < 0 or start + w.size > xh.size:
        return None
    return window_spectrum(xh[start:start + w.size], fs, w)


def quiet_starts(n_samples: int, fs: float, event_times, settle_s: float = 0.2,
                 guard_before_s: float = 0.1, guard_after_s: float = 0.6) -> list[int]:
    """Starts of non-overlapping windows that keep clear of every event: from guard_before_s
    before an event (and a window's length more) to guard_after_s after it, which covers
    the drop stand's bounces and the ring-down."""
    n = int(round(WINDOW_S * fs))
    free = np.zeros(n_samples, dtype=bool)
    free[int(settle_s * fs):] = True
    for t in event_times:
        a = max(0, int((t - guard_before_s - WINDOW_S) * fs))
        b = min(n_samples, int((t + guard_after_s) * fs))
        free[a:b] = False
    starts, i = [], 0
    while i + n <= n_samples:
        if free[i:i + n].all():
            starts.append(i)
            i += n
        else:
            nxt = np.flatnonzero(~free[i:i + n])
            i += int(nxt[-1]) + 1
    return starts


def noise_spectra(xh: np.ndarray, fs: float, event_times) -> list[np.ndarray]:
    w, _ = response_window(fs)
    return [window_spectrum(xh[s:s + w.size], fs, w)
            for s in quiet_starts(xh.size, fs, event_times)]


# --------------------------------------------------------------------------- bands


def third_octave_bands(lo_hz: float = BAND_RANGE_HZ[0], hi_hz: float = BAND_RANGE_HZ[1]):
    """Base-2 third-octave bands with centres 1000 * 2^(k/3) from lo_hz to hi_hz: (centres,
    lower edges, upper edges)."""
    k = np.arange(int(np.floor(3 * np.log2(lo_hz / 1000) + 1e-9)),
                  int(np.ceil(3 * np.log2(hi_hz / 1000) - 1e-9)) + 1)
    centres = 1000.0 * 2.0 ** (k / 3)
    centres = centres[(centres >= lo_hz * 0.99) & (centres <= hi_hz * 1.01)]
    return centres, centres * 2 ** (-1 / 6), centres * 2 ** (1 / 6)


def band_energies(spec: np.ndarray, fs: float, bands) -> np.ndarray:
    _, lo, hi = bands
    f = np.fft.rfftfreq(NFFT, 1 / fs)
    df = fs / NFFT
    return np.array([spec[(f >= a) & (f < b)].sum() * df for a, b in zip(lo, hi, strict=True)])


# --------------------------------------------------------------------------- estimate


@dataclass
class Cell:
    """Drops of one condition at one radius: band energies, one row per drop, and the mean
    band energy of that condition's noise windows."""

    energies: np.ndarray
    noise: np.ndarray


@dataclass
class Estimate:
    h_db: np.ndarray
    ci_lo_db: np.ndarray
    ci_hi_db: np.ndarray
    per_radius_db: dict = field(default_factory=dict)
    n_ref: int = 0
    n_test: int = 0
    radii_valid: np.ndarray | None = None


def _h(e_ref, n_ref, e_test, n_test, snr_min_db):
    """H in dB from mean band energies (last axis: bands); NaN where a condition is under
    snr_min_db above its noise."""
    gate = 10 ** (snr_min_db / 10)
    ok = (e_ref >= gate * n_ref) & (e_test >= gate * n_test)
    with np.errstate(divide="ignore", invalid="ignore"):
        h = 10 * np.log10((e_test - n_test) / (e_ref - n_ref))
    return np.where(ok, h, np.nan)


def _nanmean(a, axis):
    with np.errstate(invalid="ignore"):
        valid = np.isfinite(a)
        total = np.where(valid, a, 0.0).sum(axis=axis)
        count = valid.sum(axis=axis)
        return np.where(count > 0, total / np.maximum(count, 1), np.nan)


def estimate(ref: dict, test: dict, snr_min_db: float = SNR_MIN_DB, n_boot: int = N_BOOT,
             seed: int = 0) -> Estimate | None:
    """H of test against ref, from Cells keyed by radius; only radii in both count."""
    radii = sorted(set(ref) & set(test))
    radii = [r for r in radii if len(ref[r].energies) and len(test[r].energies)]
    if not radii:
        return None
    rng = np.random.default_rng(seed)
    per_radius, boots = {}, []
    for r in radii:
        a, b = ref[r], test[r]
        per_radius[r] = _h(a.energies.mean(0), a.noise, b.energies.mean(0), b.noise,
                           snr_min_db)
        ia = rng.integers(0, len(a.energies), (n_boot, len(a.energies)))
        ib = rng.integers(0, len(b.energies), (n_boot, len(b.energies)))
        boots.append(_h(a.energies[ia].mean(1), a.noise, b.energies[ib].mean(1), b.noise,
                        snr_min_db))
    stack = np.array([per_radius[r] for r in radii])
    h = _nanmean(stack, axis=0)
    hb = _nanmean(np.array(boots), axis=0)
    with warnings.catch_warnings():  # bands below the noise in every resample are all NaN
        warnings.simplefilter("ignore", RuntimeWarning)
        lo, hi = np.nanpercentile(hb, [2.5, 97.5], axis=0)
    lo, hi = np.where(np.isfinite(h), lo, np.nan), np.where(np.isfinite(h), hi, np.nan)
    return Estimate(h_db=h, ci_lo_db=lo, ci_hi_db=hi, per_radius_db=per_radius,
                    n_ref=sum(len(ref[r].energies) for r in radii),
                    n_test=sum(len(test[r].energies) for r in radii),
                    radii_valid=np.isfinite(stack).sum(axis=0))


def tolerance(n_bands: int, tolerance_db: float = TOLERANCE_DB,
              null: Estimate | None = None) -> np.ndarray:
    """Per band: tolerance_db, raised to the bare-against-bare null test's largest |H| or
    interval bound where that is larger, since two packages cannot be told apart by less
    than the reference differs from itself."""
    tol = np.full(n_bands, float(tolerance_db))
    if null is not None:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            bound = np.nanmax(np.abs([null.h_db, null.ci_lo_db, null.ci_hi_db]), axis=0)
        tol = np.where(np.isfinite(bound), np.maximum(tol, bound), tol)
    return tol


def universality(residuals: dict, tol: np.ndarray) -> np.ndarray:
    """Per band: 1.0 where every enclosure's |R_k| is within tol, 0.0 where one is not, NaN
    where any R_k is not measured (below the noise)."""
    r = np.array([e.h_db for e in residuals.values()])
    if r.size == 0:
        return np.full(tol.shape, np.nan)
    measured = np.isfinite(r).all(axis=0)
    ok = (np.abs(np.where(np.isfinite(r), r, 0.0)) <= tol).all(axis=0)
    return np.where(measured, ok.astype(float), np.nan)


# --------------------------------------------------------------------------- correction


def load_tf(csv_path, floor: str, condition: str, excitation: str | None = None,
            reference: str = "bare") -> tuple[np.ndarray, np.ndarray]:
    """Band centres and H in dB of one transfer function from transfer_function.csv."""
    centres, h = [], []
    with Path(csv_path).open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if (row["kind"] == "transfer" and row["floor"] == floor
                    and row["condition"] == condition and row["reference"] == reference
                    and (excitation is None or row["excitation"] == excitation)):
                centres.append(float(row["band_centre_hz"]))
                h.append(float(row["h_db"]) if row["h_db"] not in ("", "nan") else np.nan)
    if not centres:
        raise KeyError(f"no transfer function for {floor} {condition} against {reference}")
    return np.array(centres), np.array(h)


def correction_fir(centres, h_db, fs: float, numtaps: int = 2047,
                   max_boost_db: float = 12.0) -> np.ndarray:
    """Linear-phase FIR whose gain is the inverse of H, interpolated in log frequency
    across the measured bands (NaN bands are bridged), ramping to 0 dB over an octave
    outside them, the boost capped at max_boost_db so bands the package nearly removes
    do not just amplify noise. Its delay is (numtaps - 1) / 2 samples; apply_correction
    removes it."""
    centres, h_db = np.asarray(centres, float), np.asarray(h_db, float)
    ok = np.isfinite(h_db)
    if not ok.any():
        return signal.unit_impulse(numtaps, "mid")
    fc = np.concatenate(([centres[ok][0] / 2], centres[ok], [centres[ok][-1] * 2]))
    g = np.concatenate(([0.0], np.clip(-h_db[ok], -max_boost_db, max_boost_db), [0.0]))
    nyq = fs / 2
    grid = np.concatenate(([0.0], np.geomspace(10.0, nyq * 0.999, 1024), [nyq]))
    gain_db = np.interp(np.log(np.maximum(grid, 1.0)), np.log(fc), g, left=0.0, right=0.0)
    return signal.firwin2(numtaps | 1, grid, 10 ** (gain_db / 20), fs=fs)


def apply_correction(x, fir: np.ndarray) -> np.ndarray:
    """x filtered by a correction_fir, with the FIR's delay removed (same length as x)."""
    return signal.fftconvolve(np.asarray(x, float), fir, mode="same")
