"""Enclosure transfer function: each sensor package against the bare sensor, per band.

    python scripts/transfer_function.py data/controlled/raw/<date>
        [--reference bare] [--module module] [--null bare-2] [--tolerance-db 3]

Trials must be named <floor>_<condition>_<excitation>_<radius>m_<nn>, with noise baselines
<floor>_<condition>_<excitation>_noise_<nn> (what the dashboard gives with the ID prefix
<floor>_<condition>_<excitation>) or <floor>_<condition>_noise_<nn>; others are skipped, and
so is a trial whose floor differs from its sidecar's floor_material. A condition is lower
case letters and digits, words joined by hyphens:

- bare (the reference): the sensor alone on the floor;
- module: the universal module alone; module-<enclosure> (module-vase, module-plant, ...):
  the module set snugly into that enclosure;
- bare-2: a second bare block, recorded last, as the null test;
- enclosed: an older pocket enclosure, as on 2026-10-18 and 2026-10-21.

For every floor and excitation it writes, per third-octave band from 125 Hz to 8 kHz
(see everyday_sensing.transfer for the method):

- transfer: H of every condition against the reference, with a 95% bootstrap interval and
  the value at each radius. H(module against bare) is the universal transfer function.
- null: H(bare-2 against bare), the measurement's own error, when there is a bare-2 block.
- residual: R_k = H(module-k against module) for every module-k, and whether |R_k| is within
  the tolerance (tolerance_db, raised to the null test's bound where that is larger). The
  module's transfer rows say in which bands one transfer function stands for every
  enclosure (universal = yes); where it does not, use that enclosure's own transfer row.

Which impacts: for one-drop trials (impacts_made 1) the strongest event, which is the drop;
otherwise the events tagged true_impact if any are; for drops (drop_stand or ball_drop) with
N made, the N strongest events at least 0.6 s apart, which leaves out the bounces; else every
event not at an edge or tagged walk_in_out, other_noise or unknown. Steps and stomps give a
transfer function too, but they are not a repeatable excitation, so the drops are the
measurement and the rest a check.

Writes transfer_function.csv to the folder's analysis outputs and
transfer_function_<floor>_<excitation>.png to figures/<date>/.
"""

import argparse
import csv
import re
from collections import defaultdict
from pathlib import Path

import matplotlib
import matplotlib.ticker
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from everyday_sensing import impacts  # noqa: E402
from everyday_sensing import transfer as T  # noqa: E402

SURFACE = "#fcfcfb"
TEXT = "#0b0b0b"
TEXT_2 = "#52514e"
MUTED = "#8a8985"
GRID = "#e6e5e1"
BLUE = "#2a78d6"
CONDITION_COLORS = ("#eb6834", "#1f9e74", "#8a5cd0", "#c9962a", "#d2508c", "#4a4a48")
"""Orange first, as in the other bare-against-enclosed figures; bare is always blue."""

plt.rcParams.update({
    "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
    "axes.edgecolor": MUTED, "axes.labelcolor": TEXT_2, "xtick.color": TEXT_2,
    "ytick.color": TEXT_2, "text.color": TEXT, "axes.grid": True, "grid.color": GRID,
    "grid.linewidth": 0.8, "axes.spines.top": False, "axes.spines.right": False,
    "font.size": 9,
})

ID = re.compile(r"^(?P<floor>[a-z]+)_(?P<cond>[a-z0-9]+(?:-[a-z0-9]+)*)_(?P<kind>[a-z0-9]+?)"
                r"(?:_(?P<radius>[0-9p]+)m|_(?P<noise>noise))?_(?P<n>\d+)$")
EXCLUDED_TAGS = ("walk_in_out", "other_noise", "unknown")
DROP_GAP_S = 0.6
"""Drops in one recording are at least this far apart. A bounce or a second hit of a hand
dropped object comes 0.25 to 0.45 s after its drop (2026-11-30), so of events closer than
this only the strongest is a drop."""
DROP_EXCITATIONS = ("drop_stand", "ball_drop")


def parse_id(trial_id: str, meta: dict | None = None) -> dict | None:
    """Floor, condition, excitation and radius from a trial ID, or None if it does not
    follow the scheme (or names a floor other than the sidecar's floor_material)."""
    m = ID.match(trial_id)
    if not m:
        return None
    noise = m["kind"] == "noise" or m["noise"] is not None
    if (noise and m["radius"] is not None) or (not noise and m["radius"] is None):
        return None
    floor = (meta or {}).get("floor_material")
    if floor and floor.strip().lower() != m["floor"]:
        return None
    radius = None if m["radius"] is None else float(m["radius"].replace("p", "."))
    kind = "noise" if noise else m["kind"]
    return {"floor": m["floor"], "cond": m["cond"], "kind": kind, "radius": radius}


