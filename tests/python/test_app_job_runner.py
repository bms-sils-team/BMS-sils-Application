"""The closed-loop job queue of the app (JobRunner) never leaves a job QUEUED.

Review finding of 2026-11-10: a job that page ⑤ submitted in the moment the worker thread ended stayed QUEUED until
the next submit. The worker had found no QUEUED job and was about to return, but its thread was still alive, so
submit() started no new one. Now the worker gives up its place (``self.thread = None``) under the same lock in which
it found no job: a submit lands either before that look, and the worker runs the job, or after it, and submit starts
a new worker.

Clearing the list (asked for by the lead on 2026-12-02): the rows of ended runs stayed on page ⑤ until the app was
closed, also after the page was loaded again, because the runner lives in the app and not in a browser tab.
``clear_finished`` takes the jobs that have ended out of the list the page shows, and only those: a job that runs or
waits stays in the list. It removes no job: page ⑥ finds the job of a run of this session in the runner (the
scenario, the DUT and the requirement set a trial of another recovery level needs).

The class is taken out of app/streamlit_app.py by its syntax tree and run with stand-ins for the requirement loader,
the run-folder allocator and the Tier B runner, so these tests need no Streamlit session and start no MATLAB.
"""

from __future__ import annotations

import ast
import threading
import time
import types
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app" / "streamlit_app.py"
WAIT_S = 10.0


class _Recorder:
    """Stand-in for tier_b.run_tier_b: records the calls and how many ran at the same time."""

    def __init__(self) -> None:
        self.calls: list[dict] = []
        self.running = 0
        self.max_running = 0
        self._lock = threading.Lock()

    def run_tier_b(self, spec, rs, dut_desc, dut_params, *, out_dir, cancel):
        with self._lock:
            self.running += 1
            self.max_running = max(self.max_running, self.running)
        time.sleep(0.02)
        with self._lock:
            self.running -= 1
            self.calls.append({"scenario": spec.id, "thread": threading.current_thread(), "out_dir": out_dir})
        return {"engine": {"engine_status": "ok"}, "results": {"verdict": "PASS", "checks": []}}


def _job_runner(recorder: _Recorder):
    """A JobRunner of the app's own class, with the three things its worker calls replaced."""
    tree = ast.parse(APP.read_text(encoding="utf-8"))
    node = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "JobRunner")
    counter = iter(range(1, 1000))
    namespace = {
        "threading": threading, "time": time, "datetime": datetime, "Path": Path, "ScenarioSpec": object,
        "load_requirement_set": lambda path: {"path": path},
        "run_ids": types.SimpleNamespace(new_run_dir=lambda root: Path(root) / f"RUN-TEST-{next(counter):04d}"),
        "tier_b": types.SimpleNamespace(run_tier_b=recorder.run_tier_b),
    }
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(APP), "exec"), namespace)
    return namespace["JobRunner"]()


class _GateLock:
    """The runner's lock, able to hold a worker right after it left the lock with nothing to do: the moment in which
    the worker has decided to end and its thread is still alive."""

    def __init__(self, runner) -> None:
        self._lock = threading.Lock()
        self._runner = runner
        self.armed = False
        self.reached = threading.Event()      # a worker found no job and left the lock
        self.release = threading.Event()      # the test lets that worker end

    def __enter__(self):
        self._lock.acquire()
        return self

    def __exit__(self, *exc) -> bool:
        idle = not any(j["status"] in ("QUEUED", "RUNNING") for j in self._runner.jobs)    # read under the lock
        hold = self.armed and idle and threading.current_thread() is not threading.main_thread()
        if hold:
            self.armed = False
        self._lock.release()
        if hold:
            self.reached.set()
            self.release.wait(WAIT_S)
        return False


def _spec(name: str):
    return types.SimpleNamespace(id=name)


def _wait_until(done, timeout_s: float = WAIT_S) -> bool:
    end = time.monotonic() + timeout_s
    while time.monotonic() < end:
        if done():
            return True
        time.sleep(0.01)
    return done()


def _submit(runner, name: str, tmp_path: Path) -> dict:
    return runner.submit(_spec(name), tmp_path / "reqset.yaml", {"entry": "bms_dut_step_v2"}, {"thresholds": []}, tmp_path)


