"""Run a Tier A DUT DLL in a worker process, so that a DUT that misbehaves cannot end or block the judging process.

A DUT is C code that runs in the process that loads it. One that calls ``exit()`` or ``abort()``, crashes fatally, or
never returns from a call (an endless loop, e.g. an ``Error_Handler`` stub of MCU code) would end or block the
``suite`` / ``run`` command or the Streamlit server without writing a result; ``exit(0)`` even ended the command with
exit code 0, the code of "finished, no FAIL" (review of 2026-11-08). The judging commands therefore load the DUT in a
worker process (:class:`IsolatedDut`) and run one scenario per request there:

* a request that does not answer within its time limit (``TIME_LIMIT_BASE_S`` + ``TIME_LIMIT_PER_TICK_S`` per tick,
  i.e. 5 s + 1 ms per tick by default; a correct DUT needs about 3 ms per 100 ticks) stops the worker and raises
  :class:`~bms_core.harness_a.dll_runner.DutRuntimeError` with DUT_RUNTIME;
* a worker that ends during a request (any exit code) raises DutRuntimeError with DUT_RUNTIME, naming the exit code;
* a call that raises inside the worker (ctypes turns an exception inside the DUT, such as an access violation, into
  OSError) raises DutRuntimeError with DUT_INTERFACE, as an in-process call does;
* after any of these the next request starts a new worker, which loads the same DLL again (its SHA-256 must be the
  same, else DUT_RECORD_MISMATCH).

The caller (bms_core/evidence/suite.py) reports that scenario INCONCLUSIVE with the reason code and goes on with the
next one; it is never a PASS or a FAIL. The worker loads the DLL with the same rules as in this process
(:class:`~bms_core.harness_a.dll_runner.DutDll`), so a DLL that cannot be loaded raises the same DutLoadError.

Protocol: the parent writes requests to the worker's stdin and reads answers from its stdout. A frame is two
little-endian 64-bit lengths, a JSON header and a binary block that holds the numpy arrays of the message (no pickle,
so the answers of a process that runs DUT code are read as data only). Before it loads any DUT the worker moves its
own file descriptors 0 and 1 away from the pipes (stdin from the null device, stdout to stderr), so a DUT that reads
stdin or prints cannot disturb the protocol; the worker's stderr goes to a temporary file whose tail is quoted when the
worker ends. A worker that cannot start at all (no "ready" message) raises :class:`WorkerUnavailable`: an environment
problem, not a DUT problem; the caller then runs the DUT in its own process and records that.
"""

from __future__ import annotations

import json
import os
import queue
import struct
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Optional

import numpy as np

from bms_core.dut_build import DUT_INTERFACE, DUT_RECORD_MISMATCH, DUT_RUNTIME

from .dll_runner import DutConfig, DutDll, DutLoadError, DutRuntimeError, StateV2, run_sequence

ROOT = Path(__file__).resolve().parents[2]
TIME_LIMIT_BASE_S = 5.0          # per scenario request, plus TIME_LIMIT_PER_TICK_S per tick
TIME_LIMIT_PER_TICK_S = 0.001
ENV_TIME_LIMIT = "BMS_DUT_TIME_LIMIT_S"     # overrides TIME_LIMIT_BASE_S (seconds, > 0)
START_TIMEOUT_S = 60.0           # worker start (Python + numpy import) until its "ready" message
LOAD_TIMEOUT_S = 60.0            # loading the DLL in the worker (DllMain runs DUT code)
_MAX_HEADER = 64 * 1024 * 1024
_MAX_PAYLOAD = 2 * 1024 * 1024 * 1024
_FRAME = struct.Struct("<QQ")

# Windows exit codes of a process that ended abnormally (NTSTATUS), for the reason line
_EXIT_TEXT = {
    0: "an exit of the process, for example exit(0) in the DUT",
    3: "abort() without fail-fast",
    0x40000015: "fatal application exit (abort)",
    0xC0000005: "access violation",
    0xC000001D: "illegal instruction",
    0xC0000094: "integer division by zero",
    0xC00000FD: "stack overflow",
    0xC0000374: "heap corruption",
    0xC0000409: "fail-fast: abort() or a buffer-overrun check",
}


class WorkerUnavailable(RuntimeError):
    """The worker process could not be started (an environment problem, not a DUT problem)."""