def chosen_drops(meta: dict, result: dict, events: list[dict]) -> list[dict]:
    """The impacts of one trial that stand for the excitation (see the module docstring)."""
    found = result["impacts"]
    if not found:
        return []
    if meta.get("impacts_made") == 1:
        return [max(found, key=lambda i: i["levels_db"][impacts.DETECT])]
    by_time = {round(float(e["t_s"]), 3): e for e in events}
    tagged = [i for i in found
              if (by_time.get(round(i["t_s"], 3)) or {}).get("annotation") == "true_impact"]
    if tagged:
        return tagged
    made = meta.get("impacts_made")
    if made and made > 1 and (meta.get("excitation") or {}).get("type") in DROP_EXCITATIONS:
        return strongest_separated(found, made)
    keep = []
    for imp in found:
        e = by_time.get(round(imp["t_s"], 3))
        if e and (e["flag"] == "edge" or e["annotation"] in EXCLUDED_TAGS):
            continue
        keep.append(imp)
    return keep


def strongest_separated(found: list[dict], n: int) -> list[dict]:
    """The n strongest impacts no two closer than DROP_GAP_S, in time order: several drops in
    one recording, without their bounces (the edge flag does not matter here: the window
    only needs 2 ms before an impact and 50 ms after it)."""
    picked = []
    for imp in sorted(found, key=lambda i: -i["levels_db"][impacts.DETECT]):
        if all(abs(imp["t_s"] - p["t_s"]) >= DROP_GAP_S for p in picked):
            picked.append(imp)
        if len(picked) == n:
            break
    return sorted(picked, key=lambda i: i["t_s"])


def collect(folder: Path):
    """Band energies of every chosen impact, per (floor, excitation, condition) and radius,
    and of every quiet window, per (floor, condition)."""
    bands = T.third_octave_bands()
    trials = impacts.analyze_folder(folder)
    analysis = impacts.analysis_folder(folder)
    drops = defaultdict(lambda: defaultdict(list))
    noise = defaultdict(list)
    trial_ids = defaultdict(set)
    skipped, missed = [], 0
    for t in trials:
        meta = t["meta"]
        key = parse_id(meta["trial_id"], meta)
        if key is None:
            skipped.append(meta["trial_id"])
            continue
        _, x, fs = impacts.load_trial(folder / f"{meta['trial_id']}.json")
        xh = T.highpass(x, fs)
        if t["result"] is None:  # a noise-only trial: its own false alarms stay out
            found = impacts.find_impacts(x, fs, t["noise_baseline"])["impacts"]
        else:
            found = t["result"]["impacts"]
        quiet = T.noise_spectra(xh, fs, [i["t_s"] for i in found])
        noise[(key["floor"], key["cond"])] += [T.band_energies(s, fs, bands) for s in quiet]
        if t["result"] is None:
            continue
        events_csv = analysis / f"events_{meta['trial_id']}.csv"
        events = impacts.read_events(events_csv) if events_csv.exists() else []
        cell = drops[(key["floor"], key["kind"], key["cond"])][key["radius"]]
        for imp in chosen_drops(meta, t["result"], events):
            onset = T.find_onset(xh, fs, imp["t_s"])
            spec = None if onset is None else T.impact_spectrum(xh, fs, onset)
            if spec is None:
                missed += 1
                continue
            cell.append(T.band_energies(spec, fs, bands))
            trial_ids[(key["floor"], key["kind"], key["cond"])].add(meta["trial_id"])
    if skipped:
        print(f"skipped {len(skipped)} trials not named <floor>_<condition>_...: "
              + ", ".join(skipped))
    if missed:
        print(f"{missed} impacts too close to the start or end of their recording for a window")
    return drops, noise, trial_ids


def cells_of(drops, noise, floor, kind, cond) -> dict:
    nz = noise.get((floor, cond))
    if not nz:
        return {}
    n = np.mean(nz, axis=0)
    return {r: T.Cell(np.array(rows), n) for r, rows in drops[(floor, kind, cond)].items() if rows}


def fmt(v, nd=2):
    return "" if v is None or not np.isfinite(v) else round(float(v), nd)