def test_a_job_submitted_while_the_worker_ends_is_run(tmp_path):
    recorder = _Recorder()
    runner = _job_runner(recorder)
    gate = _GateLock(runner)
    runner.lock = gate
    gate.armed = True

    first = _submit(runner, "SCN-FIRST", tmp_path)
    assert gate.reached.wait(WAIT_S), "the worker never ran out of jobs"
    assert first["status"] == "DONE"
    old_worker = recorder.calls[0]["thread"]
    assert old_worker.is_alive()                      # the window: the worker found nothing more, its thread still lives

    second = _submit(runner, "SCN-SECOND", tmp_path)
    try:
        finished = _wait_until(lambda: second["status"] not in ("QUEUED", "RUNNING"))
    finally:
        gate.release.set()
        old_worker.join(WAIT_S)
    assert finished, f"the job stayed {second['status']}: no worker took it"
    assert second["status"] == "DONE" and second["out_dir"] is not None
    assert [c["scenario"] for c in recorder.calls] == ["SCN-FIRST", "SCN-SECOND"]
    assert recorder.calls[1]["thread"] is not old_worker
    assert recorder.max_running == 1


def test_queued_jobs_run_in_order_one_at_a_time(tmp_path):
    recorder = _Recorder()
    runner = _job_runner(recorder)
    jobs = [_submit(runner, f"SCN-{k}", tmp_path) for k in range(6)]
    assert _wait_until(lambda: all(j["status"] == "DONE" for j in jobs)), [j["status"] for j in jobs]
    assert [c["scenario"] for c in recorder.calls] == [f"SCN-{k}" for k in range(6)]
    assert recorder.max_running == 1
    assert len({c["out_dir"] for c in recorder.calls}) == 6

    # after the queue ran empty, the next submit starts a worker again
    later = _submit(runner, "SCN-LATER", tmp_path)
    assert _wait_until(lambda: later["status"] == "DONE"), later["status"]
    assert recorder.max_running == 1


def test_a_queued_job_can_be_cancelled_before_it_starts(tmp_path):
    recorder = _Recorder()
    started, hold = threading.Event(), threading.Event()
    plain = recorder.run_tier_b

    def slow(spec, rs, dut_desc, dut_params, *, out_dir, cancel):
        started.set()
        hold.wait(WAIT_S)
        return plain(spec, rs, dut_desc, dut_params, out_dir=out_dir, cancel=cancel)

    recorder.run_tier_b = slow                        # before the runner is made: it takes the function as it is then
    runner = _job_runner(recorder)
    running = _submit(runner, "SCN-RUNNING", tmp_path)
    assert started.wait(WAIT_S)
    waiting = _submit(runner, "SCN-WAITING", tmp_path)
    runner.cancel(waiting["id"])
    assert waiting["status"] == "CANCELLED"
    hold.set()
    assert _wait_until(lambda: running["status"] == "DONE"), running["status"]
    assert _wait_until(lambda: runner.thread is None or not runner.thread.is_alive())
    assert [c["scenario"] for c in recorder.calls] == ["SCN-RUNNING"]


def test_clearing_takes_the_ended_jobs_out_of_the_list_and_keeps_every_job(tmp_path):
    recorder = _Recorder()
    started, hold = threading.Event(), threading.Event()
    plain = recorder.run_tier_b

    def slow(spec, rs, dut_desc, dut_params, *, out_dir, cancel):
        if spec.id == "SCN-RUNNING":
            started.set()
            hold.wait(WAIT_S)
        return plain(spec, rs, dut_desc, dut_params, out_dir=out_dir, cancel=cancel)

    recorder.run_tier_b = slow                        # before the runner is made: it takes the function as it is then
    runner = _job_runner(recorder)
    ended = [_submit(runner, f"SCN-{k}", tmp_path) for k in range(2)]
    assert _wait_until(lambda: all(j["status"] == "DONE" for j in ended)), [j["status"] for j in ended]
    running = _submit(runner, "SCN-RUNNING", tmp_path)
    assert started.wait(WAIT_S)
    waiting = _submit(runner, "SCN-WAITING", tmp_path)
    cancelled = _submit(runner, "SCN-CANCELLED", tmp_path)
    runner.cancel(cancelled["id"])
    every = ended + [running, waiting, cancelled]

    assert runner.clear_finished() == 3               # the two that ran and the one that was cancelled
    assert runner.jobs == every                       # no job is removed: page ⑥ finds the job of a run of this session
    assert [bool(j.get("cleared")) for j in every] == [True, True, False, False, True]
    assert runner.clear_finished() == 0               # nothing has ended since
    assert ended[0]["out_dir"] is not None and ended[0]["record"]["results"]["verdict"] == "PASS"   # what page ⑥ reads of a job

    hold.set()
    assert _wait_until(lambda: running["status"] == "DONE" and waiting["status"] == "DONE"), (running["status"], waiting["status"])
    assert [c["scenario"] for c in recorder.calls] == ["SCN-0", "SCN-1", "SCN-RUNNING", "SCN-WAITING"]   # clearing stops no job
    assert runner.clear_finished() == 2 and all(j.get("cleared") for j in every)