def default_time_limit_base_s() -> float:
    """The base of the per-scenario time limit: BMS_DUT_TIME_LIMIT_S when it is set to a positive number, else 5 s."""
    try:
        v = float(os.environ.get(ENV_TIME_LIMIT, ""))
        return v if v > 0 else TIME_LIMIT_BASE_S
    except ValueError:
        return TIME_LIMIT_BASE_S


# ------------------------------------------------------------------------------------------------ framing
def _encode(msg: dict) -> bytes:
    arrays: list[np.ndarray] = []

    def enc(x):
        if isinstance(x, np.ndarray):
            a = np.ascontiguousarray(x)
            if a.dtype.kind not in "biuf":
                raise TypeError(f"arrays of dtype {a.dtype} are not sent")
            arrays.append(a)
            return {"__array__": len(arrays) - 1}
        if isinstance(x, dict):
            return {str(k): enc(v) for k, v in x.items()}
        if isinstance(x, (list, tuple)):
            return [enc(v) for v in x]
        if isinstance(x, (np.integer,)):
            return int(x)
        if isinstance(x, (np.floating,)):
            return float(x)
        if isinstance(x, Path):
            return str(x)
        return x

    body = enc(msg)
    meta, off = [], 0
    for a in arrays:
        le = a.astype(a.dtype.newbyteorder("<"), copy=False)
        meta.append({"dtype": le.dtype.str, "shape": list(le.shape), "offset": off, "nbytes": le.nbytes})
        off += le.nbytes
    header = json.dumps({"body": body, "arrays": meta}, allow_nan=True).encode("utf-8")
    payload = b"".join(np.ascontiguousarray(a.astype(a.dtype.newbyteorder("<"), copy=False)).tobytes() for a in arrays)
    return _FRAME.pack(len(header), len(payload)) + header + payload


def _decode(header: bytes, payload: bytes) -> dict:
    h = json.loads(header.decode("utf-8"))
    arrays = []
    for m in h.get("arrays") or []:
        dt = np.dtype(str(m["dtype"]))
        if dt.kind not in "biuf":
            raise ValueError(f"unexpected array dtype {dt}")
        off, nb = int(m["offset"]), int(m["nbytes"])
        if off < 0 or nb < 0 or off + nb > len(payload):
            raise ValueError("array outside the payload")
        arrays.append(np.frombuffer(payload[off:off + nb], dtype=dt).reshape([int(s) for s in m["shape"]]).copy())

    def dec(x):
        if isinstance(x, dict):
            if set(x) == {"__array__"}:
                return arrays[int(x["__array__"])]
            return {k: dec(v) for k, v in x.items()}
        if isinstance(x, list):
            return [dec(v) for v in x]
        return x

    return dec(h["body"])


def _read_exact(stream, n: int) -> bytes:
    chunks, got = [], 0
    while got < n:
        b = stream.read(n - got)
        if not b:
            raise EOFError("stream closed")
        chunks.append(b)
        got += len(b)
    return b"".join(chunks)


def _recv(stream) -> dict:
    head = stream.read(_FRAME.size)
    if not head:
        raise EOFError("stream closed")
    if len(head) < _FRAME.size:
        head += _read_exact(stream, _FRAME.size - len(head))
    nh, npay = _FRAME.unpack(head)
    if nh > _MAX_HEADER or npay > _MAX_PAYLOAD:
        raise ValueError(f"frame too large (header {nh} bytes, payload {npay} bytes): not a worker message")
    return _decode(_read_exact(stream, nh), _read_exact(stream, npay) if npay else b"")


def _send(stream, msg: dict) -> None:
    data = memoryview(_encode(msg))
    while len(data):
        n = stream.write(data)
        if n is None:           # a buffered stream writes everything
            break
        data = data[n:]
    stream.flush()


def _state_to_msg(state) -> Optional[dict]:
    if state is None:
        return None
    if isinstance(state, StateV2):
        return {"kind": "v2", "count": [int(x) for x in state.count], "tripped": [int(x) for x in state.tripped]}
    chans = [getattr(state, ch) for ch in ("cov", "cuv", "occ", "ocd")]      # v1 _State structure
    return {"kind": "v1", "count": [int(c.count) for c in chans], "tripped": [int(c.tripped) for c in chans]}