def rows_for(kind_label, floor, kind, cond, ref, est, bands, extra=None):
    centres, lo, hi = bands
    out = []
    for i, c in enumerate(centres):
        per_r = " ".join(f"{r:g}m:{v[i]:+.1f}" for r, v in sorted(est.per_radius_db.items())
                         if np.isfinite(v[i]))
        row = {"kind": kind_label, "floor": floor, "excitation": kind, "condition": cond,
               "reference": ref, "band_centre_hz": round(float(c), 1),
               "band_lo_hz": round(float(lo[i]), 1), "band_hi_hz": round(float(hi[i]), 1),
               "h_db": fmt(est.h_db[i]), "ci_lo_db": fmt(est.ci_lo_db[i]),
               "ci_hi_db": fmt(est.ci_hi_db[i]),
               "radii_valid": f"{int(est.radii_valid[i])}/{len(est.per_radius_db)}",
               "per_radius_db": per_r, "n_reference_impacts": est.n_ref,
               "n_condition_impacts": est.n_test, "tolerance_db": "", "within_tolerance": "",
               "universal": ""}
        if extra:
            row.update(extra(i))
        out.append(row)
    return out


def yes_no(v):
    return "" if not np.isfinite(v) else ("yes" if v else "no")


def analyse(drops, noise, trial_ids, args):
    bands = T.third_octave_bands()
    rows, figures = [], []
    for floor, kind in sorted({(f, k) for f, k, _ in drops}):
        conds = sorted({c for f, k, c in drops if (f, k) == (floor, kind)})
        ref = cells_of(drops, noise, floor, kind, args.reference)
        if not ref:
            print(f"{floor} {kind}: no {args.reference} trials (or no noise windows), skipped")
            continue
        results = {}
        for c in conds:
            if c == args.reference:
                continue
            est = T.estimate(ref, cells_of(drops, noise, floor, kind, c), seed=args.seed)
            if est is not None:
                results[c] = est
        null = results.pop(args.null, None)
        module = cells_of(drops, noise, floor, kind, args.module)
        residuals = {}
        if module:
            for c in conds:
                if c.startswith(f"{args.module}-"):
                    est = T.estimate(module, cells_of(drops, noise, floor, kind, c),
                                     seed=args.seed)
                    if est is not None:
                        residuals[c] = est
        tol = T.tolerance(len(bands[0]), args.tolerance_db, null)
        universal = T.universality(residuals, tol) if residuals else None

        for c, est in results.items():
            extra = None
            if c == args.module and universal is not None:
                def extra(i, u=universal, tol=tol):
                    return {"tolerance_db": fmt(tol[i]), "universal": yes_no(u[i])}
            rows += rows_for("transfer", floor, kind, c, args.reference, est, bands, extra)
        if null is not None:
            rows += rows_for("null", floor, kind, args.null, args.reference, null, bands)
        for c, est in residuals.items():
            def extra(i, e=est, tol=tol):
                v = e.h_db[i]
                return {"tolerance_db": fmt(tol[i]),
                        "within_tolerance": yes_no(abs(v) <= tol[i] if np.isfinite(v)
                                                   else np.nan)}
            rows += rows_for("residual", floor, kind, c, args.module, est, bands, extra)
        if results or residuals:
            figures.append((floor, kind, results, null, residuals, tol, universal))
            report(floor, kind, results, null, residuals, universal, trial_ids, args, bands)
    return rows, figures


def report(floor, kind, results, null, residuals, universal, trial_ids, args, bands):
    print(f"\n{floor}, {kind}: H against {args.reference}, dB (95% interval); "
          "blank = under the noise")
    cols = {**{c: e for c, e in results.items()},
            **({f"{args.null} (null)": null} if null is not None else {}),
            **{f"R {c}": e for c, e in residuals.items()}}
    for c, e in cols.items():
        name = c.removeprefix("R ").removesuffix(" (null)")
        ref = args.module if c.startswith("R ") else args.reference
        print(f"  {c}: {e.n_test} impacts in {len(trial_ids[(floor, kind, name)])} trials "
              f"against {e.n_ref} {ref} impacts, radii "
              + ", ".join(f"{r:g} m" for r in sorted(e.per_radius_db)))
    print("  band Hz  " + "".join(f"{c:>22s}" for c in cols)
          + ("   universal" if universal is not None else ""))
    for i, centre in enumerate(bands[0]):
        cells = []
        for e in cols.values():
            if np.isfinite(e.h_db[i]):
                cells.append(f"{e.h_db[i]:+6.1f} ({e.ci_lo_db[i]:+.1f},{e.ci_hi_db[i]:+.1f})")
            else:
                cells.append("")
        u = "" if universal is None else f"   {yes_no(universal[i]) or '-'}"
        print(f"  {centre:7.0f}  " + "".join(f"{c:>22s}" for c in cells) + u)


