"""Adapters that hand a Tier B job to MATLAB and return its result.json.

``batch``  : ``matlab -batch`` subprocess (robust, headless, ~20 s start-up per job).
``engine`` : MATLAB Engine for Python (shared idle session; used by the UI). Added when
             the Streamlit job runner lands; the job/result contract is identical.
"""

from typing import Optional

from .batch import MatlabNotFound, run_job_batch  # noqa: F401
from .engine import engine_available, run_job_engine, shared_sessions, shutdown_engine  # noqa: F401
from .live import LIVE_CSV, STOP_REQUEST, live_options, read_live, request_stop  # noqa: F401

# result.json fields that are run information (never verdicts), written by bms_engine.run_job from 2026-11-02 on
WARNINGS_KEY = "warnings"
HYST_IGNORED_KEY = "pack_initial_hysteresis_state_ignored"


def choose_adapter(requested: str = "auto") -> str:
    """'batch' | 'engine' | 'python' | 'auto'. Auto uses the engine only when a shared MATLAB session is
    already running (demo topology); otherwise batch, whose start-up cost equals a private
    engine start but needs no engine package. 'python' (the Python closed-loop engine of
    bms_core/pyengine, 2026-11-22) is used only when it is named; auto never chooses it."""
    if requested in ("batch", "engine", "python"):
        return requested
    return "engine" if shared_sessions() else "batch"


def _warning_text(w) -> str:
    if isinstance(w, dict):          # a MATLAB warning struct {identifier, message}
        ident, msg = str(w.get("identifier") or "").strip(), str(w.get("message") or "").strip()
        return f"{ident}: {msg}" if ident and msg else (msg or ident or str(w))
    return str(w).strip()


def warnings_list(x) -> list[str]:
    """``warnings`` as jsonencode may write a MATLAB string array: a plain string for one warning,
    [] or null for none, a list otherwise -> list of non-empty strings."""
    if x is None:
        return []
    items = list(x) if isinstance(x, (list, tuple)) else [x]
    return [t for t in (_warning_text(w) for w in items if w is not None) if t]


def flag(x) -> bool:
    """A MATLAB logical as jsonencode may write it (true/false, 0/1, a 1-element array); anything else is False."""
    if isinstance(x, bool):
        return x
    if isinstance(x, (int, float)):
        return x != 0
    if isinstance(x, str):
        return x.strip().lower() in ("true", "1", "yes")
    if isinstance(x, (list, tuple)) and len(x) == 1:
        return flag(x[0])
    return False


def engine_notes(result: Optional[dict]) -> dict:
    """Run information of an engine result (result.json, or the ``engine`` section of a run record):
    {"warnings": [str, ...], "hyst_ignored": bool}. Absent fields (older results) give [] and False."""
    result = result if isinstance(result, dict) else {}
    return {"warnings": warnings_list(result.get(WARNINGS_KEY)), "hyst_ignored": flag(result.get(HYST_IGNORED_KEY))}


def normalise_engine_notes(result: dict) -> dict:
    """In place, for the fields that are present: ``warnings`` -> list of strings, the hysteresis flag -> bool,
    so a run record carries one representation whatever jsonencode wrote. Absent fields stay absent."""
    if isinstance(result, dict):
        if WARNINGS_KEY in result:
            result[WARNINGS_KEY] = warnings_list(result[WARNINGS_KEY])
        if HYST_IGNORED_KEY in result:
            result[HYST_IGNORED_KEY] = flag(result[HYST_IGNORED_KEY])
    return result