def _state_from_msg(msg: Optional[dict]):
    if not msg:
        return None
    if msg.get("kind") == "v2":
        return StateV2(list(msg["count"]), list(msg["tripped"]))
    from .dll_runner import _ChannelState, _State
    return _State(*[_ChannelState(int(c), int(t)) for c, t in zip(msg["count"], msg["tripped"])])


def exit_code_text(rc: Optional[int]) -> str:
    if rc is None:
        return "exit code unknown"
    u = rc & 0xFFFFFFFF
    text = _EXIT_TEXT.get(u)
    return f"exit code {rc}" + (f" = 0x{u:08X}" if u > 0xFFFF else "") + (f": {text}" if text else "")


# ------------------------------------------------------------------------------------------------ parent side
_EOF = object()
_TIMEOUT = object()


def _reader_loop(stream, q: "queue.Queue") -> None:
    try:
        while True:
            q.put(_recv(stream))
    except EOFError:
        q.put(_EOF)
    except Exception as e:  # noqa: BLE001 - a frame that cannot be read ends the worker's answers
        q.put(e)


class IsolatedDut:
    """A DUT DLL loaded in a worker process (module docstring). Raises DutLoadError when the DLL cannot be loaded (the
    same rules and codes as :class:`DutDll`; DUT_RUNTIME when the DUT ends or blocks the worker while it is loaded) and
    WorkerUnavailable when no worker can be started.

    After loading it has the attributes of DutDll that the judging code reads: ``path``, ``sha256``, ``loaded_path``,
    ``exports``, ``build_record``, ``record_status``, ``interface``, ``entry``, ``channels``, ``signals``; plus
    ``pid`` (of the current worker), ``restarts`` and ``isolated`` (True). :meth:`run_sequence` runs one tick sequence
    there and returns the same log dict as :func:`bms_core.harness_a.run_sequence`.
    """

    isolated = True

    def __init__(self, path, entry: str = "caller", *, interface: Optional[str] = None, require_record: bool = False,
                 time_limit_base_s: float = TIME_LIMIT_BASE_S, time_limit_per_tick_s: float = TIME_LIMIT_PER_TICK_S,
                 start_timeout_s: float = START_TIMEOUT_S, load_timeout_s: float = LOAD_TIMEOUT_S):
        self.path = Path(path)
        self._open = {"op": "open", "path": str(self.path), "entry": entry, "interface": interface,
                      "require_record": bool(require_record)}
        self.time_limit_base_s = float(time_limit_base_s)
        self.time_limit_per_tick_s = float(time_limit_per_tick_s)
        self.start_timeout_s = float(start_timeout_s)
        self.load_timeout_s = float(load_timeout_s)
        self._proc: Optional[subprocess.Popen] = None
        self._queue: Optional[queue.Queue] = None
        self._err = None
        self.pid: Optional[int] = None
        self.restarts = 0
        self.sha256: Optional[str] = None
        info = self._start()
        for k in ("sha256", "loaded_path", "exports", "build_record", "record_status", "interface", "entry"):
            setattr(self, k, info.get(k))
        self.loaded_path = Path(self.loaded_path) if self.loaded_path else None
        self.channels = tuple(info.get("channels") or ())
        self.signals = tuple(info.get("signals") or ())

    # -- process handling ----------------------------------------------------------------------------------
    def _spawn(self) -> None:
        env = dict(os.environ)
        env["PYTHONPATH"] = str(ROOT) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        env["PYTHONIOENCODING"] = "utf-8"
        cmd = [sys.executable] + (["-P"] if sys.version_info >= (3, 11) else []) + \
            ["-m", "bms_core.harness_a.worker", "--serve", "--parent-pid", str(os.getpid())]
        self._err = tempfile.TemporaryFile()
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        try:
            self._proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self._err, cwd=str(ROOT),
                                          env=env, creationflags=flags)
        except OSError as e:
            self._discard()
            raise WorkerUnavailable(f"{sys.executable} could not be started: {e}") from e
        self.pid = self._proc.pid
        self._queue = queue.Queue()
        threading.Thread(target=_reader_loop, args=(self._proc.stdout, self._queue), daemon=True,
                         name=f"dut-worker-{self.pid}").start()

    def _wait(self, timeout_s: float):
        try:
            return self._queue.get(timeout=max(0.01, timeout_s))
        except queue.Empty:
            return _TIMEOUT

    def _stderr_tail(self, limit: int = 300) -> str:
        try:
            self._err.flush()
            self._err.seek(0)
            data = self._err.read()
        except (OSError, ValueError, AttributeError):
            return ""
        text = data.decode("utf-8", errors="replace")
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        tail = " | ".join(lines[-3:])
        return tail if len(tail) <= limit else "..." + tail[-limit:]

    def _kill(self) -> Optional[int]:
        """Stop the current worker (if any) and return its exit code."""
        p, rc = self._proc, None
        if p is not None:
            if p.poll() is None:
                try:
                    p.kill()
                except OSError:
                    pass
            try:
                rc = p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                rc = None
        return rc

    def _discard(self) -> None:
        for s in (getattr(self._proc, "stdin", None), getattr(self._proc, "stdout", None)):
            try:
                if s is not None:
                    s.close()
            except OSError:
                pass
        try:
            if self._err is not None:
                self._err.close()
        except OSError:
            pass
        self._proc, self._queue, self._err = None, None, None

    def _ended(self, what: str, timeout_s: Optional[float]) -> DutRuntimeError:
        """The current worker did not answer: stop it, and describe why as a DUT_RUNTIME error."""
        alive = self._proc is not None and self._proc.poll() is None
        rc = self._kill()
        tail = self._stderr_tail()
        pid = self.pid
        self._discard()
        if alive and timeout_s is not None:
            reason = (f"the DUT did not return within {timeout_s:.1f} s while {what} (time limit {self.time_limit_base_s:g} s "
                      f"+ {self.time_limit_per_tick_s * 1000:g} ms per tick); the worker process was stopped")
            detail = {"worker_pid": pid, "time_limit_s": round(timeout_s, 3)}
        else:
            reason = f"the DUT ended the worker process while {what} ({exit_code_text(rc)})"
            detail = {"worker_pid": pid, "exit_code": rc}
        if tail:
            reason += f"; worker output: {tail}"
            detail["worker_output"] = tail
        return DutRuntimeError(DUT_RUNTIME, reason, detail)

    def _request(self, msg: dict, timeout_s: float, what: str) -> dict:
        try:
            _send(self._proc.stdin, msg)
        except (OSError, ValueError):
            raise self._ended(what, None) from None
        reply = self._wait(timeout_s)
        if reply is _TIMEOUT:
            raise self._ended(what, timeout_s)
        if reply is _EOF:
            raise self._ended(what, None)
        if isinstance(reply, Exception):
            err = self._ended(what, None)
            err.reason = f"the worker's answer could not be read while {what} ({type(reply).__name__}: {reply}); {err.reason}"
            err.args = (f"{err.reason_code}: {err.reason}",)
            raise err
        return reply

    def _start(self) -> dict:
        """Start a worker, wait for it to be ready, and load the DLL there; returns the DLL's attributes."""
        self._spawn()
        ready = self._wait(self.start_timeout_s)
        if not (isinstance(ready, dict) and ready.get("op") == "ready"):
            rc = self._kill()
            tail = self._stderr_tail()
            self._discard()
            why = ("no answer within %.0f s" % self.start_timeout_s) if ready is _TIMEOUT else exit_code_text(rc)
            raise WorkerUnavailable(f"the DUT worker process did not start ({why})" + (f": {tail}" if tail else ""))
        try:
            reply = self._request(self._open, self.load_timeout_s, f"loading {self.path.name}")
        except DutRuntimeError as e:
            raise DutLoadError(e.reason_code, e.reason, self.path) from None
        if reply.get("ok"):
            return reply.get("info") or {}
        err = reply.get("error") or {}
        self.close()
        if err.get("kind") == "load":
            raise DutLoadError(err.get("reason_code") or DUT_INTERFACE, err.get("reason") or "the DLL cannot be loaded", self.path)
        raise _rebuild_exception(err)

    def _restart(self) -> None:
        self.restarts += 1
        try:
            info = self._start()
        except DutLoadError as e:
            raise DutRuntimeError(e.reason_code, f"the worker was restarted after a failed call, and loading the DLL again "
                                                 f"failed: {e.reason}", {"restarts": self.restarts}) from None
        except WorkerUnavailable as e:
            raise DutRuntimeError(DUT_RUNTIME, f"the worker was stopped after a failed call and could not be restarted: {e}",
                                  {"restarts": self.restarts}) from None
        if self.sha256 and str(info.get("sha256") or "").lower() != str(self.sha256).lower():
            self.close()
            raise DutRuntimeError(DUT_RECORD_MISMATCH, f"{self.path.name} changed on disk during the run (sha256 "
                                                       f"{str(self.sha256)[:12]}... at the start, {str(info.get('sha256'))[:12]}... "
                                                       f"now); rebuild and run again", {"restarts": self.restarts})

    # -- use -----------------------------------------------------------------------------------------------
    def time_limit_s(self, n_ticks: int) -> float:
        return self.time_limit_base_s + self.time_limit_per_tick_s * max(0, int(n_ticks))

    def run_sequence(self, config: DutConfig, inputs, *, ts_s: float = 0.1, initial_state=None,
                     time_limit_s: Optional[float] = None, commands=None) -> dict:
        """One tick sequence through the DUT in the worker (see :func:`bms_core.harness_a.run_sequence`). Raises
        DutRuntimeError when the call does not complete (module docstring); other errors of the harness are raised as
        their own type, as in this process."""
        if self._proc is None:
            self._restart()
        inputs = np.asarray(inputs, dtype=np.float64)
        n = int(inputs.shape[0]) if inputs.ndim else 0
        limit = float(time_limit_s) if time_limit_s is not None else self.time_limit_s(n)
        t, d = config.as_flat()
        msg = {"op": "run", "thresholds": [float(x) for x in t], "delays": [int(x) for x in d], "inputs": inputs,
               "ts_s": float(ts_s), "initial_state": _state_to_msg(initial_state)}
        if commands is not None:                     # the command values of every tick, for a DUT with the command entry
            msg["commands"] = np.asarray(commands, dtype=np.float64)
        reply = self._request(msg, limit, f"running {n} ticks")
        if reply.get("ok"):
            log = reply["log"]
            log["ts_s"] = float(log.get("ts_s", ts_s))
            return log
        err = reply.get("error") or {}
        if err.get("kind") == "dut_call":
            # an exception inside the DUT: its process state is not trusted any more, the next request gets a new worker
            self._kill()
            self._discard()
            raise DutRuntimeError(DUT_INTERFACE, f"the call into the DUT raised {err.get('type', 'OSError')}: "
                                                 f"{' '.join(str(err.get('message', '')).split())} (a crash inside the DUT or "
                                                 f"an entry signature that does not match the v2 contract)",
                                  {"exception": err.get("type", "OSError"), "isolated": True})
        raise _rebuild_exception(err)

    def close(self) -> None:
        if self._proc is None:
            return
        try:
            if self._proc.poll() is None:
                _send(self._proc.stdin, {"op": "close"})
                self._proc.wait(timeout=5)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            pass
        self._kill()
        self._discard()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def __del__(self):
        try:
            self.close()
        except Exception:  # noqa: BLE001 - interpreter shutdown
            pass