def plot(floor, kind, results, null, residuals, tol, universal, args, out: Path) -> Path:
    centres = T.third_octave_bands()[0]
    n_panels = 2 if residuals else 1
    fig, axes = plt.subplots(n_panels, 1, figsize=(7.2, 3.2 * n_panels), dpi=150,
                             squeeze=False, sharex=True)
    ax = axes[0][0]
    ax.axhline(0, color=BLUE, linewidth=1.2, label=f"{args.reference} (reference)")
    if null is not None:
        ax.fill_between(centres, null.ci_lo_db, null.ci_hi_db, color=BLUE, alpha=0.12,
                        linewidth=0, label=f"{args.null} against {args.reference} (null test)")
    for j, (c, e) in enumerate(results.items()):
        color = CONDITION_COLORS[j % len(CONDITION_COLORS)]
        x = centres * 2 ** ((j - (len(results) - 1) / 2) * 0.04)
        ax.errorbar(x, e.h_db, yerr=[e.h_db - e.ci_lo_db, e.ci_hi_db - e.h_db], fmt="o-",
                    color=color, markersize=3.5, linewidth=1.4, capsize=2,
                    label=f"{c} ({e.n_test} impacts)")
        for v in e.per_radius_db.values():
            ax.plot(x, v, linestyle="none", marker=".", markersize=3, color=color, alpha=0.45)
    ax.set_ylabel(f"H against {args.reference} (dB)")
    ax.set_title("Line: all radii; dots: each radius; bars: 95% interval; "
                 "gaps: under the noise", loc="left", fontsize=8, color=TEXT_2)
    ax.legend(fontsize=7, frameon=False, loc="best")
    if residuals:
        ax2 = axes[1][0]
        ax2.fill_between(centres, -tol, tol, color=GRID, alpha=0.8, linewidth=0,
                         label="tolerance")
        ax2.axhline(0, color=MUTED, linewidth=1)
        for j, (c, e) in enumerate(residuals.items()):
            color = CONDITION_COLORS[(j + 1) % len(CONDITION_COLORS)]
            ax2.errorbar(centres, e.h_db, yerr=[e.h_db - e.ci_lo_db, e.ci_hi_db - e.h_db],
                         fmt="o-", color=color, markersize=3.5, linewidth=1.4, capsize=2,
                         label=c)
        if universal is not None:
            yes = np.where(universal == 1.0)[0]
            ax2.plot(centres[yes], np.full(yes.size, ax2.get_ylim()[1]), "v", color=TEXT,
                     markersize=4, linestyle="none", label="universal in this band")
        ax2.set_ylabel(f"R against {args.module} (dB)")
        ax2.set_title("Each enclosure against the module alone", loc="left", fontsize=9)
        ax2.legend(fontsize=7, frameon=False, loc="best")
    axes[-1][0].set_xscale("log")
    axes[-1][0].set_xlim(centres[0] / 1.2, centres[-1] * 1.2)
    ticks = [125, 250, 500, 1000, 2000, 4000, 8000]
    axes[-1][0].set_xticks(ticks, [f"{t:g}" if t < 1000 else f"{t / 1000:g}k" for t in ticks])
    axes[-1][0].xaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
    axes[-1][0].set_xlabel("third-octave band centre (Hz)")
    fig.suptitle(f"Transfer function against the {args.reference} sensor, {floor}, {kind}",
                 x=0.01, ha="left", fontsize=12)
    fig.tight_layout()
    path = out / f"transfer_function_{floor}_{kind}.png"
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", type=Path, help="a raw/<date> folder of trials")
    parser.add_argument("--reference", default="bare")
    parser.add_argument("--module", default="module")
    parser.add_argument("--null", default="bare-2")
    parser.add_argument("--tolerance-db", type=float, default=T.TOLERANCE_DB)
    parser.add_argument("--seed", type=int, default=0, help="bootstrap seed")
    parser.add_argument("--out", type=Path, help="default: figures/<date> next to raw/")
    args = parser.parse_args(argv)
    drops, noise, trial_ids = collect(args.folder)
    rows, figures = analyse(drops, noise, trial_ids, args)
    if not rows:
        raise SystemExit(f"no floor and excitation has both {args.reference} trials and "
                         "another condition")
    csv_path = impacts.analysis_folder(args.folder) / "transfer_function.csv"
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"\n{csv_path}")
    out = args.out or (args.folder.parent.parent / "figures" / args.folder.name
                       if args.folder.parent.name == "raw" else args.folder / "figures")
    out.mkdir(parents=True, exist_ok=True)
    for fig in figures:
        print(plot(*fig, args, out))


if __name__ == "__main__":
    main()
