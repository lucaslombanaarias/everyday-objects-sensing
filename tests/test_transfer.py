import csv
import importlib.util
from pathlib import Path

import numpy as np
import pytest
from scipy import signal

from everyday_sensing import transfer as T

FS = 48000.0
_spec = importlib.util.spec_from_file_location(
    "transfer_function", Path(__file__).parents[1] / "scripts" / "transfer_function.py")
SCRIPT = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(SCRIPT)


DROP = np.random.default_rng(99).standard_normal(int(0.2 * FS)) * np.exp(
    -np.arange(int(0.2 * FS)) / (0.008 * FS))
"""One drop of the drop stand as the sensor sees it bare: broadband, decaying in 8 ms. Every
synthetic drop has this shape (the stand is repeatable), scaled by up to about 1 dB."""


def recording(rng, sos=None, at_s=1.0, amplitude=2000.0, noise=3.0, duration_s=3.0):
    """A one-drop trial: the drop (filtered by sos, the package, when given) plus sensor
    noise."""
    n = int(duration_s * FS)
    x = np.zeros(n)
    s = int(at_s * FS)
    x[s:s + DROP.size] = amplitude * 10 ** (rng.normal(0, 1.0) / 20) * DROP[:n - s]
    if sos is not None:
        x = signal.sosfilt(sos, x)
    return x + noise * rng.standard_normal(n)


def cells_for(rng, sos, n_drops=8, radii=(1.0, 2.0), amplitude=2000.0):
    bands = T.third_octave_bands()
    cells = {}
    for r in radii:
        rows, noise_rows = [], []
        for _ in range(n_drops):
            xh = T.highpass(recording(rng, sos, amplitude=amplitude / r), FS)
            onset = T.find_onset(xh, FS, 1.003)
            rows.append(T.band_energies(T.impact_spectrum(xh, FS, onset), FS, bands))
            noise_rows += [T.band_energies(s, FS, bands) for s in T.noise_spectra(xh, FS, [1.0])]
        cells[r] = T.Cell(np.array(rows), np.mean(noise_rows, axis=0))
    return cells


def true_band_gain_db(sos):
    """The package's gain per band, weighted by the drop's own spectrum."""
    _, lo, hi = T.third_octave_bands()
    f = np.fft.rfftfreq(2**17, 1 / FS)
    s = np.abs(np.fft.rfft(DROP, 2**17)) ** 2
    g = np.abs(signal.sosfreqz(sos, worN=f, fs=FS)[1]) ** 2
    return np.array([10 * np.log10((s * g)[(f >= a) & (f < b)].sum() / s[(f >= a) & (f < b)].sum())
                     for a, b in zip(lo, hi, strict=True)])


def test_bands_cover_125_hz_to_8_khz():
    centres, lo, hi = T.third_octave_bands()
    assert centres[0] == pytest.approx(125.0, rel=0.01)
    assert centres[-1] == pytest.approx(8000.0, rel=0.01)
    assert len(centres) == 19
    assert np.allclose(hi[:-1], lo[1:])


def test_window_is_flat_at_the_onset_and_ends_at_exp_minus_3():
    w, lead = T.response_window(FS)
    assert w.size == int(T.WINDOW_S * FS)
    assert w[lead] == pytest.approx(1.0)
    assert w[lead - 1] == pytest.approx(1.0)
    assert w[0] == pytest.approx(0.0)
    assert w[-1] == pytest.approx(np.exp(-T.TAIL_DECAY), rel=0.01)


def test_onset_found_within_half_a_millisecond():
    rng = np.random.default_rng(1)
    xh = T.highpass(recording(rng, at_s=1.2345), FS)
    onset = T.find_onset(xh, FS, 1.2345 + 0.004)
    assert abs(onset / FS - 1.2345) < 0.0005


def test_recovers_a_known_package_filter():
    rng = np.random.default_rng(2)
    package = signal.butter(2, 2000, "lowpass", fs=FS, output="sos")
    ref = cells_for(rng, None)
    test = cells_for(rng, package)
    est = T.estimate(ref, test, n_boot=300)
    truth = true_band_gain_db(package)
    ok = np.isfinite(est.h_db)
    assert ok.all()
    assert np.max(np.abs(est.h_db - truth)) < 0.75
    assert ((est.ci_lo_db <= truth) & (truth <= est.ci_hi_db)).mean() >= 0.9
    assert set(est.per_radius_db) == {1.0, 2.0}
    assert est.n_ref == est.n_test == 16


