"""tools/module_check: N different cells in parallel with the equations of the platform's plant, the comparison metrics
and the command line. Made-up cell files and synthetic records only (engine/plant/m50t_s5.json is the one file of the
repository used): no measured module record is read here.

What is held, with the tolerance asserted and the difference reached on the day the test was written (2026-11-29,
Python 3.12, numpy 2.5):

* identical tables with random deviations and no link: terminal voltage, cell currents and cell SOCs of
  ``ParallelGroup`` against ``Pack(cell, 1, N)`` at every sample of a random current with rests, for N = 1, 4 and 9:
  asserted 1e-12 (V, A, SOC), reached 0 (the same bits), with and without the hysteresis model;
* closed forms: the split of resistive cells (asserted 1e-12 A, reached 4e-14), the ladder against a linear system
  written out here (1e-12, reached 5e-14), one cell with constant tables against the exact solution of its RC pairs
  and its hysteresis (1e-10 V, reached 4e-16), two resistive cells against the exponential they follow (1e-4 A at a
  sub-step of 0.002 s, reached 3.1e-5 A, and half of that at 0.001 s);
* four different made-up cells, with and without links, against an integration of the cell equations written here
  (Runge-Kutta, np.interp): asserted 1e-6 V and 2e-4 A at a sub-step of 0.01 s, reached 9.6e-8 V and 2.2e-5 A without
  links and 1.9e-7 V and 3.3e-5 A with links, twice that at 0.02 s (at the platform's 0.002 s: 1.9e-8 V and
  3.8e-8 V);
* the same cells: halving the sub-step from 0.002 s to 0.001 s moves the terminal voltage by less than 1e-6 V
  (reached 1.0e-8 V over 40 s) and from 0.1 s to 0.05 s by less than 5e-6 V (reached 1.1e-6 V over 240 s);
* the input current: on a synthetic record whose module current is wrong by a factor in the discharge and whose
  branch sensors read 1.5 % high, the sum of the branch currents with the charge balance of the charge steps gives
  the factor 1 / 1.015 (asserted 1e-12, reached 2.2e-16) and the metrics of a run with a correct module current
  (voltage: asserted 1e-9 mV, reached 1.2e-13 mV; branch currents: asserted 1e-9 A, reached 1.9e-14 A).
"""

import csv
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from bms_core.pyengine.cells import load_cell
from bms_core.pyengine.pack import DT_MAX_S, Pack

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "tools" / "module_check"
S5 = ROOT / "engine" / "plant" / "m50t_s5.json"
sys.path.insert(0, str(TOOLS))
import group_model as gm  # noqa: E402
import metrics as mt  # noqa: E402
import run_check as rc  # noqa: E402

EQUAL = 1e-12                    # ParallelGroup against Pack: V, A and SOC


# ----------------------------------------------------------------------------------------------- made-up cells
def cell_file(folder: Path, name: str, *, capacity_ah, soc_bp, ocv, r0, rc_pairs=(), hysteresis=None) -> Path:
    """A cell file of the plant's form from made-up tables (one temperature column)."""
    d = {"capacity_ah": float(capacity_ah), "soc_bp": [float(x) for x in soc_bp], "temp_bp_k": [298.15],
         "ocv_v": [float(x) for x in ocv], "r0_ohm": [float(x) for x in r0], "n_rc": len(rc_pairs)}
    if rc_pairs:
        d["r_rc_ohm"] = [[float(x) for x in r] for r, _ in rc_pairs]
        d["tau_rc_s"] = [[float(x) for x in tau] for _, tau in rc_pairs]
    if hysteresis is not None:
        d["hysteresis"] = hysteresis
    path = Path(folder) / f"{name}.json"
    path.write_text(json.dumps(d), encoding="utf-8")
    return path


def made_up(folder: Path, name: str, capacity_ah: float, ocv_offset_v: float, r0_ohm: float, points: int,
            hysteresis=None) -> Path:
    """A made-up cell with a rising OCV curve, R0 and two RC pairs that change with the SOC, on ``points``
    breakpoints (cells with different numbers of breakpoints sit side by side in one group)."""
    s = np.linspace(0.0, 1.0, points)
    return cell_file(folder, name, capacity_ah=capacity_ah, soc_bp=s,
                     ocv=3.2 + 0.9 * s + 0.1 * np.tanh(8.0 * (s - 0.1)) + ocv_offset_v,
                     r0=r0_ohm * (1.0 + 0.4 * (1.0 - s) ** 2),
                     rc_pairs=((0.012 * (1.0 + 0.5 * (1.0 - s)), 25.0 * (1.0 + 0.3 * s)),
                               (0.020 * (1.0 + 0.5 * (1.0 - s)), 400.0 * (1.0 + 0.3 * s))),
                     hysteresis=hysteresis)


def plain_cell(folder: Path, name: str, capacity_ah: float, ocv0_v: float, slope_v: float, r0_ohm: float,
               rc_pairs=(), hysteresis=None) -> Path:
    """A cell whose OCV is a straight line over the SOC and whose other values do not depend on the SOC."""
    return cell_file(folder, name, capacity_ah=capacity_ah, soc_bp=[0.0, 1.0], ocv=[ocv0_v, ocv0_v + slope_v],
                     r0=[r0_ohm, r0_ohm], rc_pairs=tuple(([r, r], [tau, tau]) for r, tau in rc_pairs),
                     hysteresis=hysteresis)


def load(path: Path):
    return load_cell(Path(path).stem, path)


FOUR = ((4.6, 0.000, 0.022, 7), (4.8, 0.008, 0.026, 9), (5.0, -0.006, 0.030, 11), (5.2, 0.003, 0.035, 13))


@pytest.fixture(scope="module")
def four(tmp_path_factory):
    """Four different made-up cells (capacity, OCV offset, R0, number of breakpoints): their files and tables."""
    folder = tmp_path_factory.mktemp("cells")
    files = [made_up(folder, f"cell_{k + 1}", *spec) for k, spec in enumerate(FOUR)]
    return files, [load(p) for p in files]


def random_profile(rng, n: int):
    """A current with rests at sample times of random spacing (never a multiple of the sub-step)."""
    t = np.concatenate([[0.0], np.cumsum(rng.uniform(0.2, 1.6, n - 1))])
    cur = rng.uniform(-20.0, 12.0, n)
    cur[rng.random(n) < 0.3] = 0.0
    return t, cur


def drive_pack(pack: Pack, t, cur):
    """The plant itself, driven as the engine drives it: the outputs of a sample, then the span to the next."""
    v, ic, soc = [], [], []
    for k in range(t.size):
        vg, i, s = pack.group_out(float(cur[k]))
        v.append(float(vg[0]))
        ic.append(i[0].copy())
        soc.append(s[0].copy())
        if k < t.size - 1:
            pack.advance(float(cur[k]), float(t[k + 1] - t[k]))
    return np.array(v), np.array(ic), np.array(soc)


def largest(a, b) -> float:
    return float(np.max(np.abs(np.asarray(a) - np.asarray(b))))


# ----------------------------------------------------------------------------------------------- against the plant
@pytest.mark.parametrize("n, dt_max, samples", [(4, DT_MAX_S, 28), (4, 0.05, 160), (9, 0.05, 60), (1, 0.05, 60)])
def test_identical_tables_with_deviations_give_the_numbers_of_the_plant(n, dt_max, samples):
    """N cells of the S5 stage with random deviations of all five kinds and no link, a random current with rests:
    the terminal voltage, the N cell currents and the N SOCs at every sample, and the RC voltages and charges at the
    end, against ``Pack(cell, 1, N)`` driven with the same calls: four cells at the platform's sub-step and at a
    coarser one, nine cells (numpy sums eight or more values in another order than fewer) and one cell. Asserted
    within 1e-12; reached 0 in every case."""
    rng = np.random.default_rng(20261129)
    cell = load_cell("S5", S5)
    dev = {key: rng.uniform(-4.0, 4.0, n) for key in gm.DEVIATION_KEYS}
    soc0 = rng.uniform(0.35, 0.65, n)
    t, cur = random_profile(rng, samples)
    pack = Pack(cell, 1, n, soc0=soc0.reshape(1, n), hyst0=np.zeros((1, n)),
                deviation={k: v.reshape(1, n) for k, v in dev.items()}, temperature_k=298.15, dt_max=dt_max)
    v, ic, soc = drive_pack(pack, t, cur)
    group = gm.ParallelGroup([cell] * n, soc0=soc0, deviation=dev, dt_max=dt_max)
    sim = gm.simulate(group, t, cur)
    assert np.count_nonzero(cur == 0.0) >= 3 and np.count_nonzero(cur) >= 3          # rests and loads both
    assert largest(sim.v_term_v, v) <= EQUAL
    assert largest(sim.i_cell_a, ic) <= EQUAL
    assert largest(sim.soc, soc) <= EQUAL
    assert largest(sim.v_cell_v, np.repeat(v[:, None], n, axis=1)) <= EQUAL        # no link: one voltage
    assert largest(group.v1, pack.v1[0]) <= EQUAL and largest(group.v2, pack.v2[0]) <= EQUAL
    assert largest(group.q / group.Q, pack.q[0] / pack.Q[0]) <= EQUAL
    assert n == 1 or np.ptp(ic, axis=1).max() > 0.1                                # the deviations do split the current
    # the platform's pack behind the calls of the group is that pack
    wrapped = gm.simulate(gm.PlatformGroup(cell, n, soc0=soc0, deviation=dev, dt_max=dt_max), t, cur)
    assert np.array_equal(wrapped.v_term_v, v) and np.array_equal(wrapped.i_cell_a, ic)
    assert np.array_equal(wrapped.soc, soc) and np.array_equal(wrapped.v_cell_v, np.repeat(v[:, None], n, axis=1))


@pytest.mark.parametrize("rate", [30.0, "table"])
def test_identical_tables_with_hysteresis_give_the_numbers_of_the_plant(tmp_path, rate):
    """The same with a made-up cell that has the one-state hysteresis, with one rate and with a rate table (the plant
    then reads the rate at the SOC in the middle of a sub-step), from different hysteresis states per cell."""
    rng = np.random.default_rng(7)
    points = 9
    s = np.linspace(0.0, 1.0, points)
    hyst = {"model": "oneStateModel", "max_v": (0.03 + 0.05 * (1.0 - s)).tolist(), "instantaneous_v": 0,
            "rate": 30.0 if rate == 30.0 else (20.0 + 40.0 * s).tolist(), "initial_state": 0.4}
    cell = load(made_up(tmp_path, "hyst", 4.9, 0.0, 0.027, points, hysteresis=hyst))
    assert cell.has_hysteresis
    n = 3
    dev = {key: rng.uniform(-3.0, 3.0, n) for key in gm.DEVIATION_KEYS}
    soc0, h0 = rng.uniform(0.3, 0.7, n), rng.uniform(-1.0, 1.0, n)
    t, cur = random_profile(rng, 120)
    pack = Pack(cell, 1, n, soc0=soc0.reshape(1, n), hyst0=h0.reshape(1, n),
                deviation={k: v.reshape(1, n) for k, v in dev.items()}, temperature_k=298.15, dt_max=0.05)
    v, ic, soc = drive_pack(pack, t, cur)
    group = gm.ParallelGroup([cell] * n, soc0=soc0, hyst0=h0, deviation=dev, dt_max=0.05)
    sim = gm.simulate(group, t, cur)
    assert largest(sim.v_term_v, v) <= EQUAL and largest(sim.i_cell_a, ic) <= EQUAL and largest(sim.soc, soc) <= EQUAL
    assert largest(group.h, pack.h[0]) <= EQUAL
    assert largest(group.h, h0) > 0.05                                              # the states did move
    # without a state given, a group starts from the state of the cell file, as the engine starts the plant
    assert np.array_equal(gm.ParallelGroup([cell] * n, soc0=0.5).h, np.full(n, 0.4))
    assert np.array_equal(gm.PlatformGroup(cell, n, soc0=0.5).pack.h, np.full((1, n), 0.4))


def test_every_cell_is_looked_up_in_its_own_table(tmp_path):
    """Cells with 3, 6 and 11 breakpoints in one group. The source voltage and the R0 of every cell, recovered from
    what the group answers to two currents, are those of its own table: linear between its breakpoints and held
    beyond its ends (np.interp on the file's numbers)."""
    files = [made_up(tmp_path, "a", 4.6, 0.00, 0.022, 3), made_up(tmp_path, "b", 4.9, 0.01, 0.027, 6),
             made_up(tmp_path, "c", 5.2, -0.01, 0.033, 11)]
    cells = [load(p) for p in files]
    for soc0 in ([-0.05, 0.37, 1.08], [0.5, 0.0, 1.0], [0.999, 0.21, 0.5], [0.5, 0.2, 0.9]):
        group = gm.ParallelGroup(cells, soc0=soc0)
        va, ia, _, soc = group.outputs(6.0)
        vb, ib, _, _ = group.outputs(-9.0)
        r0 = (va - vb) / (ia - ib)
        e = va - r0 * ia
        assert np.array_equal(soc, np.asarray(soc0, float) * group.Q / group.Q)
        for k, p in enumerate(files):
            d = json.loads(p.read_text(encoding="utf-8"))
            assert e[k] == pytest.approx(np.interp(soc0[k], d["soc_bp"], d["ocv_v"]), abs=1e-9)
            assert r0[k] == pytest.approx(np.interp(soc0[k], d["soc_bp"], d["r0_ohm"]), abs=1e-9)


# ----------------------------------------------------------------------------------------------- closed forms
RESISTIVE = ((4.0, 3.60, 0.5, 0.020), (4.5, 3.55, 0.6, 0.030), (5.0, 3.70, 0.4, 0.025))    # Ah, V, V per SOC, Ohm


def test_resistive_cells_split_the_current_by_the_closed_form(tmp_path):
    """Three cells without RC pairs, with different OCV and R0, no link: v = (I + sum e_k / r_k) / sum 1 / r_k and
    i_k = (v - e_k) / r_k."""
    cells = [load(plain_cell(tmp_path, f"r{k}", *spec)) for k, spec in enumerate(RESISTIVE)]
    soc0 = np.array([0.5, 0.6, 0.4])
    e = np.array([3.60 + 0.5 * 0.5, 3.55 + 0.6 * 0.6, 3.70 + 0.4 * 0.4])
    r = np.array([0.020, 0.030, 0.025])
    group = gm.ParallelGroup(cells, soc0=soc0)
    for total in (-15.0, 0.0, 7.5):
        v = (total + np.sum(e / r)) / np.sum(1.0 / r)
        vt, ic, vc, soc = group.outputs(total)
        assert vt == pytest.approx(v, abs=1e-12)
        assert largest(ic, (v - e) / r) <= 1e-12
        assert largest(vc, v) <= 1e-12 and largest(soc, soc0) <= 1e-15
        assert ic.sum() == pytest.approx(total, abs=1e-12)
    # at rest the cell with the higher OCV charges the others
    assert group.outputs(0.0)[1][1] < 0 < group.outputs(0.0)[1][0]


