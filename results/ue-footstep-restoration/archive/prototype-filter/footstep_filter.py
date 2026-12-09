"""Offline UE footstep filtering. Run with --help for MAT-file usage."""
import argparse
from pathlib import Path

import numpy as np
from scipy import io, signal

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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="48 kHz recording MAT file with counts and fs_hz")
    parser.add_argument("output", type=Path, help="New MAT file for the filtered recording")
    parser.add_argument("--floor", required=True, choices=("wood", "carpet"))
    parser.add_argument("--method", default="combined", choices=("combined", "lowpass"))
    parser.add_argument("--coefficients", type=Path, default=Path(__file__).with_name("ue_filter_48kHz.npz"))
    args = parser.parse_args()
    if args.output.suffix.lower() != ".mat" or args.output.resolve() == args.input.resolve():
        parser.error("Output must be a different .mat file")
    if args.output.exists():
        parser.error("Choose a new output filename")
    recording = io.loadmat(args.input)
    if float(np.squeeze(recording["fs_hz"])) != FS:
        parser.error("Expected a nominal 48 kHz recording")
    original = recording["counts"]
    if original.ndim != 2 or min(original.shape) != 1:
        parser.error("Expected one channel in counts")
    with np.load(args.coefficients) as coefficients:
        key = "lowpass" if args.method == "lowpass" else args.floor
        corrected = apply(original.ravel(), coefficients[key])
    output = {key: value for key, value in recording.items() if not key.startswith("__")}
    output["counts"] = corrected.reshape(original.shape)
    io.savemat(args.output, output, do_compression=True, appendmat=False)


if __name__ == "__main__":
    main()