def test_identical_conditions_give_zero():
    rng = np.random.default_rng(3)
    est = T.estimate(cells_for(rng, None), cells_for(rng, None), n_boot=300)
    assert np.nanmax(np.abs(est.h_db)) < 0.75


def test_bands_under_the_noise_are_left_out():
    rng = np.random.default_rng(4)
    package = signal.butter(4, 500, "lowpass", fs=FS, output="sos")
    est = T.estimate(cells_for(rng, None), cells_for(rng, package, amplitude=300.0), n_boot=100)
    centres = T.third_octave_bands()[0]
    assert np.isnan(est.h_db[centres > 4000]).all()
    assert np.isfinite(est.h_db[centres < 300]).all()


def test_only_shared_radii_count():
    rng = np.random.default_rng(5)
    est = T.estimate(cells_for(rng, None, radii=(1.0, 2.0)), cells_for(rng, None, radii=(2.0,)),
                     n_boot=50)
    assert set(est.per_radius_db) == {2.0}
    assert T.estimate(cells_for(rng, None, radii=(1.0,)), cells_for(rng, None, radii=(3.0,))) \
        is None


def test_quiet_windows_keep_clear_of_events():
    n = int(3 * FS)
    starts = T.quiet_starts(n, FS, [1.0, 2.0])
    w = int(T.WINDOW_S * FS)
    for s in starts:
        a, b = s / FS, (s + w) / FS
        for t in (1.0, 2.0):
            assert b <= t - 0.1 or a >= t + 0.6
    assert starts and starts[0] >= int(0.2 * FS)


def test_universality_and_tolerance():
    def est(values):
        v = np.array(values, float)
        return T.Estimate(h_db=v, ci_lo_db=v - 0.5, ci_hi_db=v + 0.5)

    residuals = {"module-vase": est([0.5, -1.0, 4.0, np.nan]),
                 "module-plant": est([1.0, 2.5, 0.0, 0.0])}
    tol = T.tolerance(4, 3.0)
    u = T.universality(residuals, tol)
    assert u[0] == 1.0 and u[1] == 1.0 and u[2] == 0.0 and np.isnan(u[3])
    null = est([0.2, 3.8, 0.0, 0.0])
    assert T.tolerance(4, 3.0, null)[1] == pytest.approx(4.3)
    assert T.tolerance(4, 3.0, null)[0] == pytest.approx(3.0)


def test_correction_fir_undoes_the_package():
    rng = np.random.default_rng(6)
    package = signal.butter(2, 2000, "lowpass", fs=FS, output="sos")
    centres = T.third_octave_bands()[0]
    h = true_band_gain_db(package)
    fir = T.correction_fir(centres, h, FS)
    x = rng.standard_normal(int(4 * FS))
    y = T.apply_correction(signal.sosfilt(package, x), fir)
    f, px = signal.welch(x, FS, nperseg=8192)
    _, py = signal.welch(y, FS, nperseg=8192)
    for c, hc in zip(centres, h, strict=True):
        band = (f >= c * 2 ** (-1 / 6)) & (f < c * 2 ** (1 / 6))
        residual = 10 * np.log10(py[band].mean() / px[band].mean())
        if hc >= -11:  # within the 12 dB boost cap: undone
            assert residual == pytest.approx(0, abs=0.5)
        else:  # past it: left at what the cap allows
            assert residual < -1


def test_correction_boost_is_capped():
    centres = T.third_octave_bands()[0]
    h = np.full(centres.size, -30.0)
    fir = T.correction_fir(centres, h, FS, max_boost_db=12.0)
    f, g = signal.freqz(fir, worN=2**15, fs=FS)
    mid = (f > 500) & (f < 5000)
    assert 20 * np.log10(np.abs(g[mid])).max() == pytest.approx(12.0, abs=0.5)


def test_load_tf_reads_the_transfer_rows(tmp_path):
    path = tmp_path / "transfer_function.csv"
    path.write_text(
        "kind,floor,excitation,condition,reference,band_centre_hz,h_db\n"
        "transfer,wood,drop4in,module,bare,125.0,-1.5\n"
        "transfer,wood,drop4in,module,bare,157.5,nan\n"
        "residual,wood,drop4in,module-vase,module,125.0,0.3\n"
        "transfer,carpet,drop4in,module,bare,125.0,2.0\n", encoding="utf-8")
    centres, h = T.load_tf(path, "wood", "module")
    assert centres.tolist() == [125.0, 157.5]
    assert h[0] == -1.5 and np.isnan(h[1])
    with pytest.raises(KeyError):
        T.load_tf(path, "tile", "module")