def test_a_ladder_splits_the_current_by_its_linear_system(tmp_path):
    """The same three cells with a link of 4 mOhm between neighbours, cell 1 at the terminals. The unknowns are
    i1, i2, i3 and the terminal voltage vt; the link between positions 1 and 2 carries i2 + i3, the one between 2 and
    3 carries i3:
        e1 + r1 i1 = vt
        e2 + r2 i2 = vt - link (i2 + i3)
        e3 + r3 i3 = vt - link (i2 + i3) - link i3
        i1 + i2 + i3 = I"""
    cells = [load(plain_cell(tmp_path, f"r{k}", *spec)) for k, spec in enumerate(RESISTIVE)]
    e1, e2, e3 = 3.60 + 0.5 * 0.5, 3.55 + 0.6 * 0.6, 3.70 + 0.4 * 0.4
    r1, r2, r3 = 0.020, 0.030, 0.025
    link = 0.004
    group = gm.ParallelGroup(cells, soc0=[0.5, 0.6, 0.4], link_ohm=link)
    for total in (-15.0, 0.0, 7.5):
        a = np.array([[r1, 0.0, 0.0, -1.0],
                      [0.0, r2 + link, link, -1.0],
                      [0.0, link, r3 + 2.0 * link, -1.0],
                      [1.0, 1.0, 1.0, 0.0]])
        i1, i2, i3, v = np.linalg.solve(a, np.array([-e1, -e2, -e3, total]))
        vt, ic, vc, _ = group.outputs(total)
        assert vt == pytest.approx(v, abs=1e-12)
        assert largest(ic, [i1, i2, i3]) <= 1e-12
        assert largest(vc, [v, v - link * (i2 + i3), v - link * (i2 + i3) - link * i3]) <= 1e-12
        assert largest(vc, np.array([e1, e2, e3]) + np.array([r1, r2, r3]) * ic) <= 1e-12
        # the function behind it gives the same for the same branches
        v2, i2nd = gm.split_current([e1, e2, e3], [r1, r2, r3], total, link)
        assert v2 == pytest.approx(v, abs=1e-12) and largest(i2nd, ic) <= 1e-12


def test_one_cell_with_constant_tables_follows_its_exact_solution(tmp_path):
    """One cell whose RC values and hysteresis values do not depend on the SOC and whose OCV is a straight line: a
    held current has an exact answer, v = OCV(soc) + R0 i + v1 + v2 + h Mmax with
    v_j(t) = v_j(0) e^(-t / tau_j) + R_j i (1 - e^(-t / tau_j)) and h(t) = s + (h(0) - s) e^(-rate |i| t / Q),
    s = sign(i). The update is exact per sub-step, so the answer does not depend on the sub-step (here 0.7 s, which
    divides neither span)."""
    q, ocv0, slope, r0 = 2.0 * 3600.0, 3.2, 0.8, 0.030
    (r1, tau1), (r2, tau2) = (0.015, 12.0), (0.025, 150.0)
    mmax, rate, h0, soc0 = 0.02, 30.0, 0.3, 0.5
    cell = load(plain_cell(tmp_path, "exact", 2.0, ocv0, slope, r0, rc_pairs=((r1, tau1), (r2, tau2)),
                           hysteresis={"model": "oneStateModel", "max_v": mmax, "instantaneous_v": 0, "rate": rate,
                                       "initial_state": h0}))
    i_a, t_a, i_b, t_b = -6.0, 40.0, 4.0, 25.0
    sim = gm.simulate(gm.ParallelGroup([cell], soc0=soc0, dt_max=0.7), [0.0, t_a, t_a + t_b], [i_a, i_b, 0.0])

    def rc_step(v, r, tau, i, t):
        return v * np.exp(-t / tau) + r * i * (1.0 - np.exp(-t / tau))

    def h_step(h, i, t):
        return np.sign(i) + (h - np.sign(i)) * np.exp(-rate * abs(i) * t / q)

    s_a = soc0 + i_a * t_a / q
    s_b = s_a + i_b * t_b / q
    v1_a, v2_a, h_a = rc_step(0.0, r1, tau1, i_a, t_a), rc_step(0.0, r2, tau2, i_a, t_a), h_step(h0, i_a, t_a)
    v1_b, v2_b, h_b = rc_step(v1_a, r1, tau1, i_b, t_b), rc_step(v2_a, r2, tau2, i_b, t_b), h_step(h_a, i_b, t_b)
    expected = [ocv0 + slope * soc0 + h0 * mmax + r0 * i_a,                         # the instant the load comes on
                ocv0 + slope * s_a + v1_a + v2_a + h_a * mmax + r0 * i_b,           # the current of row 1 flows already
                ocv0 + slope * s_b + v1_b + v2_b + h_b * mmax]
    assert largest(sim.v_term_v, expected) <= 1e-10
    assert largest(sim.soc[:, 0], [soc0, s_a, s_b]) <= 1e-13
    assert largest(sim.i_cell_a[:, 0], [i_a, i_b, 0.0]) <= 1e-12                    # one cell carries the group current


def test_two_resistive_cells_follow_the_exponential_of_their_closed_form(tmp_path):
    """Two cells without RC pairs, OCV_k = a_k + b_k soc_k, from different SOCs under a held current I. With
    x = OCV_2 - OCV_1: i_1 = (x + r_2 I) / (r_1 + r_2) and dx/dt = -lam x + mu, lam = (b_1 / Q_1 + b_2 / Q_2) /
    (r_1 + r_2), mu = I (b_2 / Q_2 - (b_1 / Q_1 + b_2 / Q_2) r_2 / (r_1 + r_2)), so x(t) = mu / lam +
    (x(0) - mu / lam) e^(-lam t). The update linearises the OCV over a sub-step (a backward step for x), so the
    difference to the closed form shrinks with the sub-step: below 1e-4 A at 0.002 s, and half of that at 0.001 s.
    (A cell file without RC pairs gets two pairs of 1e-7 Ohm from the reader; against 0.2 and 0.3 Ohm they move a
    current by less than 1e-6 A here.)"""
    q1, q2 = 0.005 * 3600.0, 0.006 * 3600.0
    (a1, b1, r1), (a2, b2, r2) = (3.0, 1.0, 0.2), (3.1, 0.8, 0.3)
    cells = [load(plain_cell(tmp_path, "x1", 0.005, a1, b1, r1)), load(plain_cell(tmp_path, "x2", 0.006, a2, b2, r2))]
    s1, s2, total = 0.6, 0.4, -0.5
    t = np.arange(0.0, 12.5, 0.5)
    c = b1 / q1 + b2 / q2
    lam = c / (r1 + r2)
    mu = total * (b2 / q2 - c * r2 / (r1 + r2))
    x0 = (a2 + b2 * s2) - (a1 + b1 * s1)
    x = mu / lam + (x0 - mu / lam) * np.exp(-lam * t)
    i1 = (x + r2 * total) / (r1 + r2)
    assert abs(i1[0] - i1[-1]) > 0.3 and 1.0 / lam < 6.0                           # a transient inside the 12 s
    err = {}
    for dt_max in (0.002, 0.001):
        sim = gm.simulate(gm.ParallelGroup(cells, soc0=[s1, s2], dt_max=dt_max), t, np.full(t.size, total))
        err[dt_max] = largest(sim.i_cell_a[:, 0], i1)
        assert largest(sim.i_cell_a.sum(axis=1), total) <= 1e-12
        assert np.all((sim.soc > 0.0) & (sim.soc < 1.0))
    assert err[0.002] < 1e-4
    assert 1.8 < err[0.002] / err[0.001] < 2.2


# ----------------------------------------------------------------------------------------------- links
def test_no_link_and_a_vanishing_link_are_the_group_without_links(four):
    """``link_ohm = 0`` is the group without links, bit for bit, and the linear system of the ladder with a link
    that vanishes (1e-13 Ohm) gives the closed form of the group without links within 1e-9 (V, A)."""
    _files, cells = four
    t = np.arange(0.0, 31.0, 1.0)
    cur = np.where((t >= 5) & (t < 20), -24.0, 0.0)
    soc0 = gm.initial_soc(cells, 3.95)
    plain = gm.simulate(gm.ParallelGroup(cells, soc0=soc0, dt_max=0.05), t, cur)
    zero = gm.simulate(gm.ParallelGroup(cells, soc0=soc0, dt_max=0.05, link_ohm=0.0), t, cur)
    tiny = gm.simulate(gm.ParallelGroup(cells, soc0=soc0, dt_max=0.05, link_ohm=1e-13), t, cur)
    for name in ("v_term_v", "i_cell_a", "v_cell_v", "soc"):
        assert np.array_equal(getattr(plain, name), getattr(zero, name)), name
        assert largest(getattr(plain, name), getattr(tiny, name)) <= 1e-9, name
    e, z = np.array([3.9, 3.8, 3.85, 3.95]), np.array([0.02, 0.03, 0.025, 0.035])
    v0, i0 = gm.split_current(e, z, -18.0, 0.0)
    v1, i1 = gm.split_current(e, z, -18.0, 1e-13)
    assert v1 == pytest.approx(v0, abs=1e-9) and largest(i0, i1) <= 1e-9


@pytest.mark.parametrize("link_ohm", [0.0, 0.0015])
def test_the_cell_currents_always_sum_to_the_group_current(four, link_ohm):
    """At every sample of a run with loads, rests and a charge, with and without links; with links the cell
    voltages fall along the ladder by the link drops: v_k = v_term - link * (S_2 + ... + S_k)."""
    _files, cells = four
    t = np.arange(0.0, 61.0, 1.0)
    cur = np.zeros(t.size)
    cur[5:25], cur[35:50] = -28.0, 11.0
    sim = gm.simulate(gm.ParallelGroup(cells, soc0=gm.initial_soc(cells, 3.9), dt_max=0.05, link_ohm=link_ohm), t, cur)
    assert largest(sim.i_cell_a.sum(axis=1), cur) <= 1e-11
    beyond = np.cumsum(sim.i_cell_a[:, ::-1], axis=1)[:, ::-1]                      # S_m: the current of cells m..N
    drops = link_ohm * np.concatenate([np.zeros((t.size, 1)), np.cumsum(beyond[:, 1:], axis=1)], axis=1)
    assert largest(sim.v_cell_v, sim.v_term_v[:, None] - drops) <= 1e-12
    assert np.all((sim.soc >= 0.0) & (sim.soc <= 1.0))


def test_with_equal_cells_and_a_link_the_cell_at_the_terminals_carries_the_most():
    """Four equal S5 cells at one SOC with 2 mOhm between neighbours: at the start of a discharge the share falls
    from position 1 to position 4, and without the link it is a quarter each."""
    cell = load_cell("S5", S5)
    _v, ic, vc, _ = gm.ParallelGroup([cell] * 4, soc0=0.6, link_ohm=0.002).outputs(-20.0)
    assert ic[0] == ic.min() and np.all(np.diff(ic) > 0) and np.all(ic < 0)        # -charge: cell 1 discharges most
    assert ic[0] / -20.0 > 0.25 > ic[3] / -20.0
    assert np.all(np.diff(vc) > 0)                                                  # the far cells sag less
    _v, even, _, _ = gm.ParallelGroup([cell] * 4, soc0=0.6).outputs(-20.0)
    assert largest(even, -5.0) <= 1e-12


# ----------------------------------------------------------------------------------------------- four different cells
def test_four_different_cells_run_and_the_sub_step_is_small_enough(four):
    """Four made-up cells that differ in capacity, OCV offset, R0 and breakpoints, from one rested voltage through
    two loads, a charge and rests. The SOCs stay in [0, 1], the currents sum to the group current, and the result does
    not hang on the sub-step: halving it from 0.1 s to 0.05 s moves the terminal voltage by less than 5e-6 V (reached
    1.1e-6 V; currents 1.9e-4 A), from 0.05 s to 0.025 s by half of that (the update is of first order), and halving
    the platform's 0.002 s to 0.001 s by less than 1e-6 V over the first load (reached 1.0e-8 V; currents 2.2e-6 A)."""
    _files, cells = four
    t = np.arange(0.0, 241.0, 1.0)
    cur = np.zeros(t.size)
    cur[10:70], cur[100:130], cur[150:200] = -19.0, 9.5, -30.0
    soc0 = gm.initial_soc(cells, 3.95)
    assert np.ptp(soc0) > 0.005                                                     # different cells, different SOCs
    runs = {dt: gm.simulate(gm.ParallelGroup(cells, soc0=soc0, dt_max=dt), t, cur) for dt in (0.1, 0.05, 0.025)}
    sim = runs[0.025]
    assert np.all(np.isfinite(sim.v_term_v)) and np.all((sim.soc >= 0.0) & (sim.soc <= 1.0))
    assert largest(sim.i_cell_a.sum(axis=1), cur) <= 1e-11
    assert np.ptp(sim.i_cell_a[20]) > 1.0                                           # the cells do not share equally
    coarse, fine = largest(runs[0.1].v_term_v, runs[0.05].v_term_v), largest(runs[0.05].v_term_v, runs[0.025].v_term_v)
    assert coarse < 5e-6
    assert 1.6 < coarse / fine < 2.4
    assert largest(runs[0.1].i_cell_a, runs[0.05].i_cell_a) < 1e-3
    short = slice(0, 41)                                                            # 10 s of rest and 30 s of load
    a = gm.simulate(gm.ParallelGroup(cells, soc0=soc0, dt_max=DT_MAX_S), t[short], cur[short])
    b = gm.simulate(gm.ParallelGroup(cells, soc0=soc0, dt_max=DT_MAX_S / 2.0), t[short], cur[short])
    assert largest(a.v_term_v, b.v_term_v) < 1e-6
    assert largest(a.i_cell_a, b.i_cell_a) < 1e-4


