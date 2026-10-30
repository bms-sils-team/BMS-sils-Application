"""Adapters that hand a Tier B job to MATLAB and return its result.json.

``batch``  : ``matlab -batch`` subprocess (robust, headless, ~20 s start-up per job).
``engine`` : MATLAB Engine for Python (shared idle session; used by the UI). Added when
             the Streamlit job runner lands; the job/result contract is identical.
"""

from .batch import MatlabNotFound, run_job_batch  # noqa: F401
from .engine import engine_available, run_job_engine, shared_sessions, shutdown_engine  # noqa: F401


def choose_adapter(requested: str = "auto") -> str:
    """'batch' | 'engine' | 'auto'. Auto uses the engine only when a shared MATLAB session is
    already running (demo topology); otherwise batch, whose start-up cost equals a private
    engine start but needs no engine package."""
    if requested in ("batch", "engine"):
        return requested
    return "engine" if shared_sessions() else "batch"
