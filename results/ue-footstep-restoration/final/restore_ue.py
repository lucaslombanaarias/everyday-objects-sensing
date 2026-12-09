"""Apply a calibrated universal-enclosure filter to a single-channel VPU MAT file."""
import argparse
from pathlib import Path

import numpy as np
from scipy import io

from filter_core import FS, apply

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--floor", required=True, choices=("wood", "carpet"))
    parser.add_argument("--coefficients", type=Path,
                        default=Path(__file__).with_name("UE_FIR_48kHz.npz"))
    args = parser.parse_args()
    if args.output.suffix.lower() != ".mat" or args.output.resolve() == args.input.resolve():
        parser.error("Choose a different .mat output path")
    recording = io.loadmat(args.input)
    if "fs_hz" not in recording or np.asarray(recording["fs_hz"]).size != 1:
        parser.error("The input must include a scalar fs_hz")
    if float(recording["fs_hz"].item()) != FS or "counts" not in recording:
        parser.error("The input must include counts and a nominal 48 kHz sample rate")
    counts = recording["counts"]
    if counts.ndim != 2 or min(counts.shape) != 1 or counts.size < 2 or not np.isfinite(counts).all():
        parser.error("Expected at least two finite samples in one channel")
    key = f"{args.floor}_module"
    with np.load(args.coefficients) as bank:
        if float(bank["fs_hz"].item()) != FS:
            parser.error("Filter coefficients must be designed for 48 kHz")
        filtered = apply(counts.ravel(), bank[key])
    output = {name: value for name, value in recording.items() if not name.startswith("__")}
    output["counts"] = filtered.reshape(counts.shape)
    output["ue_restoration_profile"] = key
    # Exclusive creation also protects a file that appears between argument parsing and writing.
    with args.output.open("xb") as stream:
        io.savemat(stream, output, do_compression=True)


if __name__ == "__main__":
    main()