def reference_run(files, soc0, t, cur, link_ohm=0.0, h=0.05):
    """The cell equations integrated another way, with nothing of the tool: classical Runge-Kutta steps of at most
    ``h`` on dsoc/dt = i / Q and tau dv/dt = R i - v, the currents of an instant from the node equations written out
    with loops, and every table through np.interp on the numbers of its cell file. The current of a sample is held to
    the next one. Returns terminal voltage, cell currents, cell voltages and SOCs at the sample times."""
    tabs = [json.loads(Path(p).read_text(encoding="utf-8")) for p in files]
    n = len(tabs)
    q = np.array([3600.0 * d["capacity_ah"] for d in tabs])

    def table(name, s, row=None):
        return np.array([np.interp(s[k], d["soc_bp"], d[name] if row is None else d[name][row])
                         for k, d in enumerate(tabs)])

    def split(x, total):
        s, v1, v2 = x
        e, r0 = table("ocv_v", s) + v1 + v2, table("r0_ohm", s)
        a, b = np.zeros((n + 1, n + 1)), np.zeros(n + 1)
        for k in range(n):                                 # cell k + 1: e + r0 i = vt - the drops of the links before
            a[k, k] += r0[k]
            for m in range(1, k + 1):                      # the link between the positions m and m + 1 ...
                for j in range(m, n):                      # ... carries the current of the cells beyond it
                    a[k, j] += link_ohm
            a[k, n], b[k] = -1.0, -e[k]
        a[n, :n], b[n] = 1.0, total
        sol = np.linalg.solve(a, b)
        return sol[n], sol[:n], e + r0 * sol[:n]

    def rate(x, total):
        s, v1, v2 = x
        i = split(x, total)[1]
        return np.array([i / q, (table("r_rc_ohm", s, 0) * i - v1) / table("tau_rc_s", s, 0),
                         (table("r_rc_ohm", s, 1) * i - v2) / table("tau_rc_s", s, 1)])

    x = np.array([np.asarray(soc0, dtype=float), np.zeros(n), np.zeros(n)])
    v, ic, vc, soc = [], [], [], []
    for k in range(t.size):
        vt, i, vcell = split(x, cur[k])
        v.append(vt)
        ic.append(i)
        vc.append(vcell)
        soc.append(x[0].copy())
        if k < t.size - 1:
            steps = max(1, int(np.ceil((t[k + 1] - t[k]) / h - 1e-9)))
            dt = (t[k + 1] - t[k]) / steps
            for _ in range(steps):
                k1 = rate(x, cur[k])
                k2 = rate(x + 0.5 * dt * k1, cur[k])
                k3 = rate(x + 0.5 * dt * k2, cur[k])
                k4 = rate(x + dt * k3, cur[k])
                x = x + dt / 6.0 * (k1 + 2.0 * k2 + 2.0 * k3 + k4)
    return np.array(v), np.array(ic), np.array(vc), np.array(soc)


@pytest.mark.parametrize("link_ohm", [0.0, 0.0015])
def test_four_different_cells_follow_an_independent_integration_of_the_cell_equations(four, link_ohm):
    """The case the tool is made for and the plant gives no reference for: a table set per cell, with and without
    links. The reference is ``reference_run`` above (another integrator, another table lookup, the node equations
    written out; halving its own step moves it by 3e-15 V). The group differs from it by the first-order error of
    its sub-step: asserted below 1e-6 V, 2e-4 A and 1e-6 of SOC at a sub-step of 0.01 s, and twice that at 0.02 s
    (reached at 0.01 s: 9.6e-8 V and 2.2e-5 A without links, 1.9e-7 V and 3.3e-5 A with links; at the platform's
    0.002 s a fifth of that)."""
    files, cells = four
    t = np.arange(0.0, 41.0, 1.0)
    cur = np.zeros(t.size)
    cur[3:23], cur[28:36] = -19.0, 9.5
    soc0 = gm.initial_soc(cells, 3.95)
    reference = reference_run(files, soc0, t, cur, link_ohm)
    assert np.ptp(reference[1][10]) > 1.5 and largest(reference[1].sum(axis=1), cur) <= 1e-11
    err = {}
    for dt_max in (0.02, 0.01):
        sim = gm.simulate(gm.ParallelGroup(cells, soc0=soc0, link_ohm=link_ohm, dt_max=dt_max), t, cur)
        err[dt_max] = [largest(got, want) for got, want in zip((sim.v_term_v, sim.i_cell_a, sim.v_cell_v, sim.soc),
                                                               reference)]
    assert err[0.01][0] < 1e-6 and err[0.01][1] < 2e-4 and err[0.01][2] < 1e-6 and err[0.01][3] < 1e-6
    assert 1.8 < err[0.02][0] / err[0.01][0] < 2.2 and 1.8 < err[0.02][1] / err[0.01][1] < 2.2


def test_the_current_of_a_sample_is_held_to_the_next_sample(tmp_path):
    """Zero-order hold: the charge between two samples is the current of the earlier one times the time between
    them, two samples at one time advance nothing, and the voltage of a row already holds the R0 step to its own
    current."""
    cell = load(plain_cell(tmp_path, "hold", 2.0, 3.2, 0.8, 0.030))
    t = np.array([0.0, 10.0, 10.0, 25.0, 30.0])
    cur = np.array([-4.0, 0.0, 6.0, -2.0, 0.0])
    sim = gm.simulate(gm.ParallelGroup([cell], soc0=0.5, dt_max=0.5), t, cur)
    expected = 0.5 + np.concatenate([[0.0], np.cumsum(cur[:-1] * np.diff(t))]) / 7200.0
    assert largest(sim.soc[:, 0], expected) <= 1e-13
    assert sim.soc[2, 0] == sim.soc[1, 0]
    assert sim.v_term_v[2] - sim.v_term_v[1] == pytest.approx(0.030 * 6.0, abs=1e-9)
    with pytest.raises(gm.GroupError):
        gm.simulate(gm.ParallelGroup([cell], soc0=0.5), [0.0, 2.0, 1.0], [0.0, 0.0, 0.0])
    with pytest.raises(gm.GroupError):
        gm.simulate(gm.ParallelGroup([cell], soc0=0.5), [0.0, 1.0], [0.0])


# ----------------------------------------------------------------------------------------------- start of a run
def test_the_rest_voltage_helper_inverts_the_ocv_table(four, tmp_path):
    """SOC -> rest voltage of the model -> SOC gives the SOC back (1e-10) on the S5 table and on made-up tables, a
    voltage beyond the table is clamped to its end, and a group started from one rested voltage rests: its terminals
    show that voltage and no current flows between its cells."""
    cell = load_cell("S5", S5)
    rng = np.random.default_rng(3)
    for s in np.concatenate([cell.soc_bp, rng.uniform(0.0, 1.0, 40)]):
        v = gm.ParallelGroup([cell], soc0=s).outputs(0.0)[0]
        assert gm.soc_from_rest_voltage(cell, v) == pytest.approx(s, abs=1e-10)
    ocv = cell.column(298.15)[:, 0]
    assert gm.soc_from_rest_voltage(cell, ocv[0] - 0.2) == 0.0
    assert gm.soc_from_rest_voltage(cell, ocv[-1] + 0.2) == 1.0
    # the OCV deviation of a cell moves its curve, and the helper follows it
    assert gm.soc_from_rest_voltage(cell, 1.01 * float(np.interp(0.4, cell.soc_bp, ocv)), ocv_pct=1.0) == \
        pytest.approx(0.4, abs=1e-10)

    _files, cells = four
    for v_rest in (3.55, 3.95, 4.12):
        soc0 = gm.initial_soc(cells, v_rest)
        assert np.all((soc0 > 0.0) & (soc0 < 1.0)) and len(set(np.round(soc0, 6))) == 4
        vt, ic, vc, _ = gm.ParallelGroup(cells, soc0=soc0).outputs(0.0)
        assert vt == pytest.approx(v_rest, abs=1e-12) and largest(ic, 0.0) <= 1e-9 and largest(vc, v_rest) <= 1e-12
    dev = {"ocv_pct": [0.5, -0.5, 0.2, 0.0]}
    soc0 = gm.initial_soc(cells, 3.9, deviation=dev)
    assert gm.ParallelGroup(cells, soc0=soc0, deviation=dev).outputs(0.0)[0] == pytest.approx(3.9, abs=1e-12)

    # a table whose rest voltage does not rise has no inverse
    flat = load(cell_file(tmp_path, "flat", capacity_ah=5.0, soc_bp=[0.0, 0.5, 1.0], ocv=[3.0, 3.6, 3.6],
                          r0=[0.03, 0.03, 0.03]))
    with pytest.raises(gm.GroupError):
        gm.soc_from_rest_voltage(flat, 3.5)


def test_with_hysteresis_the_helper_inverts_the_branch_of_the_start_state(tmp_path):
    """A cell with the one-state hysteresis rests on OCV + h * Mmax. The helper inverts that curve for the state the
    group starts from: the state of the cell file when none is given (here -1, the discharge branch), else the given
    one; the two branches give different SOCs for one voltage."""
    s = np.linspace(0.0, 1.0, 6)
    hyst = {"model": "oneStateModel", "max_v": (0.02 + 0.03 * s).tolist(), "instantaneous_v": 0, "rate": 25.0,
            "initial_state": -1.0}
    cell = load(made_up(tmp_path, "branch", 5.0, 0.0, 0.03, 6, hysteresis=hyst))
    for soc in (0.13, 0.5, 0.88):
        v_low = gm.ParallelGroup([cell], soc0=soc).outputs(0.0)[0]                 # h = -1 from the file
        v_high = gm.ParallelGroup([cell], soc0=soc, hyst0=0.6).outputs(0.0)[0]
        assert v_high > v_low
        assert gm.soc_from_rest_voltage(cell, v_low) == pytest.approx(soc, abs=1e-10)
        assert gm.soc_from_rest_voltage(cell, v_high, hyst_state=0.6) == pytest.approx(soc, abs=1e-10)
        assert gm.soc_from_rest_voltage(cell, v_low, hyst_state=1.0) < soc - 0.01
        assert gm.initial_soc([cell, cell], v_high, hyst0=[0.6, 0.6])[1] == pytest.approx(soc, abs=1e-10)


def test_the_tables_are_read_at_the_temperature_of_the_group(tmp_path, synthetic):
    """A made-up cell whose OCV and R0 differ between 0 and 40 degC. The group, the platform's pack behind it and the
    rest-voltage helper read the tables at the temperature they are given (linear between the columns, held beyond
    them; 25 degC when none is given), and the command line passes its --temperature-c on."""
    path = tmp_path / "warm.json"
    path.write_text(json.dumps({"capacity_ah": 5.0, "soc_bp": [0.0, 0.5, 1.0], "temp_bp_k": [273.15, 313.15],
                                "ocv_v": [[3.0, 3.1], [3.6, 3.7], [4.1, 4.2]],
                                "r0_ohm": [[0.05, 0.03], [0.04, 0.02], [0.04, 0.02]], "n_rc": 0}), encoding="utf-8")
    cell = load(path)
    for kelvin, ocv, r0 in ((293.15, 3.65, 0.03), (298.15, 3.6625, 0.0275), (250.0, 3.6, 0.04), (330.0, 3.7, 0.02)):
        for group in (gm.ParallelGroup([cell], soc0=0.5, temperature_k=kelvin),
                      gm.PlatformGroup(cell, 1, soc0=0.5, temperature_k=kelvin)):
            assert group.outputs(0.0)[0] == pytest.approx(ocv, abs=1e-12)
            assert group.outputs(10.0)[0] - group.outputs(0.0)[0] == pytest.approx(10.0 * r0, abs=1e-12)
        assert gm.soc_from_rest_voltage(cell, ocv, temperature_k=kelvin) == pytest.approx(0.5, abs=1e-12)
    assert gm.ParallelGroup([cell], soc0=0.5).outputs(0.0)[0] == pytest.approx(3.6625, abs=1e-12)
    assert gm.soc_from_rest_voltage(cell, 3.65) == pytest.approx(0.5 * (3.65 - 3.0625) / 0.6, abs=1e-12)
    assert gm.initial_soc([cell, cell], 3.65, temperature_k=293.15)[1] == pytest.approx(0.5, abs=1e-12)

    out = tmp_path / "out"
    limits = tmp_path / "limits.json"
    limits.write_text(json.dumps({"limits": {}}), encoding="utf-8")
    code = rc.main(["--record", str(synthetic["record"]), "--cells", *[str(path)] * 4, "--criteria", str(limits),
                    "--out", str(out), "--dt-max", "0.5", "--temperature-c", "20"])
    assert code == 0                                                                # no criterion: nothing is outside
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    start = int(np.flatnonzero(synthetic["step"] == 5)[0]) - 1
    expected = gm.soc_from_rest_voltage(cell, float(synthetic["v"][start]), temperature_k=293.15)
    assert report["inputs"]["temperature_c"] == 20.0 and report["metrics"]["start"]["soc"] == [expected] * 4
    assert report["verdicts"] == {} and report["summary"] == {"within": 0, "outside": 0, "not assessable": 0}
    assert abs(expected - gm.soc_from_rest_voltage(cell, float(synthetic["v"][start]))) > 0.005


def test_a_group_refuses_what_the_plant_refuses_and_values_it_cannot_use(four, tmp_path):
    _files, cells = four
    inst = load(made_up(tmp_path, "inst", 5.0, 0.0, 0.03, 5, hysteresis={
        "model": "oneStateModel", "max_v": 0.02, "instantaneous_v": 0.005, "rate": 20.0, "initial_state": 0.0}))
    with pytest.raises(gm.GroupError, match="instantaneous"):
        gm.ParallelGroup([inst], soc0=0.5)
    for kwargs in ({"soc0": [0.5, 0.5]}, {"soc0": 0.5, "link_ohm": -0.001}, {"soc0": 0.5, "dt_max": 0.0},
                   {"soc0": 0.5, "hyst0": 1.5}, {"soc0": 0.5, "deviation": {"r0_pct": [1.0, 2.0]}},
                   {"soc0": 0.5, "deviation": {"resistance_pct": 1.0}}, {"soc0": 0.5, "deviation": {"rc_pct": -100.0}},
                   {"soc0": float("nan")}):
        with pytest.raises(gm.GroupError):
            gm.ParallelGroup(cells, **kwargs)
    with pytest.raises(gm.GroupError):
        gm.ParallelGroup([], soc0=0.5)
    no_r0 = load(cell_file(tmp_path, "no_r0", capacity_ah=5.0, soc_bp=[0.0, 1.0], ocv=[3.0, 4.0], r0=[0.03, 0.0]))
    with pytest.raises(gm.GroupError, match="positive"):
        gm.ParallelGroup([no_r0], soc0=0.5)
    # a deviation is a scalar for every cell, or one value per cell, also in the 1 x N shape the plant takes
    a = gm.ParallelGroup(cells, soc0=0.5, deviation={"r0_pct": 2.0, "capacity_pct": [[1.0, 2.0, 3.0, 4.0]]})
    assert np.allclose(a.f_r0, 1.02)
    assert np.allclose(a.Q, 3600.0 * np.array([4.6, 4.8, 5.0, 5.2]) * [1.01, 1.02, 1.03, 1.04])


