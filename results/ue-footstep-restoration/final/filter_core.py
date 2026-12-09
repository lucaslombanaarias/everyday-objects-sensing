"""Shared FIR filtering and the previous project filter design."""

import numpy as np
from scipy import signal

PASSBAND_HZ = 200.0
STOPBAND_HZ = 350.0
EQ_HZ = np.array([125.0, 1000 * 2**(-8 / 3), 1000 * 2**(-7 / 3)])
GAIN_LIMIT_DB = 3.0
SHRINK = 0.5
TAPS = 4097
FS = 48000.0


def conservative_eq(measured_db):
    """Use half the inverse gain only where all training distances agree in sign."""
    measured_db = np.asarray(measured_db, float)
    valid = np.isfinite(measured_db).all(axis=0)
    consistent = (measured_db > 0).all(axis=0) | (measured_db < 0).all(axis=0)
    result = np.zeros(len(EQ_HZ))
    keep = valid & consistent
    result[keep] = np.clip(
        -SHRINK * measured_db[:, keep].mean(axis=0), -GAIN_LIMIT_DB, GAIN_LIMIT_DB
    )
    return result


def design(eq_db):
    """Create symmetric 48 kHz FIRs for low-pass alone and low-pass with EQ."""
    eq_db = np.asarray(eq_db, float)
    if eq_db.shape != EQ_HZ.shape or not np.isfinite(eq_db).all():
        raise ValueError("Expected three finite EQ gains")
    grid = np.unique(np.r_[0, np.arange(1, 501), EQ_HZ, FS / 2])
    transition = np.clip((grid - PASSBAND_HZ) / (STOPBAND_HZ - PASSBAND_HZ), 0, 1)
    lp = 0.5 * (1 + np.cos(np.pi * transition))
    eq = np.interp(grid, np.r_[90, EQ_HZ, 260], np.r_[0, eq_db, 0], left=0, right=0)
    kwargs = dict(fs=FS, window="hann", nfreqs=16385)
    return (
        signal.firwin2(TAPS, grid, lp, **kwargs),
        signal.firwin2(TAPS, grid, lp * 10 ** (eq / 20), **kwargs),
    )


def apply(samples, coefficients):
    """Centered offline filtering with symmetric FIR and reflective end padding."""
    x = np.asarray(samples, dtype=float)
    taps = np.asarray(coefficients, dtype=float)
    if x.ndim != 1 or x.size < 2:
        raise ValueError("Expected a one-dimensional recording with at least two samples")
    delay = (len(taps) - 1) // 2
    padded = np.pad(x, (delay, delay), mode="reflect")
    return signal.fftconvolve(padded, taps, mode="valid")
