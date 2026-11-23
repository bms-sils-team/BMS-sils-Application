"""``python -m bms_core.pyengine run --job <job.json> --out <run folder> --dll <DUT DLL> [--toolchain msvc]
[--live '{"chunk_s": 2, "pace": 0}']``: one job in this process (the child process of the adapter). Exit code 0 when the
run wrote its result.json (whatever its engine_status), 2 for a usage error."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .loop import run_job_file


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bms_core.pyengine")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="run one Tier B job with the Python engine")
    r.add_argument("--job", required=True)
    r.add_argument("--out", required=True)
    r.add_argument("--dll", required=True)
    r.add_argument("--toolchain", default="msvc")
    r.add_argument("--live", default=None, help="the options of a run in pieces, as JSON")
    args = ap.parse_args(argv)
    live = json.loads(args.live) if args.live else None
    res = run_job_file(Path(args.job), Path(args.out), Path(args.dll), toolchain=args.toolchain, live=live)
    print(f"[bms_pyengine] {res.get('job_id', '')}: {res.get('engine_status')} "
          f"{res.get('error_reason') or ''}".rstrip(), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