# ----------------------------------------------------------------------------------------------- metrics
def test_voltage_metrics_per_soc_bin_leave_out_a_bin_with_less_than_60_s():
    """Samples of 1 s with a known error per SOC bin. The seconds of a bin are the forward steps of its samples: 30 s
    in [0.6, 0.7) and 48 s in [0.3, 0.4) (49 samples, the last of the record stands for no time) are left out, 61 s
    and exactly 60 s are assessed."""
    t = np.arange(0.0, 200.0)
    soc = np.concatenate([np.full(30, 0.62), np.full(61, 0.55), np.full(60, 0.45), np.full(49, 0.35)])
    err_mv = np.concatenate([np.full(30, 9.0), np.full(61, 2.0), np.tile([4.0, -4.0], 30), np.full(49, -7.0)])
    v_meas = np.full(200, 3.7)
    v_sim = v_meas + 1e-3 * err_mv
    bins = mt.voltage_by_soc_bin(t, v_sim, v_meas, soc)
    assert [b["soc_lo"] for b in bins] == [0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9]
    assert [b["soc_hi"] for b in bins] == [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0]
    assert [b["n"] for b in bins] == [0, 0, 0, 49, 60, 61, 30, 0, 0, 0]
    assert [b["seconds"] for b in bins] == [0, 0, 0, 48, 60, 61, 30, 0, 0, 0]
    assert [b["assessed"] for b in bins] == [False, False, False, False, True, True, False, False, False, False]
    assert bins[5]["rmse_mv"] == pytest.approx(2.0) and bins[5]["max_abs_mv"] == pytest.approx(2.0)
    assert bins[5]["mean_mv"] == pytest.approx(2.0)                                 # simulated minus measured
    assert bins[4]["rmse_mv"] == pytest.approx(4.0) and bins[4]["mean_mv"] == pytest.approx(0.0, abs=1e-9)
    assert bins[6]["rmse_mv"] is None and "fewer than 60 s" in bins[6]["not_assessable"]
    assert bins[3]["rmse_mv"] is None and bins[0]["not_assessable"] == "no sample in the bin"
    worst = mt.worst_bin(bins)
    assert worst["n_assessed"] == 2 and worst["rmse_mv"] == pytest.approx(4.0)
    assert mt.worst_bin(bins, (0.5, 0.9))["rmse_mv"] == pytest.approx(2.0)
    upper = mt.worst_bin(bins, (0.6, 0.9))
    assert upper["rmse_mv"] is None and upper["n_assessed"] == 0 and "no SOC bin" in upper["not_assessable"]

    # over a mask: all samples, and the first 100 (the forward step of sample 99 leaves the mask and is not counted)
    whole = mt.voltage_error(v_sim, v_meas, None, t)
    assert whole["n"] == 200 and whole["seconds"] == 199.0
    assert whole["rmse_mv"] == pytest.approx(np.sqrt(np.mean(err_mv ** 2)))
    assert whole["max_abs_mv"] == pytest.approx(9.0)
    first = mt.voltage_error(v_sim, v_meas, t < 100.0, t)
    assert first["n"] == 100 and first["seconds"] == 99.0
    assert mt.voltage_by_soc_bin(t, v_sim, v_meas, soc, t < 100.0)[4]["seconds"] == 8.0   # 9 samples, the last leaves
    nothing = mt.voltage_error(v_sim, v_meas, t < 0.0, t)
    assert nothing["rmse_mv"] is None and nothing["not_assessable"] == "no sample in the mask"

    # the bins and the core window at their edges
    assert list(mt.soc_bin_index([-0.01, 0.0, 0.0999, 0.1, 0.3, 0.7, 0.9999, 1.0, 1.02])) == [0, 0, 0, 1, 3, 7, 9, 9, 9]
    assert list(mt.core_mask([0.0999, 0.1, 0.5, 0.9, 0.9001])) == [False, True, True, True, False]
    # uneven sampling: the seconds are those of the time stamps, not a count of samples
    assert list(mt.sample_seconds([0.0, 0.5, 10.0, 70.0], np.array([True, True, True, False]))) == [0.5, 9.5, 0.0, 0.0]


def test_current_metrics_on_numbers_worked_out_by_hand():
    """Two cells, four samples. Errors (test minus reference) of cell 1: 1, 0, -2, 0.25 A, so its RMSE is
    sqrt(5.0625 / 4) = 1.125 A, its largest error 2 A and its mean -0.1875 A; the mean branch current is
    (10 + 10 + 20 + 0.5) / 4 / 2 = 5.0625 A; the shares are compared in the three samples with at least 1 A:
    0.6 against 0.5, 0.4 against 0.4, 0.6 against 0.5, so 10, 0 and 10 points."""
    group = np.array([10.0, 10.0, -20.0, 0.5])
    ref = np.array([[5.0, 5.0], [4.0, 6.0], [-10.0, -10.0], [0.25, 0.25]])
    test = np.array([[6.0, 4.0], [4.0, 6.0], [-12.0, -8.0], [0.5, 0.0]])
    m = mt.current_error(test, ref, group)
    one = m["cells"][0]
    assert m["n"] == 4 and m["n_share"] == 3 and m["mean_branch_current_a"] == pytest.approx(5.0625)
    assert one["cell"] == 1 and one["rmse_a"] == pytest.approx(1.125) and one["max_abs_a"] == pytest.approx(2.0)
    assert one["mean_a"] == pytest.approx(-0.1875) and m["cells"][1]["mean_a"] == pytest.approx(0.1875)
    assert one["rmse_fraction"] == pytest.approx(1.125 / 5.0625)
    assert one["max_abs_fraction"] == pytest.approx(2.0 / 5.0625)
    assert one["share_rmse_pp"] == pytest.approx(np.sqrt(200.0 / 3.0))
    assert one["share_max_abs_pp"] == pytest.approx(10.0)
    assert m["worst_cell"]["rmse_a"] == pytest.approx(1.125) and "not_assessable" not in m
    # a rest: errors in A stay, a fraction of no current and a share of no current do not
    rest = mt.current_error(test, ref, np.zeros(4))
    assert rest["cells"][0]["rmse_a"] == pytest.approx(1.125) and rest["cells"][0]["rmse_fraction"] is None
    assert rest["cells"][0]["share_rmse_pp"] is None and rest["n_share"] == 0
    assert "mean branch current is 0 A" in rest["not_assessable"] and "at least 1 A" in rest["not_assessable"]
    empty = mt.current_error(test, ref, group, np.zeros(4, dtype=bool))
    assert empty["worst_cell"]["rmse_a"] is None and empty["not_assessable"] == "no sample in the mask"
    assert np.array_equal(mt.equal_split(group, 2), np.array([[5.0, 5.0], [5.0, 5.0], [-10.0, -10.0], [0.25, 0.25]]))


def test_each_reconciliation_recovers_the_truth_it_is_made_for(four):
    """A synthetic measurement from a simulation of four unequal cells. Branch sensors with a common gain error
    (x 1.03): the multiplicative reconciliation gives the true currents back, the additive one does not. Branch
    sensors with a common offset (+0.05 A): the other way round. The closure numbers are the injected ones, and the
    equal-split baseline is worse than the simulation."""
    _files, cells = four
    t = np.arange(0.0, 400.0)
    cur = np.zeros(t.size)
    cur[20:220], cur[220:320] = -12.0, -6.0
    truth = gm.simulate(gm.ParallelGroup(cells, soc0=gm.initial_soc(cells, 3.95), dt_max=0.1), t, cur)
    loaded = cur != 0.0
    gain, offset, n = 1.03, 0.05, 4

    gained = truth.i_cell_a * gain
    c = mt.closure(gained, cur, loaded)
    assert c["n"] == 300
    assert c["mean_a"] == pytest.approx((gain - 1.0) * np.mean(cur[loaded]), abs=1e-12)                # -0.3 A
    assert c["rms_a"] == pytest.approx((gain - 1.0) * np.sqrt(np.mean(cur[loaded] ** 2)), abs=1e-12)
    assert c["max_abs_a"] == pytest.approx((gain - 1.0) * 12.0, abs=1e-12)
    scaled, defined = mt.reconcile_multiplicative(gained, cur)
    assert np.array_equal(defined, loaded) and np.all(np.isnan(scaled[~loaded]))    # no ratio at rest
    assert largest(scaled[loaded], truth.i_cell_a[loaded]) <= 1e-12
    assert largest(scaled[loaded].sum(axis=1), cur[loaded]) <= 1e-12
    shifted = mt.reconcile_additive(gained, cur)
    assert largest(shifted.sum(axis=1), cur) <= 1e-12
    wrong = shifted - truth.i_cell_a                               # (gain - 1) * (i_k - I / N): the split is not even
    assert largest(wrong, (gain - 1.0) * (truth.i_cell_a - cur[:, None] / n)) <= 1e-12 and np.max(np.abs(wrong)) > 0.01
    m = mt.branch_current_metrics(truth.i_cell_a, gained, cur, loaded)
    assert m["multiplicative"]["n"] == 300 and m["multiplicative"]["n_not_defined"] == 0
    assert m["multiplicative"]["simulated"]["worst_cell"]["rmse_a"] <= 1e-12
    assert m["multiplicative"]["simulated"]["worst_cell"]["share_max_abs_pp"] <= 1e-10
    assert m["additive"]["simulated"]["worst_cell"]["rmse_a"] > 0.005
    assert m["additive"]["simulated"]["cells"][0]["rmse_a"] == pytest.approx(
        (gain - 1.0) * np.sqrt(np.mean((truth.i_cell_a[loaded, 0] - cur[loaded] / n) ** 2)), abs=1e-12)

    biased = truth.i_cell_a + offset
    c = mt.closure(biased, cur, loaded)
    assert c["mean_a"] == pytest.approx(n * offset, abs=1e-12) and c["rms_a"] == pytest.approx(n * offset, abs=1e-12)
    assert c["max_abs_a"] == pytest.approx(n * offset, abs=1e-12)
    assert largest(mt.reconcile_additive(biased, cur), truth.i_cell_a) <= 1e-12
    m = mt.branch_current_metrics(truth.i_cell_a, biased, cur, loaded)
    assert m["additive"]["simulated"]["worst_cell"]["rmse_a"] <= 1e-12
    assert m["multiplicative"]["simulated"]["worst_cell"]["rmse_a"] > 0.005

    # the whole record as mask: the rests are left out of the ratio, not of the difference
    whole = mt.branch_current_metrics(truth.i_cell_a, biased, cur)
    assert whole["multiplicative"]["n"] == 300 and whole["multiplicative"]["n_not_defined"] == 100
    assert whole["additive"]["n"] == 400 and whole["additive"]["simulated"]["n_share"] == 300
    assert not mt.reconcile_multiplicative(np.full((1, 4), 0.1), np.array([1.0]))[1][0]                  # sum < I / 2
    assert not mt.reconcile_multiplicative(np.full((1, 4), 0.2), np.array([0.9]))[1][0]                  # below 1 A
    assert mt.reconcile_multiplicative(np.full((1, 4), 0.125), np.array([1.0]))[1][0]                    # at both edges

    # the equal-split baseline against the same reference: worse than a model that knows the cells are unequal,
    # here a model with 2 % wrong R0 values against the gain-error measurement (RMSE per cell 0.03-0.04 A against
    # 0.09-0.33 A of the equal split, so every ratio is below 0.4)
    dev = {"r0_pct": [2.0, -2.0, 2.0, -2.0]}
    model = gm.simulate(gm.ParallelGroup(cells, soc0=gm.initial_soc(cells, 3.95), deviation=dev, dt_max=0.1), t, cur)
    for name in ("multiplicative", "additive"):
        block = mt.branch_current_metrics(model.i_cell_a, gained, cur, loaded)[name]
        sim, equal, ratio = block["simulated"], block["equal_split"], block["simulated_over_equal_split"]
        assert 1e-3 < sim["worst_cell"]["rmse_a"] < equal["worst_cell"]["rmse_a"]
        assert all(s["rmse_a"] < e["rmse_a"] for s, e in zip(sim["cells"], equal["cells"]))
        assert sim["worst_cell"]["share_rmse_pp"] < equal["worst_cell"]["share_rmse_pp"]
        assert 0.0 < ratio["worst_cell"]["rmse_a_ratio"] < 0.5
        assert ratio["worst_cell"]["rmse_a_ratio"] == max(c["rmse_a_ratio"] for c in ratio["cells"])
        third = sim["cells"][2]["rmse_a"] / equal["cells"][2]["rmse_a"]
        assert ratio["cells"][2]["rmse_a_ratio"] == pytest.approx(third)
        assert sim["worst_cell"]["rmse_a"] == max(c["rmse_a"] for c in sim["cells"])
        assert equal["cells"][0]["rmse_fraction"] == pytest.approx(
            equal["cells"][0]["rmse_a"] / (np.mean(np.abs(cur[loaded])) / n))
    # the baseline is the same number in every cell, and it does not depend on the model
    assert np.array_equal(mt.equal_split(cur, n), np.repeat(cur[:, None] / n, n, axis=1))


