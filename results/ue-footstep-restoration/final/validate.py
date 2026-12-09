"""Fit and independently score symmetric FIR corrections for 48 kHz VPU recordings."""
import argparse
import csv
from functools import lru_cache
from pathlib import Path
import re
import sys

import numpy as np
from scipy import signal
from scipy.ndimage import gaussian_filter1d

from filter_core import FS, TAPS, apply, conservative_eq, design
from legacy_reference import SPAN, SPECTRUM_HZ, db, spectra, time_frequency

DAY = "2026-11-30"
WALK_DAY = "2026-10-21"
FLOORS = ("wood", "carpet")
DISTANCES = (1, 2, 3)
MOUNTS = ("module", "module-vase", "module-plant")
EDGES = np.arange(100, 201, 12.5)
MID = (EDGES[:-1] + EDGES[1:]) / 2
MASKS = np.array([(SPECTRUM_HZ >= lo) & (SPECTRUM_HZ < hi)
                  for lo, hi in zip(EDGES[:-1], EDGES[1:])])
HIGH = (SPECTRUM_HZ >= 1000) & (SPECTRUM_HZ < 8000)
NAMES = ("Raw UE", "Low-pass", "Previous filter", "Selected filter")
CANDIDATES = {
    "Low-pass": (0.0, 0.0),
    "Half inverse": (0.5, 0.0),
    "Full inverse": (1.0, 0.0),
    "Half inverse with cover pooling": (0.5, 0.25),
    "Full inverse with cover pooling": (1.0, 0.25),
}


def csv_rows(path):
    with path.open(newline="", encoding="utf-8-sig") as source:
        return list(csv.DictReader(source))