def _rebuild_exception(err: dict) -> Exception:
    """An error of the harness code in the worker as an exception of the same built-in type here (not a DUT problem)."""
    import builtins
    name, message = str(err.get("type") or "RuntimeError"), str(err.get("message") or "")
    cls = getattr(builtins, name, None)
    if isinstance(cls, type) and issubclass(cls, Exception) and not issubclass(cls, OSError):
        try:
            return cls(f"{message} (in the DUT worker process)")
        except Exception:  # noqa: BLE001 - an exception type with another constructor
            pass
    return RuntimeError(f"{name} in the DUT worker process: {message}")


# ------------------------------------------------------------------------------------------------ worker side
def _quiet_crash_dialogs() -> None:
    """No Windows error dialog may wait for a click when the DUT crashes the worker."""
    if os.name != "nt":
        return
    try:
        import ctypes
        sem_failcriticalerrors, sem_nogpfaulterrorbox, sem_noopenfileerrorbox = 0x0001, 0x0002, 0x8000
        ctypes.windll.kernel32.SetErrorMode(sem_failcriticalerrors | sem_nogpfaulterrorbox | sem_noopenfileerrorbox)
    except Exception:  # noqa: BLE001
        pass


def _watch_parent(parent_pid: Optional[int]) -> None:
    """End this worker when the process that started it ends, also while a DUT call is looping (ctypes releases the
    GIL during the call, so this thread still runs): a killed CLI or Streamlit server leaves no worker behind."""
    if not parent_pid:
        return

    def wait_windows():
        import ctypes
        synchronize, infinite = 0x00100000, 0xFFFFFFFF
        k32 = ctypes.windll.kernel32
        handle = k32.OpenProcess(synchronize, False, int(parent_pid))
        if handle:
            k32.WaitForSingleObject(handle, infinite)
        os._exit(3)

    def poll_posix():
        while os.getppid() == int(parent_pid):
            time.sleep(1.0)
        os._exit(3)

    threading.Thread(target=wait_windows if os.name == "nt" else poll_posix, daemon=True, name="parent-watch").start()