def test_the_metrics_of_a_segment_hold_every_block_and_their_reasons(four):
    """One call for a stretch of a record: voltage over the mask, its core and its bins, closure, currents under both
    reconciliations. A stretch at rest has no ratio, a stretch without samples has nothing, and each says so."""
    _files, cells = four
    t = np.arange(0.0, 300.0)
    cur = np.where((t >= 10) & (t < 250), -15.0, 0.0)
    sim = gm.simulate(gm.ParallelGroup(cells, soc0=gm.initial_soc(cells, 3.95), dt_max=0.1), t, cur)
    v_meas = sim.v_term_v - 1e-3 * 5.0                                              # the model reads 5 mV high
    branch = sim.i_cell_a * 1.02
    load, rest = cur != 0.0, t >= 250
    seg = mt.segment_metrics(t, sim.v_term_v, v_meas, cur, sim.i_cell_a, branch, sim.soc, load)
    assert seg["n"] == 240 and seg["seconds"] == 239.0
    assert seg["soc"]["first"] > seg["soc"]["last"] and seg["soc"]["min"] == pytest.approx(seg["soc"]["last"])
    assert seg["voltage"]["all"]["rmse_mv"] == pytest.approx(5.0)
    assert seg["voltage"]["all"]["mean_mv"] == pytest.approx(5.0)                   # simulated minus measured
    assert seg["voltage"]["core"]["n"] == 240 and seg["voltage"]["core"]["max_abs_mv"] == pytest.approx(5.0)
    assert len(seg["voltage"]["soc_bins"]) == 10 and seg["voltage"]["worst_bin"]["rmse_mv"] == pytest.approx(5.0)
    assert sum(b["n"] for b in seg["voltage"]["soc_bins"]) == 240
    assert set(seg["closure"]) == set(seg["currents"]) == {"all", "core"}
    assert seg["closure"]["all"]["mean_a"] == pytest.approx(0.02 * -15.0)
    assert set(seg["currents"]["all"]) == set(seg["currents"]["core"]) == {"multiplicative", "additive"}
    assert seg["currents"]["all"]["multiplicative"]["simulated"]["worst_cell"]["rmse_a"] <= 1e-12
    assert seg["currents"]["core"] == seg["currents"]["all"] and seg["closure"]["core"] == seg["closure"]["all"]

    after = mt.segment_metrics(t, sim.v_term_v, v_meas, cur, sim.i_cell_a, branch, sim.soc, rest)
    assert after["n"] == 50 and after["voltage"]["all"]["rmse_mv"] == pytest.approx(5.0)
    assert after["voltage"]["worst_bin"]["rmse_mv"] is None                         # 49 s: no bin has 60 s
    for part in ("all", "core"):
        scaled, shifted = after["currents"][part]["multiplicative"], after["currents"][part]["additive"]
        assert scaled["n"] == 0 and scaled["n_not_defined"] == 50
        assert "defined in no sample" in scaled["not_assessable"]
        assert shifted["simulated"]["worst_cell"]["rmse_a"] is not None             # the currents between the cells
        assert shifted["simulated"]["worst_cell"]["rmse_fraction"] is None
    none = mt.segment_metrics(t, sim.v_term_v, v_meas, cur, sim.i_cell_a, branch, sim.soc, t < 0)
    assert none["n"] == 0 and none["voltage"]["all"]["not_assessable"] == "no sample in the mask"
    assert none["currents"]["core"]["additive"]["not_assessable"] == "no sample in the mask"
    holed = np.where(t == 100, np.nan, v_meas)
    with pytest.raises(ValueError, match="not finite"):
        mt.segment_metrics(t, sim.v_term_v, holed, cur, sim.i_cell_a, branch, sim.soc, load)
    assert mt.segment_metrics(t, sim.v_term_v, holed, cur, sim.i_cell_a, branch, sim.soc, rest)["n"] == 50

    # the SOC of a sample is the mean over its cells: cells at 0.38 and 0.44 are a sample of the bin [0.4, 0.5), and
    # cells at 0.02 and 0.2 are a sample of the core although one of them is below it
    assert seg["soc"]["first"] == pytest.approx(sim.soc[10].mean()) and np.ptp(sim.soc[10]) > 0.005
    n = 100
    time, volts, total, half = np.arange(float(n)), np.full(n, 3.7), np.full(n, -4.0), np.full((n, 2), -2.0)
    middle = mt.segment_metrics(time, volts, volts, total, half, half, np.tile([0.38, 0.44], (n, 1)))
    assert [b["n"] for b in middle["voltage"]["soc_bins"]] == [0, 0, 0, 0, 100, 0, 0, 0, 0, 0]
    assert middle["soc"]["first"] == pytest.approx(0.41) and middle["voltage"]["core"]["n"] == 100
    low = mt.segment_metrics(time, volts, volts, total, half, half, np.tile([0.02, 0.2], (n, 1)))
    assert low["voltage"]["core"]["n"] == 100 and low["voltage"]["soc_bins"][1]["n"] == 100
    below = mt.segment_metrics(time, volts, volts, total, half, half, np.tile([0.02, 0.1], (n, 1)))
    why = "no sample of the mask has a SOC in 0.1..0.9"
    assert below["voltage"]["core"]["n"] == 0 and below["voltage"]["core"]["not_assessable"] == why
    assert below["closure"]["core"]["not_assessable"] == why and below["closure"]["all"]["n"] == 100
    assert below["currents"]["core"]["additive"]["simulated"]["not_assessable"] == why
    assert below["currents"]["all"]["additive"]["simulated"]["worst_cell"]["rmse_a"] == 0.0


def test_the_core_window_has_its_own_voltage_closure_and_branch_currents():
    """100 s at a SOC of 0.05 (outside the core) and 100 s at 0.45 (inside), two cells, numbers worked out by hand.
    Voltage error 8 mV then 2 mV. Group current -8 A then -4 A, the simulation splitting it evenly; measured branch
    currents -5 / -3 A then -2.2 / -1.8 A, so the error of cell 1 is 1 A then 0.2 A. In the core the mean branch
    current is 4 / 2 = 2 A (over all samples 6 / 2 = 3 A), so the RMSE of 0.2 A is a fraction of 0.1 there; the
    measured share of cell 1 is 55 % against a simulated 50 %."""
    n = 100
    volts = np.full(2 * n, 3.7)
    total = np.r_[np.full(n, -8.0), np.full(n, -4.0)]
    sim_i = np.r_[np.full((n, 2), -4.0), np.full((n, 2), -2.0)]
    meas_i = np.r_[np.tile([-5.0, -3.0], (n, 1)), np.tile([-2.2, -1.8], (n, 1))]
    soc = np.r_[np.tile([0.04, 0.06], (n, 1)), np.tile([0.44, 0.46], (n, 1))]
    seg = mt.segment_metrics(np.arange(2.0 * n), volts + np.r_[np.full(n, 0.008), np.full(n, 0.002)], volts, total,
                             sim_i, meas_i, soc)
    voltage = seg["voltage"]
    assert voltage["worst_bin"]["rmse_mv"] == pytest.approx(8.0) and voltage["worst_bin"]["n_assessed"] == 2
    assert voltage["worst_core_bin"]["rmse_mv"] == pytest.approx(2.0) and voltage["worst_core_bin"]["n_assessed"] == 1
    assert voltage["core"]["rmse_mv"] == pytest.approx(2.0) and voltage["core"]["n"] == 100
    assert voltage["all"]["rmse_mv"] == pytest.approx(np.sqrt(34.0)) and voltage["core"]["seconds"] == 99.0
    assert seg["closure"]["core"]["n"] == 100 and seg["closure"]["all"]["n"] == 200
    assert seg["closure"]["core"]["max_abs_a"] == pytest.approx(0.0, abs=1e-12)
    for name in ("multiplicative", "additive"):                  # the measured currents sum to the group current
        whole, core = seg["currents"]["all"][name], seg["currents"]["core"][name]
        assert (whole["n"], core["n"], core["n_not_defined"]) == (200, 100, 0)
        one, in_core = whole["simulated"]["cells"][0], core["simulated"]["cells"][0]
        assert one["rmse_a"] == pytest.approx(np.sqrt(0.52)) and one["max_abs_a"] == pytest.approx(1.0)
        assert whole["simulated"]["mean_branch_current_a"] == pytest.approx(3.0)
        assert one["rmse_fraction"] == pytest.approx(np.sqrt(0.52) / 3.0)
        assert in_core["rmse_a"] == pytest.approx(0.2) and in_core["max_abs_a"] == pytest.approx(0.2)
        assert in_core["mean_a"] == pytest.approx(0.2)                         # simulated minus measured
        assert core["simulated"]["cells"][1]["mean_a"] == pytest.approx(-0.2)
        assert core["simulated"]["mean_branch_current_a"] == pytest.approx(2.0)
        assert in_core["rmse_fraction"] == pytest.approx(0.1) and in_core["max_abs_fraction"] == pytest.approx(0.1)
        assert in_core["share_rmse_pp"] == pytest.approx(5.0) and in_core["share_max_abs_pp"] == pytest.approx(5.0)
        assert core["simulated"]["worst_cell"]["rmse_fraction"] == pytest.approx(0.1)
        # the simulation is the equal split here, so it is exactly as far from the measurement as the baseline
        assert core["equal_split"]["cells"][0]["rmse_a"] == pytest.approx(0.2)
        assert core["simulated_over_equal_split"]["cells"][0]["rmse_a_ratio"] == pytest.approx(1.0)
        assert core["simulated_over_equal_split"]["worst_cell"]["rmse_a_ratio"] == pytest.approx(1.0)


# ----------------------------------------------------------------------------------------------- criteria and report
METRICS = {"judged": {"voltage": {"core": {"rmse_mv": 12.0, "max_abs_mv": 60.0, "n": 300},
                                   "all": {"rmse_mv": None, "not_assessable": "no sample in the mask"},
                                   "soc_bins": [{"rmse_mv": 3.0}, {"rmse_mv": None, "not_assessable": "12 s of samples "
                                                                    "in the bin, fewer than 60 s"}],
                                   "odd": float("nan"), "text": "abc"},
                      "currents": {"not_assessable": "the reconciliation is defined in no sample of the mask",
                                   "simulated": {"worst_cell": {"rmse_a": None}}}}}


def test_the_criteria_give_within_outside_and_not_assessable_with_a_reason():
    """Every limit is an input. A value on its limit is within; a quantity without a finite value is not assessable
    and carries the reason its block of the metrics gives (or the one of a block above it), or says that the metrics
    hold no such quantity; a criterion whose form is unknown is refused."""
    core, bins = "judged.voltage.core.", "judged.voltage.soc_bins."
    limits = {core + "rmse_mv": {"max": 20.0},
              core + "max_abs_mv": {"max": 50.0, "note": "the largest error"},
              core + "n": {"min": 300},
              bins + "0.rmse_mv": {"min": 4.0, "max": 5.0},
              "judged.voltage.all.rmse_mv": {"max": 20.0},
              bins + "1.rmse_mv": {"max": 20.0},
              "judged.currents.simulated.worst_cell.rmse_a": {"max": 0.5},
              "judged.voltage.odd": {"max": 1.0},
              "judged.voltage.text": {"max": 1.0},
              "judged.voltage.peak.rmse_mv": {"max": 1.0},
              bins + "7.rmse_mv": {"max": 1.0}}
    out = mt.apply_criteria(METRICS, {"title": "made up for this test", "limits": limits})
    assert list(out) == list(limits)                                                # per quantity, in their order
    verdicts = [row["verdict"] for row in out.values()]
    assert verdicts == ["within", "outside", "within", "outside"] + ["not assessable"] * 7
    reason = {quantity: row["reason"] for quantity, row in out.items()}
    assert out[core + "rmse_mv"]["value"] == 12.0 and out[core + "rmse_mv"]["max"] == 20.0
    assert reason[core + "rmse_mv"] == "12 is at or below the maximum 20"
    assert reason[core + "max_abs_mv"] == "60 is above the maximum 50"
    assert reason[core + "n"] == "300 is at or above the minimum 300"               # a value on its limit is within
    assert reason[bins + "0.rmse_mv"] == "3 is below the minimum 4"
    assert reason["judged.voltage.all.rmse_mv"] == "no sample in the mask"
    assert out["judged.voltage.all.rmse_mv"]["value"] is None
    assert "fewer than 60 s" in reason[bins + "1.rmse_mv"]
    assert "defined in no sample" in reason["judged.currents.simulated.worst_cell.rmse_a"]     # of the block above
    assert reason["judged.voltage.odd"] == "the value is not a finite number"
    assert reason["judged.voltage.text"] == "judged.voltage.text is not a number"
    assert "no quantity judged.voltage.peak.rmse_mv" in reason["judged.voltage.peak.rmse_mv"]
    assert "no entry 7" in reason[bins + "7.rmse_mv"]

    def one(limit):                                         # no threshold lives in the function: other limits
        return mt.apply_criteria(METRICS, {"limits": {core + "rmse_mv": limit}})[core + "rmse_mv"]["verdict"]

    assert (one({"max": 11.9}), one({"max": 12.0}), one({"min": 12.0}), one({"min": 12.1})) == \
        ("outside", "within", "within", "outside")
    assert one({"min": 10.0, "max": 12.5}) == "within" and mt.apply_criteria(METRICS, {"limits": {}}) == {}
    for bad in ({}, {"limits": []}, {"limits": {"a.b": {}}}, {"limits": {"a.b": {"maximum": 1}}},
                {"limits": {"a.b": {"max": "1"}}}, {"limits": {"a.b": {"max": float("inf")}}},
                {"limits": {"a.b": {"min": 2, "max": 1}}}, {"limits": {"a.b": 5}}, {"limits": {"a.b": {"max": True}}},
                {"limits": {"a.b": {"max": 1, "note": 3}}}, {"limits": {"": {"max": 1}}}):
        with pytest.raises(ValueError):
            mt.apply_criteria(METRICS, bad)


def test_a_report_is_plain_json_without_a_time_and_without_a_path_of_the_machine():
    core = "judged.voltage.core."
    criteria = {"limits": {core + "rmse_mv": {"max": 20.0}, core + "max_abs_mv": {"max": 50.0},
                           "judged.voltage.all.rmse_mv": {"max": 1.0}}}
    verdicts = mt.apply_criteria(METRICS, criteria)
    inputs = {"record": {"file": "record.csv", "sha256": "ab" * 32}, "n": np.int64(4), "soc": np.array([0.5, 0.25]),
              "flag": np.bool_(True), "note": "i_k / sum_j i_j, see https://example.org/a/b", "span": (1, 2)}
    report = mt.build_report(inputs, criteria, METRICS, verdicts)
    assert list(report) == ["schema", "inputs", "criteria", "metrics", "verdicts", "summary"]
    assert report["schema"] == mt.SCHEMA and report["summary"] == {"within": 1, "outside": 1, "not assessable": 1}
    text = json.dumps(report, allow_nan=False)                                      # strict JSON: no NaN in it
    assert json.loads(text) == report
    assert report["inputs"]["n"] == 4 and report["inputs"]["soc"] == [0.5, 0.25] and report["inputs"]["span"] == [1, 2]
    assert report["metrics"]["judged"]["voltage"]["odd"] is None                    # NaN became null
    assert report == mt.build_report(inputs, criteria, METRICS, verdicts)           # nothing of the day or the machine
    for path in (r"C:\Work\records\record.csv", "D:/data/record.csv", r"\\server\share\record.csv",
                 "/home/user/record.csv", "file:C:/Work/cell.json", "file:/srv/data/cell.json"):
        with pytest.raises(ValueError, match="path of a machine"):
            mt.build_report({"record": {"file": path}}, criteria, METRICS, verdicts)
    with pytest.raises(TypeError):
        mt.build_report({"record": object()}, criteria, METRICS, verdicts)