def test_script_finds_the_universal_band_range(tmp_path):
    """A session as planned: bare, the module alone, the module in two enclosures and a
    second bare block. The vase adds nothing to the module; the plant adds a 6 dB dip
    from about 2 kHz. So one transfer function stands for both below that, not above."""
    from test_impacts import save

    rng = np.random.default_rng(7)
    module = signal.butter(2, 3000, "lowpass", fs=FS, output="sos")
    plant = np.vstack([module, signal.butter(2, [1800, 5000], "bandstop", fs=FS,
                                             output="sos")])
    day = tmp_path / "raw" / "2026-10-14"  # write_trial files by the recording's date
    minute = 0
    for cond, sos in [("bare", None), ("module", module), ("module-vase", module),
                      ("module-plant", plant), ("bare-2", None)]:
        save(day.parent, f"wood_{cond}_noise_01", 3.0 * rng.standard_normal(int(3 * FS)), minute,
             ["--excitation-type", "none", "--floor-material", "wood"])
        minute += 1
        for r in (1, 2):
            for n in range(1, 7):
                x = recording(rng, sos, amplitude=2000.0 / r)
                save(day.parent, f"wood_{cond}_drop4in_{r}m_{n:02d}", x, minute,
                     ["--excitation-type", "drop_stand", "--impacts", "1",
                      "--floor-material", "wood", "--distance-m", str(r),
                      "--baseline-noise-id", f"wood_{cond}_noise_01"])
                minute += 1
    SCRIPT.main([str(day), "--out", str(tmp_path / "figures")])

    with (tmp_path / "analysis" / "2026-10-14" / "transfer_function.csv").open() as f:
        rows = list(csv.DictReader(f))
    by = {(r["kind"], r["condition"], float(r["band_centre_hz"])): r for r in rows}
    assert {r["kind"] for r in rows} == {"transfer", "null", "residual"}
    low = by[("transfer", "module", 500.0)]
    assert float(low["h_db"]) == pytest.approx(0.0, abs=1.0)
    assert low["universal"] == "yes"
    assert by[("transfer", "module", 4000.0)]["universal"] == "no"
    assert by[("residual", "module-vase", 4000.0)]["within_tolerance"] == "yes"
    assert by[("residual", "module-plant", 4000.0)]["within_tolerance"] == "no"
    assert abs(float(by[("null", "bare-2", 1000.0)]["h_db"])) < 1.0
    assert (tmp_path / "figures" / "transfer_function_wood_drop4in.png").exists()


@pytest.mark.parametrize("trial_id, floor_material, expected", [
    ("wood_bare_drop4in_1m_01", "wood", ("wood", "bare", "drop4in", 1.0)),
    ("wood_module-vase_drop4in_0p5m_12", None, ("wood", "module-vase", "drop4in", 0.5)),
    ("wood_bare-2_drop4in_2m_03", "wood", ("wood", "bare-2", "drop4in", 2.0)),
    ("wood_module-vase_drop4in_noise_01", "wood", ("wood", "module-vase", "noise", None)),
    ("carpet_enclosed_noise_01", "carpet", ("carpet", "enclosed", "noise", None)),
    # 2026-11-12 put the excitation first: "control" is not a floor
    ("control_disk_carpet_1m_01", "carpet", None),
    ("enclosed toilet behind seat_1m_01", None, None),  # 2026-11-11: spaces
    ("toilet_base_ice_01", "toilet", None),  # no radius: not a floor trial
    ("Base_noise_01", None, None),
])
def test_trial_names(trial_id, floor_material, expected):
    got = SCRIPT.parse_id(trial_id, {"floor_material": floor_material})
    if expected is None:
        assert got is None
    else:
        assert (got["floor"], got["cond"], got["kind"], got["radius"]) == expected


def test_several_drops_in_one_recording_leave_out_the_bounces():
    def imp(t, db):
        return {"t_s": t, "levels_db": {"det": db}}

    old = SCRIPT.impacts.DETECT
    SCRIPT.impacts.DETECT = "det"
    try:
        # 2026-11-30 wood_module_drop4in_3m_01: the second hit is louder than the drop
        found = [imp(1.27, 25), imp(1.53, 27), imp(3.74, 26), imp(6.12, 29), imp(8.07, 25),
                 imp(10.28, 27), imp(13.26, 17)]
        meta = {"impacts_made": 5, "excitation": {"type": "ball_drop"}}
        got = [i["t_s"] for i in SCRIPT.chosen_drops(meta, {"impacts": found}, [])]
    finally:
        SCRIPT.impacts.DETECT = old
    assert got == [1.53, 3.74, 6.12, 8.07, 10.28]