def write_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8") as destination:
        writer = csv.DictWriter(destination, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def extract(x, onsets):
    return np.asarray(x)[np.asarray(onsets, dtype=int)[:, None] + SPAN]


def quiet_windows(length, primary, events):
    # Match the signal window length and keep clear of both the event and its ring-down.
    starts = np.arange(round(.20 * FS), length - len(SPAN) + 1, round(.06 * FS))
    times = starts[:, None] / FS
    end = times + len(SPAN) / FS
    clear = ((end <= primary - .06) | (times >= primary + .48)).all(axis=1)
    clear &= ((end <= events - .04) | (times >= events + .10)).all(axis=1)
    return starts[clear] - SPAN[0]


def walk_weights(raw, analysis, impacts, transfer):
    rows = csv_rows(analysis / WALK_DAY / "walking_steps_review.csv")
    result, audit = {}, []
    for floor in FLOORS:
        by_distance = []
        for distance in DISTANCES:
            by_recording = []
            for row in rows:
                if (row["floor"] != floor or row["condition"] != "bare"
                        or float(row["radius_m"]) != distance or not row["steps_in_signal"]):
                    continue
                name = row["trial_id"]
                _, x, fs = impacts.load_trial(raw / WALK_DAY / f"{name}.json")
                require(fs == FS, f"Unexpected sample rate: {name}")
                times = [float(e["t_s"]) for e in csv_rows(analysis / WALK_DAY / f"events_{name}.csv")]
                rejected = [float(t) for t in re.findall(r"([\d.]+) s", row["not_steps_at"])]
                times = [t for t in times if all(abs(t - bad) > .015 for bad in rejected)]
                times.extend(float(t) for t in re.findall(r"([\d.]+) s", row["missed_at"]))
                require(len(times) == int(row["steps_in_signal"]), f"Step count mismatch: {name}")
                xh = transfer.highpass(x, fs)
                onsets = [transfer.find_onset(xh, fs, t) for t in sorted(times)]
                require(all(-SPAN[0] <= a < len(x) - SPAN[-1] for a in onsets), f"Step edge: {name}")
                segments = extract(x, onsets)
                # Normalize individual step powers before averaging. Loud steps cannot dominate.
                per_step = np.array([MASKS @ spectra(s[None, :]) for s in segments])
                by_recording.append((per_step / per_step.sum(axis=1, keepdims=True)).mean(axis=0))
                audit.append({"floor": floor, "distance_m": distance, "trial": name,
                              "reviewed_steps_used": len(onsets)})
            by_distance.append(np.mean(by_recording, axis=0))
        measured = np.mean(by_distance, axis=0)
        # Give every target band a vote, including bands quieter in this walking session.
        result[floor] = (measured + 1 / len(MID)) / 2
    return result, audit


def load_drops(raw, analysis, impacts, transfer):
    trials, audit = {}, []
    for floor in FLOORS:
        for distance in DISTANCES:
            for mount in ("bare", *MOUNTS):
                name = f"{floor}_{mount}_drop4in_{distance}m_01"
                meta, x, fs = impacts.load_trial(raw / DAY / f"{name}.json")
                require(fs == FS and meta["checks"]["ok"] and meta["checks"]["clipped_samples"] == 0,
                        f"Recorder check failed: {name}")
                events = csv_rows(analysis / DAY / f"events_{name}.csv")
                times = np.array([float(event["t_s"]) for event in events])
                picked = []
                for k in sorted(range(len(events)), key=lambda k: -float(events[k]["peak_db"])):
                    if all(abs(times[k] - t) >= .6 for t in picked):
                        picked.append(times[k])
                    if len(picked) == meta["impacts_made"]:
                        break
                xh = transfer.highpass(x, fs)
                onsets = [transfer.find_onset(xh, fs, t) for t in sorted(picked)]
                require(len(onsets) == 5 and all(-SPAN[0] <= a < len(x) - SPAN[-1] for a in onsets),
                        f"Drop selection failed: {name}")
                quiet = quiet_windows(len(x), np.asarray(picked), times)
                require(len(quiet) >= 3, f"Not enough quiet windows: {name}")
                raw_power = spectra(extract(x, onsets))
                quiet_band = MASKS @ spectra(extract(x, quiet))
                # Keep padding around each event so filtering is equivalent to filtering the full file.
                delay = TAPS // 2
                padded = np.pad(x, delay, mode="reflect")
                offsets = np.arange(SPAN[0], SPAN[-1] + 1 + 2 * delay)
                chunks = padded[np.asarray(onsets)[:, None] + offsets]
                trials[floor, distance, mount] = (chunks, raw_power, quiet_band)
                for t, onset in zip(sorted(picked), onsets):
                    audit.append({"trial": name, "peak_time_s": t, "onset_s": onset / FS,
                                  "quiet_windows": len(quiet)})
    return trials, audit


def response(bare, enclosed):
    b, e = MASKS @ bare[1], MASKS @ enclosed[1]
    bn, en = bare[2], enclosed[2]
    valid = (b >= 10**0.6 * bn) & (e >= 10**0.6 * en)
    values = np.full(len(MID), np.nan)
    values[valid] = db((b[valid] - bn[valid]) / (e[valid] - en[valid]))
    return values


def inverse_db(ratios, floor, distances, mount, weights, candidate):
    scale, borrow = CANDIDATES[candidate]
    rows = np.array([ratios[floor, d, mount] for d in distances])
    finite = np.isfinite(rows)
    # Require all training distances to be above the noise floor at a band.
    # Opposite signs shrink toward zero in proportion to their cancellation.
    observed = np.nansum(rows, axis=0) / len(rows)
    agreement = np.abs(observed) / np.maximum(np.nansum(abs(rows), axis=0) / len(rows), 1e-12)
    adjacent = np.array([ratios[floor, d, m] for d in distances for m in MOUNTS if m != mount])
    # Other mounts only temper the target response. They cannot introduce a correction
    # with an unmeasured sign or inflate a gain already estimated for the target mount.
    shared = np.nansum(adjacent, axis=0) / len(adjacent)
    shared = np.sign(observed) * np.clip(shared * np.sign(observed), 0, abs(observed))
    reliable = finite.all(axis=0)
    gain = scale * agreement * ((1 - borrow) * observed + borrow * shared)
    gain *= np.minimum(1, np.sqrt(weights * len(MID)))
    smooth = gaussian_filter1d(np.where(reliable, gain, 0), .75, mode="nearest")
    return np.clip(np.where(reliable, smooth, 0), -6, 3)


def build_filter(eq_db):
    grid = np.unique(np.r_[0, np.arange(1, 501), MID, FS / 2])
    lp = .5 * (1 + np.cos(np.pi * np.clip((grid - 200) / 150, 0, 1)))
    eq = np.interp(grid, np.r_[75, MID, 240], np.r_[0, eq_db, 0], left=0, right=0)
    return signal.firwin2(TAPS, grid, lp * 10 ** (eq / 20), fs=FS, window="hann", nfreqs=16385)


def output_segments(trial, taps=None):
    chunks = trial[0]
    delay = TAPS // 2
    if taps is None:
        return chunks[:, delay:-delay]
    return signal.fftconvolve(chunks, taps[None, :], mode="valid", axes=-1)


def errors(reference, actual, weights):
    delta = db(MASKS @ actual) - db(MASKS @ reference)
    total = float(db((MASKS @ actual).sum()) - db((MASKS @ reference).sum()))
    return float(weights @ abs(delta)), float(abs(delta).mean()), total


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(args.repo / "src"))
    from everyday_sensing import impacts, transfer
    from legacy_reference import trial as load_legacy, training_ratio

    raw = args.repo / "data/controlled/raw"
    analysis = args.repo / "data/controlled/analysis"
    weights, walking_audit = walk_weights(raw, analysis, impacts, transfer)
    trials, impact_audit = load_drops(raw, analysis, impacts, transfer)
    ratios = {(f, d, m): response(trials[f, d, "bare"], trials[f, d, m])
              for f in FLOORS for d in DISTANCES for m in MOUNTS}
    lowpass = build_filter(np.zeros(len(MID)))

    @lru_cache(None)
    def taps(floor, distances, mount, candidate):
        return build_filter(inverse_db(ratios, floor, distances, mount, weights[floor], candidate))

    @lru_cache(None)
    def candidate_error(floor, training, test, mount, candidate):
        ref = trials[floor, test, "bare"][1]
        trial = trials[floor, test, mount]
        actual = spectra(output_segments(trial, taps(floor, training, mount, candidate)))
        return errors(ref, actual, weights[floor])[0]

    def choose(floor, distances, mount):
        # Select on inner folds only, with a 0.15 dB preference for a simpler filter.
        selected, best = "Low-pass", np.inf
        for candidate in CANDIDATES:
            loss = np.mean([candidate_error(floor, tuple(d for d in distances if d != test),
                                            test, mount, candidate) for test in distances])
            if loss < best - .15:
                selected, best = candidate, loss
        return selected

    scores, selection, all_powers, all_tf = [], [], {}, {}
    filters = {"lowpass": lowpass}
    for floor in FLOORS:
        legacy = {d: training_ratio(
            load_legacy(raw / DAY, analysis / DAY, floor, "bare", d, impacts, transfer),
            load_legacy(raw / DAY, analysis / DAY, floor, "module", d, impacts, transfer))
                  for d in DISTANCES}
        for mount in MOUNTS:
            final = choose(floor, DISTANCES, mount)
            filters[f"{floor}_{mount}"] = taps(floor, DISTANCES, mount, final)
            selection.append({"floor": floor, "mount": mount, "held_out_m": "deployment",
                              "training_m": "1,2,3", "selected": final})
            for distance in DISTANCES:
                train = tuple(d for d in DISTANCES if d != distance)
                pick = choose(floor, train, mount)
                selection.append({"floor": floor, "mount": mount, "held_out_m": distance,
                                  "training_m": ",".join(map(str, train)), "selected": pick})
                corrected = taps(floor, train, mount, pick)
                baseline = design(conservative_eq([legacy[d] for d in train]))[1] if floor == "wood" else lowpass
                bare = trials[floor, distance, "bare"]
                ue = trials[floor, distance, mount]
                waveforms = [output_segments(bare), output_segments(ue),
                             output_segments(ue, lowpass), output_segments(ue, baseline),
                             output_segments(ue, corrected)]
                powers = np.array([spectra(block) for block in waveforms])
                f, time, reference = time_frequency(waveforms[0])
                tf = np.array([reference, *[time_frequency(block)[2] for block in waveforms[1:]]])
                roi = np.outer((f >= 100) & (f <= 200), (time >= -.02) & (time <= .12))
                active = roi & (reference >= reference[roi].max() / 100)
                all_powers[floor, distance, mount] = powers
                all_tf[floor, distance, mount] = (f, time, tf)
                for i, name in enumerate(NAMES, 1):
                    weighted, flat, energy = errors(powers[0], powers[i], weights[floor])
                    scores.append({"floor": floor, "mount": mount, "held_out_m": distance,
                                   "method": name, "walk_weighted_band_mae_db": weighted,
                                   "equal_weight_band_mae_db": flat, "total_100_200_hz_error_db": energy,
                                   "active_stft_mae_db": np.mean(abs(db(tf[i][active]) - db(reference[active]))),
                                   "high_band_vs_raw_ue_db": float(db(powers[i][HIGH].sum()) - db(powers[1][HIGH].sum())),
                                   "high_band_vs_bare_db": float(db(powers[i][HIGH].sum()) - db(powers[0][HIGH].sum()))})
    for key, coeff in filters.items():
        require(np.allclose(coeff, coeff[::-1], atol=1e-13, rtol=0), f"Asymmetric FIR: {key}")
        impulse = signal.unit_impulse(TAPS * 3, "mid")
        require(np.argmax(abs(apply(impulse, coeff))) == len(impulse) // 2, f"Time shift: {key}")
        magnitude = abs(np.fft.rfft(coeff, 262144))
        freq = np.fft.rfftfreq(262144, 1 / FS)
        require(db(magnitude[freq >= 400].max() ** 2) < -45, f"Stopband: {key}")
    out = args.output
    np.savez_compressed(out / "UE_FIR_48kHz.npz", fs_hz=FS,
                        lowpass=lowpass, **{f"{f}_module": filters[f"{f}_module"] for f in FLOORS})
    write_csv(out / "Held_Out_Metrics.csv", scores)
    write_csv(out / "Filter_Selection.csv", selection)
    write_csv(out / "Walking_Source.csv", walking_audit)
    write_csv(out / "Drop_Onsets.csv", impact_audit)
    bands = [{"floor": f, "mount": m, "distance_m": d, "band_low_hz": lo, "band_high_hz": hi,
              "walk_weight": weights[f][k], "inverse_estimate_db": r[k]}
             for (f, d, m), r in ratios.items()
             for k, (lo, hi) in enumerate(zip(EDGES[:-1], EDGES[1:]))]
    write_csv(out / "Band_Estimates.csv", bands)

    from figures import render
    render(out, scores, all_powers, all_tf, filters, weights)

    for f in FLOORS:
        for m in MOUNTS:
            chosen = [s["selected"] for s in selection if s["floor"] == f and s["mount"] == m]
            print(f, m, chosen)
            for n in NAMES:
                group = [r for r in scores if r["floor"] == f and r["mount"] == m and r["method"] == n]
                print(n, np.round([np.mean([abs(r[k]) for r in group]) for k in
                                  ("walk_weighted_band_mae_db", "equal_weight_band_mae_db",
                                   "total_100_200_hz_error_db", "active_stft_mae_db",
                                   "high_band_vs_raw_ue_db")], 3))


if __name__ == "__main__":
    main()