# ----------------------------------------------------------------------------------------------- command line
HEAD = ["Data_Point", "Test_Times", "Step_Index", "VoltageV", "CurrentA", "CurrentA_Cell_1", "CurrentA_Cell_2",
        "CurrentA_Cell_3", "CurrentA_Cell_4", "Aux"]


def write_record(path: Path, t, step, v, cur, branch, head=HEAD) -> Path:
    """A synthetic record in the form the tool reads, with columns it does not read before and after."""
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(head)
        for k in range(len(t)):
            w.writerow([k + 1, repr(float(t[k])), int(step[k]), repr(float(v[k])), repr(float(cur[k]))]
                       + [repr(float(x)) for x in branch[k]] + ["x"])
    return path


@pytest.fixture(scope="module")
def synthetic(tmp_path_factory, four):
    """A synthetic record: steps 1 (rest), 2 (charge), 4 (rest), 5 (two loads, the judged step, with samples of
    uneven spacing), 6 (rest), 7 (charge). The "measurement" is a simulation of the four made-up cells with links of
    0.5 mOhm, branch sensors with a gain and an offset error and a small ripple on the voltage."""
    files, cells = four
    folder = tmp_path_factory.mktemp("record")
    # step index, samples, spacing in s, current in A
    plan = [(1, 20, 1.0, 0.0), (2, 30, 1.0, 8.0), (4, 60, 2.0, 0.0), (5, 150, 1.0, -20.0), (5, 80, 0.5, -10.0),
            (6, 70, 1.0, 0.0), (7, 15, 1.0, 5.0)]
    t, step, cur, now = [], [], [], 1000.0
    for index, count, spacing, amps in plan:
        for _ in range(count):
            t.append(now)
            step.append(index)
            cur.append(amps)
            now += spacing
    t, step, cur = np.array(t), np.array(step), np.array(cur)
    true = gm.simulate(gm.ParallelGroup(cells, soc0=gm.initial_soc(cells, 3.9), link_ohm=0.0005, dt_max=0.05), t, cur)
    v = true.v_term_v + 3e-4 * np.sin(0.05 * (t - t[0]))
    branch = true.i_cell_a * 1.01 + 0.02
    record = write_record(folder / "module_record.csv", t, step, v, cur, branch)
    deviation = folder / "deviation.json"
    deviation.write_text(json.dumps({"capacity_pct": [-3.0, 1.0, 2.0, 0.0], "r0_pct": [-8.0, 0.0, 4.0, 9.0]}),
                         encoding="utf-8")
    criteria = folder / "criteria.json"
    criteria.write_text(json.dumps({"title": "made-up limits for a test", "limits": {
        "judged.voltage.core.rmse_mv": {"max": 1000.0},
        "judged.currents.core.additive.simulated.worst_cell.rmse_a": {"max": 1e-9},
        "judged.voltage.worst_bin.rmse_mv": {"max": 1000.0},
        "rest_after.currents.core.multiplicative.simulated.worst_cell.rmse_fraction": {"max": 1.0},
        "start.rest_seconds": {"min": 100.0}}}), encoding="utf-8")
    return {"folder": folder, "record": record, "deviation": deviation, "criteria": criteria, "cells": files,
            "t": t, "step": step, "cur": cur, "v": v, "branch": branch}


def expected_metrics(syn, group_of) -> tuple:
    """The start rule written out again, and the metrics by direct calls: the simulation starts at the last sample of
    step 4 from the SOCs of its voltage and runs to the last sample of step 6."""
    step = syn["step"]
    start = int(np.flatnonzero(step == 5)[0]) - 1
    last = int(np.flatnonzero(step == 6)[-1])
    assert step[start] == 4 and step[last + 1] == 7
    rows = slice(start, last + 1)
    t, cur, v, branch = syn["t"][rows], syn["cur"][rows], syn["v"][rows], syn["branch"][rows]
    sim = gm.simulate(group_of(float(v[0])), t, cur)
    judged, rest = step[rows] == 5, step[rows] == 6
    judged[0] = False                                                               # the start sample is of step 4
    return sim, start, {
        "judged": mt.segment_metrics(t, sim.v_term_v, v, cur, sim.i_cell_a, branch, sim.soc, judged),
        "rest_after": mt.segment_metrics(t, sim.v_term_v, v, cur, sim.i_cell_a, branch, sim.soc, rest)}


def as_json(obj):
    return json.loads(json.dumps(mt.build_report({}, {"limits": {}}, obj, {})["metrics"]))


def read_series(path: Path):
    with open(path, newline="", encoding="ascii") as fh:
        rows = list(csv.reader(fh))
    return rows[0], rows[1:]