def _info(dll: DutDll) -> dict:
    return {"sha256": dll.sha256, "loaded_path": str(dll.loaded_path), "exports": list(dll.exports),
            "build_record": dll.build_record, "record_status": dll.record_status, "interface": dll.interface,
            "entry": dll.entry, "channels": list(dll.channels), "signals": list(dll.signals), "path": str(dll.path)}


def _serve(parent_pid: Optional[int] = None) -> int:
    _watch_parent(parent_pid)
    proto_in = os.fdopen(os.dup(0), "rb", buffering=0)
    proto_out = os.fdopen(os.dup(1), "wb", buffering=0)
    devnull = os.open(os.devnull, os.O_RDWR)
    os.dup2(devnull, 0)                 # a DUT that reads stdin reads nothing
    os.dup2(2, 1)                       # a DUT that prints writes to the worker's stderr file
    sys.stdin = open(os.devnull, "r", encoding="utf-8")
    sys.stdout = sys.stderr
    _quiet_crash_dialogs()
    _send(proto_out, {"op": "ready", "pid": os.getpid(), "python": sys.version.split()[0]})
    dll: Optional[DutDll] = None
    while True:
        try:
            msg = _recv(proto_in)
        except EOFError:
            return 0
        op = msg.get("op")
        try:
            if op == "open":
                try:
                    dll = DutDll(Path(msg["path"]), entry=msg.get("entry") or "caller", interface=msg.get("interface"),
                                 require_record=bool(msg.get("require_record")))
                    reply = {"ok": True, "info": _info(dll)}
                except DutLoadError as e:
                    reply = {"ok": False, "error": {"kind": "load", "reason_code": e.reason_code, "reason": e.reason}}
            elif op == "run":
                if dll is None:
                    raise RuntimeError("no DUT loaded in the worker")
                cfg = DutConfig.from_flat(msg["thresholds"], msg["delays"])
                try:
                    log = run_sequence(dll, cfg, msg["inputs"], ts_s=float(msg["ts_s"]),
                                       initial_state=_state_from_msg(msg.get("initial_state")),
                                       commands=msg.get("commands"))
                    reply = {"ok": True, "log": log}
                except OSError as e:            # ctypes: an exception inside the DUT (e.g. an access violation)
                    reply = {"ok": False, "error": {"kind": "dut_call", "type": type(e).__name__, "message": str(e)}}
            elif op == "close":
                _send(proto_out, {"ok": True})
                return 0
            else:
                raise ValueError(f"unknown request {op!r}")
        except Exception as e:  # noqa: BLE001 - an error of the harness code is answered, never a silent exit
            reply = {"ok": False, "error": {"kind": "harness", "type": type(e).__name__, "message": str(e)}}
        _send(proto_out, reply)


def main(argv: Optional[list] = None) -> int:
    """The command line of the worker process, ``python -m bms_core.harness_a.worker --serve [--parent-pid PID]``; the
    launcher of the standalone bundle (bms_core/standalone.py) calls it for the same command."""
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ["--serve"] and (len(argv) == 1 or (len(argv) == 3 and argv[1] == "--parent-pid" and argv[2].isdigit())):
        return _serve(int(argv[2]) if len(argv) == 3 else None)
    print("bms_core.harness_a.worker is started by bms_core (IsolatedDut); it serves requests on stdin with "
          "--serve [--parent-pid PID]", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