def sha256(path: Path) -> str:
    """The SHA-256 of a file, by the standard library alone (a report names its input files by it)."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def test_the_command_line_with_cell_files_writes_the_numbers_of_a_direct_call(synthetic, tmp_path, capsys):
    """--cells with a link: report.json holds the metrics of direct calls of ``simulate`` and ``segment_metrics``
    with the start rule written out in this test, simulated.csv holds that simulation, and nothing in the report
    names this machine or this day."""
    cells = [load(p) for p in synthetic["cells"]]
    link_mohm, dt_max = 0.8, 0.05
    out = tmp_path / "out"
    code = rc.main(["--record", str(synthetic["record"]), "--cells", *map(str, synthetic["cells"]),
                    "--criteria", str(synthetic["criteria"]), "--out", str(out), "--link-mohm", str(link_mohm),
                    "--dt-max", str(dt_max)])
    printed = capsys.readouterr().out
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))

    def group_of(v_rest):
        return gm.ParallelGroup(cells, soc0=[gm.soc_from_rest_voltage(c, v_rest) for c in cells],
                                link_ohm=link_mohm * 1e-3, dt_max=dt_max)

    sim, start, expected = expected_metrics(synthetic, group_of)
    assert report["metrics"]["judged"] == as_json(expected["judged"])
    assert report["metrics"]["rest_after"] == as_json(expected["rest_after"])
    assert report["metrics"]["judged"]["n"] == 230 and report["metrics"]["judged"]["seconds"] == pytest.approx(189.5)
    assert report["metrics"]["rest_after"]["n"] == 70
    first = report["metrics"]["start"]
    assert first["soc"] == [gm.soc_from_rest_voltage(c, float(synthetic["v"][start])) for c in cells]
    assert first["rest_seconds"] == 118.0 and first["rest_max_abs_current_a"] == 0.0 and first["current_a"] == 0.0
    assert first["voltage_error_mv"] == pytest.approx(0.0, abs=1e-9)                # a rested start shows the voltage
    assert first["hysteresis_state"] == [0.0] * 4

    inp = report["inputs"]
    assert inp["mode"] == "cells" and inp["link_mohm"] == 0.8 and inp["dt_max_s"] == 0.05 and inp["judged_step"] == 5
    assert [c["file"] for c in inp["cells"]] == [p.name for p in synthetic["cells"]]
    assert [c["position"] for c in inp["cells"]] == [1, 2, 3, 4] and inp["cells"][2]["capacity_ah"] == 5.0
    assert [c["sha256"] for c in inp["cells"]] == [sha256(p) for p in synthetic["cells"]]
    assert inp["record"] == {"file": "module_record.csv", "sha256": sha256(synthetic["record"]), "rows": 425,
                             "n_cells": 4}
    assert inp["criteria_file"] == {"file": "criteria.json", "sha256": sha256(synthetic["criteria"])}
    assert inp["deviation"] is None and inp["current"]["source"] == "module"
    assert inp["span"]["start_row"] == start + 1 and inp["span"]["judged"]["rows"] == [start + 2, start + 231]
    assert inp["span"]["step_before"]["step_index"] == 4 and inp["span"]["rest_after"]["step_index"] == 6
    assert inp["tool"] == {name: sha256(TOOLS / name) for name in ("group_model.py", "metrics.py", "run_check.py")}
    text = (out / "report.json").read_text(encoding="utf-8")
    assert str(tmp_path) not in text and str(synthetic["folder"]) not in text and synthetic["folder"].name not in text
    assert tmp_path.name not in text and "\\\\" not in text and ":/" not in text    # no folder of any kind
    assert not re.search(r"\d{4}-\d{2}-\d{2}|\d{2}:\d{2}:\d{2}", text)              # no day and no time of day
    assert report["criteria"] == json.loads(synthetic["criteria"].read_text(encoding="utf-8"))

    # the criteria of the fixture: two within, one outside, one not assessable (no ratio at rest), one within
    verdicts = {q: row["verdict"] for q, row in report["verdicts"].items()}
    assert list(verdicts.values()) == ["within", "outside", "within", "not assessable", "within"]
    assert report["summary"] == {"within": 3, "outside": 1, "not assessable": 1} and code == 1
    assert "criteria: 3 within, 1 outside, 1 not assessable" in printed and "module check, cells mode" in printed

    head, rows = read_series(out / "simulated.csv")
    assert head[:6] == ["row", "Test_Times", "Step_Index", "segment", "current_a", "v_term_sim_v"] and len(head) == 18
    assert len(rows) == sim.t_s.size == 301
    assert [r[3] for r in rows[:2]] == ["start", "judged"] and rows[-1][3] == "rest_after"
    assert [r[3] for r in rows].count("judged") == 230 and rows[0][0] == str(start + 1) and rows[1][2] == "5"
    numbers = np.array([[float(x) for x in r[4:]] for r in rows])
    assert np.array_equal(numbers[:, 1], sim.v_term_v) and np.array_equal(numbers[:, 2:6], sim.i_cell_a)
    assert np.array_equal(numbers[:, 6:10], sim.v_cell_v) and np.array_equal(numbers[:, 10:14], sim.soc)
    assert np.array_equal(np.array([float(r[1]) for r in rows]), sim.t_s)

    # the same inputs give the same bytes
    again = tmp_path / "again"
    assert rc.main(["--record", str(synthetic["record"]), "--cells", *map(str, synthetic["cells"]),
                    "--criteria", str(synthetic["criteria"]), "--out", str(again), "--link-mohm", str(link_mohm),
                    "--dt-max", str(dt_max)]) == 1
    assert (again / "report.json").read_bytes() == (out / "report.json").read_bytes()
    assert (again / "simulated.csv").read_bytes() == (out / "simulated.csv").read_bytes()


def test_the_command_line_with_the_platform_pack_writes_the_numbers_of_a_direct_call(synthetic, tmp_path, capsys):
    """--platform-stage with deviations: the group is ``Pack`` with the S5 file, one series group and four parallel
    cells, driven the same way; the report holds the metrics of direct calls on that pack."""
    cell = load_cell("m50t_s5", S5)
    dev = json.loads(synthetic["deviation"].read_text(encoding="utf-8"))
    out = tmp_path / "out"
    limits = tmp_path / "limits.json"
    limits.write_text(json.dumps({"limits": {"judged.voltage.all.rmse_mv": {"max": 1e6}}}), encoding="utf-8")
    code = rc.main(["--record", str(synthetic["record"]), "--platform-stage", str(S5), "--deviation",
                    str(synthetic["deviation"]), "--criteria", str(limits), "--out", str(out), "--dt-max", "0.05"])
    assert code == 0 and "platform mode" in capsys.readouterr().out
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))

    def group_of(v_rest):
        soc0 = gm.soc_from_rest_voltage(cell, v_rest)
        pack = Pack(cell, 1, 4, soc0=np.full((1, 4), soc0), hyst0=np.zeros((1, 4)),
                    deviation={k: np.asarray(v, float).reshape(1, 4) for k, v in dev.items()}, temperature_k=298.15,
                    dt_max=0.05)

        class Direct:                                                               # the plant, called by its own names
            n = 4

            def outputs(self, current_a):
                v, ic, s = pack.group_out(current_a)
                return float(v[0]), ic[0], np.full(4, float(v[0])), s[0]

            def advance(self, current_a, span_s):
                pack.advance(current_a, span_s)

        return Direct()

    sim, _start, expected = expected_metrics(synthetic, group_of)
    assert report["metrics"]["judged"] == as_json(expected["judged"])
    assert report["metrics"]["rest_after"] == as_json(expected["rest_after"])
    inp = report["inputs"]
    assert inp["mode"] == "platform" and inp["n_parallel"] == 4 and inp["link_mohm"] == 0.0
    assert inp["platform_stage"]["file"] == "m50t_s5.json" and inp["platform_stage"]["sha256"] == sha256(S5)
    assert inp["deviation"]["sha256"] == sha256(synthetic["deviation"])
    assert inp["deviation"]["values"] == dev and inp["deviation"]["file"] == "deviation.json"
    assert len(set(report["metrics"]["start"]["soc"])) == 1                         # one table: one SOC for a voltage
    head, rows = read_series(out / "simulated.csv")
    assert np.array_equal(np.array([float(r[5]) for r in rows]), sim.v_term_v)
    # unequal by its deviations: the cell with the lowest R0 carries the most in the judged step
    worst = report["metrics"]["judged"]["currents"]["all"]["additive"]["equal_split"]["worst_cell"]["rmse_a"]
    assert worst > 0.1 and str(tmp_path) not in (out / "report.json").read_text(encoding="utf-8")


def test_the_script_runs_by_its_path_with_p_and_without_pythonpath(synthetic, tmp_path):
    """The documented call, in a process of its own, from another folder: the script finds the tree and its two
    modules by itself, and its report is the report of the call in this process, byte for byte."""
    args = ["--record", str(synthetic["record"]), "--cells", *map(str, synthetic["cells"]), "--criteria",
            str(synthetic["criteria"]), "--dt-max", "0.1"]
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    res = subprocess.run([sys.executable, "-P", str(TOOLS / "run_check.py"), *args, "--out", str(tmp_path / "a")],
                         capture_output=True, text=True, cwd=str(tmp_path), env=env, timeout=300)
    assert res.returncode == 1, res.stderr                                          # one quantity outside (fixture)
    assert "criteria: 3 within, 1 outside, 1 not assessable" in res.stdout
    assert rc.main([*args, "--out", str(tmp_path / "b")]) == 1
    assert (tmp_path / "a" / "report.json").read_bytes() == (tmp_path / "b" / "report.json").read_bytes()
    assert (tmp_path / "a" / "simulated.csv").read_bytes() == (tmp_path / "b" / "simulated.csv").read_bytes()


def test_the_command_line_refuses_inputs_it_cannot_use(synthetic, tmp_path, capsys, monkeypatch):
    """Exit code 2 with one line that says what is wrong, and no report."""
    syn = synthetic
    base = ["--criteria", str(syn["criteria"]), "--out", str(tmp_path / "out"), "--dt-max", "0.5"]
    cells = ["--cells", *map(str, syn["cells"])]
    t, step, v, cur, branch = syn["t"], syn["step"], syn["v"], syn["cur"], syn["branch"]

    good = ["--record", str(syn["record"])]

    def refused(args, text):
        assert rc.main(args) == 2
        err = capsys.readouterr().err
        assert err.startswith("error: ") and text in err and err.count("\n") == 1, err
        assert not (tmp_path / "out").exists()

    def record(name, **changed):
        """The record of the fixture with one column or the header changed, as --record arguments."""
        cols = {"t": t, "step": step, "v": v, "cur": cur, "branch": branch, "head": HEAD, **changed}
        path = write_record(tmp_path / name, cols["t"], cols["step"], cols["v"], cols["cur"], cols["branch"],
                            head=cols["head"])
        return ["--record", str(path)]

    refused([*good, *cells[:4], *base], "3 cell file(s) for a record with 4 branch current(s)")
    refused([*good, *cells, *base, "--judged-step", "9"], "no row with Step_Index 9")
    refused([*good, *cells, *base, "--judged-step", "1"], "first step of the record")
    refused([*good, "--platform-stage", str(S5), *base, "--link-mohm", "1"], "no link resistance")
    refused(["--record", str(tmp_path / "missing.csv"), *cells, *base], "missing.csv")
    refused([*good, *cells[:4], str(tmp_path / "none.json"), *base], "none.json")
    refused([*record("no_voltage.csv", head=[h.replace("VoltageV", "Volts") for h in HEAD]), *cells, *base],
            "the column VoltageV exactly once")
    refused([*record("gap.csv", head=[h.replace("Cell_3", "Cell_5") for h in HEAD]), *cells, *base], "without a gap")
    hole = v.copy()
    hole[150] = np.nan                                                              # inside the judged step
    refused([*record("hole.csv", v=hole), *cells, *base], "line 152: VoltageV is empty or not a number")
    back = t.copy()
    back[200] = back[198]
    refused([*record("back.csv", t=back), *cells, *base], "Test_Times runs backwards")
    twice = step.copy()
    twice[step == 7] = 5                                                            # the judged index comes back
    looped = record("loop.csv", step=twice)
    refused([*looped, *cells, *base], "occurs 2 times")
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"limits": {"judged.voltage.core.rmse_mv": {"maximum": 1}}}), encoding="utf-8")
    with monkeypatch.context() as patch:                    # a criterion that cannot be read costs no simulation
        patch.setattr(gm, "simulate", lambda *args: pytest.fail("the simulation ran before the criteria were read"))
        refused([*good, *cells, "--criteria", str(bad), "--out", str(tmp_path / "out")], "unknown key maximum")
    dev = tmp_path / "dev.json"
    dev.write_text(json.dumps({"capacity_pct": [1.0, 2.0]}), encoding="utf-8")
    refused([*good, "--platform-stage", str(S5), "--deviation", str(dev), *base], "4 values")
    with pytest.raises(SystemExit):                                                 # argparse: one group, not both
        rc.main([*good, *cells, "--platform-stage", str(S5), *base])
    capsys.readouterr()

    # a value that is missing outside the span does not matter, and a Step_Index that comes back is chosen by number
    early = v.copy()
    early[3] = np.nan
    assert rc.main([*record("early.csv", v=early), *cells, *base]) == 1
    assert rc.main([*looped, *cells, *base, "--occurrence", "1"]) == 1
    report = json.loads((tmp_path / "out" / "report.json").read_text(encoding="utf-8"))
    assert report["inputs"]["occurrence"] == 1 and report["inputs"]["span"]["judged"]["step_index"] == 5
    assert rc.main([*looped, *cells, *base, "--occurrence", "2"]) == 1
    report = json.loads((tmp_path / "out" / "report.json").read_text(encoding="utf-8"))
    span = report["inputs"]["span"]
    assert span["step_before"]["step_index"] == 6 and span["judged"]["rows"] == [411, 425]
    assert span["rest_after"] is None and report["metrics"]["rest_after"]["n"] == 0     # the record ends with the step
    assert "step after it: none in the record" in capsys.readouterr().out


# ----------------------------------------------------------------------------------------------- the input current
GAIN = 1.015                     # every branch sensor of the synthetic records reads 1.5 % high
BALANCE_PLAN = ((1, 30, 0.0), (2, 60, 10.0), (3, 50, 4.0), (4, 120, 0.0), (5, 300, -16.0), (6, 100, 0.0),
                (7, 250, 12.0), (8, 300, 6.0), (9, 20, 0.0))                      # step, rows of 1 s, true current in A
CURRENT_KEYS = ["source", "factor_k", "balance_steps", "charge_judged_branch_sum_ah", "charge_balance_steps_module_ah",
                "charge_judged_module_ah", "judged_mean_module_current_a", "judged_mean_branch_sum_a",
                "judged_mean_input_a"]


@pytest.fixture(scope="module")
def balance(tmp_path_factory, four):
    """Synthetic records with the steps of a capacity test: 1 rest, 2 charge, 3 a second charge with less current,
    4 rest, 5 discharge (the judged step), 6 rest, 7 and 8 charges that put back exactly the charge of the discharge
    (250 s x 12 A + 300 s x 6 A = 300 s x 16 A), 9 rest. They are one simulation of the four made-up cells with a
    known group current. Every branch-current column reads 1.5 % high in every step. The column CurrentA is the true
    group current, except in the discharge of the records 1.145 and 0.9, where it is the truth times that factor."""
    files, cells = four
    folder = tmp_path_factory.mktemp("balance")
    step = np.concatenate([np.full(rows, index) for index, rows, _ in BALANCE_PLAN])
    cur = np.concatenate([np.full(rows, amps) for _, rows, amps in BALANCE_PLAN])
    t = 500.0 + np.arange(step.size, dtype=float)
    true = gm.simulate(gm.ParallelGroup(cells, soc0=gm.initial_soc(cells, 3.75), dt_max=0.1), t, cur)
    branch = GAIN * true.i_cell_a
    records = {factor: write_record(folder / f"record_{factor:g}.csv", t, step, true.v_term_v,
                                    np.where(step == 5, factor * cur, cur), branch) for factor in (1.0, 1.145, 0.9)}
    model = folder / "model.json"                               # a model that is close to the cells, not equal
    model.write_text(json.dumps({"r0_pct": [2.0, -2.0, 2.0, -2.0]}), encoding="utf-8")
    limits = folder / "limits.json"
    limits.write_text(json.dumps({"limits": {}}), encoding="utf-8")
    common = ["--cells", *map(str, files), "--deviation", str(model), "--criteria", str(limits), "--dt-max", "0.1"]
    return {"folder": folder, "records": records, "common": common, "cells": cells, "files": files, "model": model,
            "limits": limits, "t": t, "step": step, "cur": cur, "v": true.v_term_v, "branch": branch}


def run_report(args, out: Path) -> dict:
    """One run of the command line that must write its report (no criterion, so exit code 0)."""
    assert rc.main([*args, "--out", str(out)]) == 0
    return json.loads((out / "report.json").read_text(encoding="utf-8"))


def apart(a, b) -> float:
    """The largest difference between the numbers of two results of one shape; everything else must be equal."""
    if isinstance(a, dict) and isinstance(b, dict):
        assert list(a) == list(b), (list(a), list(b))
        return max([apart(a[k], b[k]) for k in a] + [0.0])
    if isinstance(a, list) and isinstance(b, list):
        assert len(a) == len(b)
        return max([apart(x, y) for x, y in zip(a, b)] + [0.0])
    if isinstance(a, float) and isinstance(b, float):
        return abs(a - b)
    assert a == b, (a, b)
    return 0.0


@pytest.mark.parametrize("factor", [1.145, 0.9])
def test_the_branch_sum_with_a_charge_balance_gives_the_run_of_a_correct_module_current(balance, tmp_path, capsys,
                                                                                         factor):
    """A record whose CurrentA is wrong by a factor in the discharge and whose branch sensors read 1.5 % high.
    ``--input branch-sum --balance-steps 7 8`` finds k = 1 / 1.015 from the charge of the two charge steps (asserted
    within 1e-12, reached 2.2e-16), drives the group with the true discharge current, and its metrics are those of a
    run on the same record with a correct CurrentA: the voltage within 1e-9 mV (reached 1.2e-13 mV), the branch
    currents within 1e-9 A of that run's multiplicative reconciliation, which takes the same gain out (reached
    1.9e-14 A). ``--input module`` on the wrong record is far off: a voltage RMSE in the core of 31.9 mV (CurrentA
    14.5 % high, the simulated voltage too low) and of 27.6 mV (10 % low, too high) against 3.4 mV."""
    record = ["--record", str(balance["records"][factor]), *balance["common"]]
    fixed = run_report([*record, "--input", "branch-sum", "--balance-steps", "7", "8"], tmp_path / "fixed")
    printed = capsys.readouterr().out
    truth = run_report(["--record", str(balance["records"][1.0]), *balance["common"]], tmp_path / "truth")
    wrong = run_report([*record, "--input", "module"], tmp_path / "wrong")

    cur = fixed["inputs"]["current"]
    charge = 16.0 * 300.0 / 3600.0                                                  # Ah of the discharge
    assert list(cur) == CURRENT_KEYS and cur["source"] == "branch_sum" and cur["balance_steps"] == [7, 8]
    assert cur["factor_k"] == pytest.approx(1.0 / GAIN, abs=1e-12)
    assert cur["charge_balance_steps_module_ah"] == pytest.approx(charge, abs=1e-12)
    assert cur["charge_judged_branch_sum_ah"] == pytest.approx(-GAIN * charge, abs=1e-11)
    assert cur["charge_judged_module_ah"] == pytest.approx(-factor * charge, abs=1e-11)
    assert cur["judged_mean_module_current_a"] == pytest.approx(-16.0 * factor, abs=1e-11)
    assert cur["judged_mean_branch_sum_a"] == pytest.approx(-16.0 * GAIN, abs=1e-11)
    assert cur["judged_mean_input_a"] == pytest.approx(-16.0, abs=1e-11)
    assert fixed["inputs"]["hold"] == "the input current of a row is held to the next row"
    assert f"input current: k = {1.0 / GAIN:.6f} times the sum of the branch currents in the judged step" in printed
    assert "(the charge of the steps 7 8)" in printed and "input -16.000 A" in printed

    judged, known = fixed["metrics"]["judged"], truth["metrics"]["judged"]
    assert apart(judged["voltage"], known["voltage"]) <= 1e-9                       # mV
    assert apart(fixed["metrics"]["rest_after"]["voltage"], truth["metrics"]["rest_after"]["voltage"]) <= 1e-9
    assert apart(fixed["metrics"]["start"], truth["metrics"]["start"]) == 0.0
    for part in ("all", "core"):
        # the scaled branch currents sum to the input: no closure, and both reconciliations are the identity
        assert judged["closure"][part]["max_abs_a"] <= 1e-12
        assert known["closure"][part]["mean_a"] == pytest.approx((GAIN - 1.0) * -16.0, abs=1e-11)
        both = judged["currents"][part]
        assert apart(both["multiplicative"], both["additive"]) <= 1e-12
        for name in ("simulated", "equal_split", "simulated_over_equal_split"):
            assert apart(both["multiplicative"][name], known["currents"][part]["multiplicative"][name]) <= 1e-9
        assert both["multiplicative"]["simulated"]["worst_cell"]["rmse_a"] > 0.01   # a model that is not the cells
        assert both["multiplicative"]["simulated_over_equal_split"]["worst_cell"]["rmse_a_ratio"] < 0.5
    assert judged["voltage"]["core"]["n"] == 300 and judged["currents"]["core"]["additive"]["n"] == 300

    # the module current of the wrong record drives the group 14.5 % too hard, or 10 % too softly: RMSE 31.9 mV or
    # 27.6 mV (max 39.1 mV or 35.3 mV) against 3.4 mV (max 5.0 mV) with the branch sum
    good, bad = judged["voltage"]["core"], wrong["metrics"]["judged"]["voltage"]["core"]
    assert good["rmse_mv"] < 4.0 and good["max_abs_mv"] < 6.0
    assert bad["rmse_mv"] > 25.0 and bad["rmse_mv"] > 7.0 * good["rmse_mv"] and bad["max_abs_mv"] > 30.0
    assert (bad["mean_mv"] < -25.0) if factor > 1.0 else (bad["mean_mv"] > 25.0)    # too low under too much load
    module = wrong["inputs"]["current"]
    assert module == {"source": "module", "factor_k": None, "balance_steps": None,
                      "charge_judged_branch_sum_ah": cur["charge_judged_branch_sum_ah"],
                      "charge_balance_steps_module_ah": None, "charge_judged_module_ah": cur["charge_judged_module_ah"],
                      "judged_mean_module_current_a": cur["judged_mean_module_current_a"],
                      "judged_mean_branch_sum_a": cur["judged_mean_branch_sum_a"],
                      "judged_mean_input_a": cur["judged_mean_module_current_a"]}
    assert truth["inputs"]["current"]["source"] == "module"                         # the default is the module current

    # simulated.csv holds the input current
    _head, rows = read_series(tmp_path / "fixed" / "simulated.csv")
    held = np.array([float(r[4]) for r in rows])
    in_step = np.array([r[3] == "judged" for r in rows])
    assert largest(held[in_step], -16.0) <= 1e-11 and np.all(held[~in_step] == 0.0)
    # the factor belongs to the sensors, so the branch currents of the rest after the step are scaled too: the error of
    # the simulated currents there, worked out from simulated.csv against k times the columns of the record (the group
    # current of a rest is 0 A, so the additive reconciliation takes the mean of the four away)
    after = np.array([r[3] == "rest_after" for r in rows])
    simulated = np.array([[float(x) for x in r[6:10]] for r in rows])[after]
    rest_rows = balance["step"] == 6

    def rmse_against(measured):
        reference = measured - measured.mean(axis=1)[:, None]
        return np.sqrt(np.mean((simulated - reference) ** 2, axis=0))

    got = [c["rmse_a"] for c in fixed["metrics"]["rest_after"]["currents"]["all"]["additive"]["simulated"]["cells"]]
    assert largest(got, rmse_against(cur["factor_k"] * balance["branch"][rest_rows])) <= 1e-12
    assert largest(got, rmse_against(balance["branch"][rest_rows])) > 1e-4          # and not the columns as they are
    # the same inputs give the same bytes
    again = run_report([*record, "--input", "branch-sum", "--balance-steps", "7", "8"], tmp_path / "again")
    assert again == fixed
    for name in ("report.json", "simulated.csv"):
        assert (tmp_path / "again" / name).read_bytes() == (tmp_path / "fixed" / name).read_bytes()


def test_the_branch_sum_without_a_balance_is_the_plain_sum(balance, tmp_path):
    """--input branch-sum alone: k = 1, the group is driven in the judged step by the sum of the branch currents as
    the record has them and by CurrentA in the other rows, and the report holds the metrics of direct calls with
    that input written out here. The option works with the platform's pack as well."""
    syn = balance
    record = ["--record", str(syn["records"][1.145])]
    report = run_report([*record, *syn["common"], "--input", "branch-sum"], tmp_path / "plain")
    cur = report["inputs"]["current"]
    assert list(cur) == CURRENT_KEYS and cur["source"] == "branch_sum" and cur["factor_k"] == 1.0
    assert cur["balance_steps"] is None and cur["charge_balance_steps_module_ah"] is None
    assert cur["judged_mean_input_a"] == cur["judged_mean_branch_sum_a"] == pytest.approx(-16.0 * GAIN, abs=1e-11)

    step = syn["step"]
    start, last = int(np.flatnonzero(step == 5)[0]) - 1, int(np.flatnonzero(step == 6)[-1])
    rows = slice(start, last + 1)
    t, v, branch = syn["t"][rows], syn["v"][rows], syn["branch"][rows]
    judged, rest = step[rows] == 5, step[rows] == 6
    i_in = np.where(judged, branch.sum(axis=1), 0.0)                                # the rests of the record: 0 A
    dev = {"r0_pct": [2.0, -2.0, 2.0, -2.0]}
    soc0 = gm.initial_soc(syn["cells"], float(v[0]), deviation=dev)
    sim = gm.simulate(gm.ParallelGroup(syn["cells"], soc0=soc0, deviation=dev, dt_max=0.1), t, i_in)
    for name, mask in (("judged", judged), ("rest_after", rest)):
        expected = mt.segment_metrics(t, sim.v_term_v, v, i_in, sim.i_cell_a, branch, sim.soc, mask)
        assert report["metrics"][name] == as_json(expected), name
    assert report["metrics"]["judged"]["closure"]["all"]["max_abs_a"] == 0.0        # the plain sum is the input
    _head, series = read_series(tmp_path / "plain" / "simulated.csv")
    assert np.array_equal(np.array([float(r[4]) for r in series]), i_in)
    assert np.array_equal(np.array([float(r[5]) for r in series]), sim.v_term_v)

    pack = run_report([*record, "--platform-stage", str(S5), "--criteria", str(syn["limits"]), "--dt-max", "0.5",
                       "--input", "branch-sum", "--balance-steps", "8", "7"], tmp_path / "pack")
    assert pack["inputs"]["mode"] == "platform" and pack["inputs"]["current"]["balance_steps"] == [8, 7]
    assert pack["inputs"]["current"]["factor_k"] == pytest.approx(1.0 / GAIN, abs=1e-12)


def test_the_quantities_a_criteria_file_names_are_in_the_report(balance, tmp_path):
    """The paths of a criteria file for the judged step: the voltage in the core; per cell the error of the branch
    current as a fraction of the mean branch current in the core, under both reconciliations; per cell the error of
    the simulation over that of the equal split (below 1: closer than the equal split). On a record with a load in
    the core every one of them has a value, also the ``worst_cell`` that stands for every cell."""
    limits = {"judged.voltage.core.rmse_mv": {"max": 20.0}, "judged.voltage.core.max_abs_mv": {"max": 50.0}}
    for name in ("multiplicative", "additive"):
        block = f"judged.currents.core.{name}."
        for k in range(4):
            limits[block + f"simulated.cells.{k}.rmse_fraction"] = {"max": 0.05}
            limits[block + f"simulated.cells.{k}.max_abs_fraction"] = {"max": 0.10}
            limits[block + f"simulated_over_equal_split.cells.{k}.rmse_a_ratio"] = {"max": 1.0}
        limits[block + "simulated.worst_cell.rmse_fraction"] = {"max": 0.05}
        limits[block + "simulated.worst_cell.max_abs_fraction"] = {"max": 0.10}
        limits[block + "simulated_over_equal_split.worst_cell.rmse_a_ratio"] = {"max": 1.0}
    criteria = tmp_path / "criteria.json"
    criteria.write_text(json.dumps({"limits": limits}), encoding="utf-8")
    cells = [str(p) for p in balance["files"]]

    def verdicts(**how):
        report = rc.run_check(balance["records"][0.9], criteria, cells=cells, deviation_file=balance["model"],
                              dt_max=0.1, **how).report
        return report, [row["verdict"] for row in report["verdicts"].values()]

    report, got = verdicts(input_current="branch-sum", balance_steps=[7, 8])
    assert len(got) == 2 + 2 * (4 * 3 + 3) == 32 and set(got) == {"within"}
    core = report["metrics"]["judged"]["currents"]["core"]["multiplicative"]
    worst = core["simulated"]["worst_cell"]
    assert worst["rmse_fraction"] == max(c["rmse_fraction"] for c in core["simulated"]["cells"]) < 0.05
    assert 0.01 < worst["rmse_fraction"] < worst["max_abs_fraction"] < 0.10        # 1.9 % and 3.6 % of 4 A
    assert max(c["rmse_a_ratio"] for c in core["simulated_over_equal_split"]["cells"]) < 0.3
    # with the module current of this record (10 % low in the discharge) the voltage criteria are outside
    report, got = verdicts()
    assert got[:2] == ["outside", "within"] and "not assessable" not in got       # RMSE 27.5 mV, max 35.3 mV
    first = report["verdicts"]["judged.voltage.core.rmse_mv"]
    assert first["value"] > 25.0 and first["reason"].endswith(" is above the maximum 20")


def test_a_charge_balance_that_is_none_is_refused(balance, tmp_path, capsys):
    """Exit code 2, one line that says why, and no report: balance steps without the branch sum as input, a balance
    step that is missing, that occurs twice, that does not lie after the judged step or is named twice, a factor
    outside 0.5..2, and a judged step whose branch currents move no charge."""
    syn = balance
    out = tmp_path / "out"
    base = [*syn["common"], "--out", str(out)]
    record = ["--record", str(syn["records"][1.145])]
    twice = syn["step"].copy()
    twice[twice == 9] = 7                                                           # step 7 comes back after step 8
    looped = ["--record", str(write_record(tmp_path / "looped.csv", syn["t"], twice, syn["v"], syn["cur"],
                                           syn["branch"]))]

    def refused(args, text):
        assert rc.main(args) == 2
        err = capsys.readouterr().err
        assert err.startswith("error: ") and text in err and err.count("\n") == 1, err
        assert not out.exists()

    refused([*record, *base, "--balance-steps", "7", "8"], "--balance-steps needs --input branch-sum")
    refused([*record, *base, "--input", "module", "--balance-steps", "7"], "--balance-steps needs --input branch-sum")
    branch_sum = [*record, *base, "--input", "branch-sum", "--balance-steps"]
    refused([*branch_sum, "7", "12"], "the record has no row with Step_Index 12")
    refused([*looped, *base, "--input", "branch-sum", "--balance-steps", "7", "8"], "Step_Index 7 occurs 2 times")
    refused([*branch_sum, "2", "3"], "Step_Index 2 (rows 31-90) does not lie after the judged step (rows 261-560)")
    refused([*branch_sum, "5"], "Step_Index 5 (rows 261-560) does not lie after the judged step")
    refused([*branch_sum, "7", "8", "7"], "names a step twice")
    refused([*branch_sum, "8"], "a factor of 0.3695: outside 0.5..2")              # 1800 As against 1.015 x 4800 As
    refused([*branch_sum, "7", "8", "--judged-step", "3"], "outside 0.5..2")        # 4800 As against 1.015 x 200 As
    refused([*branch_sum, "7", "8", "--judged-step", "6"], "too little for a factor")   # a rest moves no charge
    cells = [str(p) for p in syn["files"]]
    with pytest.raises(rc.CheckError, match="one of module, branch-sum"):
        rc.run_check(syn["records"][1.0], syn["limits"], cells=cells, input_current="cells")
    with pytest.raises(SystemExit):                                                 # argparse knows the two inputs
        rc.main([*record, *base, "--input", "sum"])
    capsys.readouterr()
    # the function takes the spelling of the report too
    check = rc.run_check(syn["records"][1.0], syn["limits"], cells=cells, input_current="branch_sum",
                         balance_steps=[7, 8], dt_max=0.5)
    assert check.report["inputs"]["current"]["source"] == "branch_sum"
    assert check.report["inputs"]["current"]["factor_k"] == pytest.approx(1.0 / GAIN, abs=1e-12)


def test_the_charge_of_rows_is_their_value_held_to_the_next_row_of_the_record(tmp_path):
    """The hold of the simulation as seconds per row: to the next row, also across a step, and none for the last row
    of the record; the steps of a balance must be one stretch each, after the judged step."""
    path = tmp_path / "hold.csv"
    path.write_text("Test_Times,Step_Index,VoltageV,CurrentA,CurrentA_Cell_1\n"
                    + "".join(f"{t},{s},3.7,1,1\n" for t, s in ((0, 1), (1, 1), (3, 2), (6, 2), (10, 3), (15, 3))),
                    encoding="utf-8")
    rec = rc.read_record(path)
    assert rc.hold_seconds(rec, 0, 1).tolist() == [1.0, 2.0]                        # row 2 is held into step 2
    assert rc.hold_seconds(rec, 2, 3).tolist() == [3.0, 4.0]
    assert rc.hold_seconds(rec, 4, 5).tolist() == [5.0, 0.0]                        # the last row of the record
    assert rc.hold_seconds(rec, 0, 5).sum() == 15.0
    step = [1, 1, 2, 2, 5, 5, 6, 7, 7, 8, 9, 7]
    assert rc.balance_runs(step, (5, 4, 5), [8, 6]) == [(8, 9, 9), (6, 6, 6)]
    for steps in ([7], [2], [5], [4]):
        with pytest.raises(rc.CheckError):
            rc.balance_runs(step, (5, 4, 5), steps)


def test_a_record_is_read_by_the_names_of_its_header(tmp_path):
    """The columns are found by name wherever they stand (a byte-order mark and spaces around a name do not matter),
    cell k is the column CurrentA_Cell_k whatever the order in the file, an empty line is no row, and a value that
    is missing is refused only when a span needs it, with the line of the file."""
    path = tmp_path / "small.csv"
    head = chr(0xFEFF) + "Note, Test_Times ,Step_Index,VoltageV,CurrentA,CurrentA_Cell_2,CurrentA_Cell_1\r\n"
    path.write_bytes((head + "a,0,1,3.7,0.0,0.1,-0.1\r\n\r\nb,1.5,1.0,3.71,2.0,1.2,0.8\r\nc,2.5,2,,2.0,1.2,0.8\r\n")
                     .encode("utf-8"))
    rec = rc.read_record(path)
    assert rec.name == "small.csv" and rec.n_cells == 2 and rec.sha256 == sha256(path)
    assert rc.file_facts(path) == {"file": "small.csv", "sha256": sha256(path)}
    assert rec.t_s.tolist() == [0.0, 1.5, 2.5] and rec.step.tolist() == [1, 1, 2] and rec.line.tolist() == [2, 4, 5]
    assert rec.current_a.tolist() == [0.0, 2.0, 2.0] and rec.branch_a.tolist() == [[-0.1, 0.1], [0.8, 1.2], [0.8, 1.2]]
    assert np.isnan(rec.voltage_v[2])
    assert rc.span_arrays(rec, 0, 1)["voltage_v"].tolist() == [3.7, 3.71]
    with pytest.raises(rc.CheckError, match="line 5: VoltageV is empty or not a number"):
        rc.span_arrays(rec, 0, 2)
    (tmp_path / "half.csv").write_text("Test_Times,Step_Index,VoltageV,CurrentA,CurrentA_Cell_1\n0,1.5,3.7,0,0\n",
                                       encoding="utf-8")
    with pytest.raises(rc.CheckError, match="line 2: Step_Index is not a whole number"):
        rc.read_record(tmp_path / "half.csv")


def test_the_steps_of_a_record_are_stretches_of_one_step_index():
    step = [1, 1, 2, 2, 2, 4, 5, 5, 6, 5, 5, 5]
    assert rc.step_runs(step) == [(1, 0, 1), (2, 2, 4), (4, 5, 5), (5, 6, 7), (6, 8, 8), (5, 9, 11)]
    span = rc.choose_span(step, 5, occurrence=1)
    assert (span.start, span.judged, span.after, span.last) == (5, (5, 6, 7), (6, 8, 8), 8)
    span = rc.choose_span(step, 5, occurrence=2)
    assert (span.start, span.judged, span.after, span.last) == (8, (5, 9, 11), None, 11)
    assert rc.choose_span(step, 2).before == (1, 0, 1)
    for kwargs in ({"judged_step": 5}, {"judged_step": 5, "occurrence": 3}, {"judged_step": 1}, {"judged_step": 3}):
        with pytest.raises(rc.CheckError):
            rc.choose_span(step, **kwargs)
