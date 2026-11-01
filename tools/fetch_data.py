#!/usr/bin/env python3
"""Resumable, segmented download of one Zenodo file (Range requests, retries, checksum).

Why: browser downloads of the 11 GB Expt 4 archive restart from zero after every Wi-Fi drop
(Zenodo sends no ETag/Last-Modified, so Chrome cannot resume), and one connection to
zenodo.org runs well under 1 MB/s from here. This tool keeps a `.part` file plus a
`.parts.json` state file, downloads fixed segments over several connections, retries every
segment until it succeeds, and verifies the MD5 published on the Zenodo record.

Usage (from the repository root; re-running the same command resumes):
  python tools/fetch_data.py 10637534 "Expt 4 - Drive Cycle Aging (Control).zip" --dest ../data/zenodo_10637534
  python tools/fetch_data.py 7235858 "Battery Degradation Data.zip" --dest ../data/zenodo_7235858 --connections 4
Standard library only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

UA = {"User-Agent": "bms-sils-fetch/1.0 (resumable Zenodo downloader)"}


def record_file(record_id: str, name: str) -> dict:
    with urllib.request.urlopen(urllib.request.Request(f"https://zenodo.org/api/records/{record_id}", headers=UA), timeout=60) as r:
        rec = json.load(r)
    for f in rec.get("files", []):
        if f["key"] == name:
            return {"size": int(f["size"]), "md5": (f.get("checksum") or "").replace("md5:", ""), "url": f["links"]["self"]}
    raise SystemExit(f"file {name!r} is not on record {record_id}; files: {[f['key'] for f in rec.get('files', [])]}")


class State:
    """Set of finished segment indices, persisted after every segment."""

    def __init__(self, path: Path, n_segments: int):
        self.path, self.lock, self.n = path, threading.Lock(), n_segments
        self.done: set[int] = set()
        if path.exists():
            try:
                saved = json.loads(path.read_text(encoding="utf-8"))
                if saved.get("n") == n_segments:
                    self.done = set(saved["done"])
            except Exception:  # noqa: BLE001 - a damaged state file just means "start over"
                self.done = set()

    def mark(self, i: int) -> None:
        with self.lock:
            self.done.add(i)
            self.path.write_text(json.dumps({"done": sorted(self.done), "n": self.n}), encoding="utf-8")


def fetch_segment(url: str, part: Path, start: int, end: int, state: State, idx: int, progress, stop: threading.Event, log) -> None:
    attempt = 0
    while not stop.is_set():
        attempt += 1
        got = 0
        try:
            req = urllib.request.Request(url, headers={**UA, "Range": f"bytes={start}-{end}"})
            with urllib.request.urlopen(req, timeout=120) as r, open(part, "r+b") as fh:
                if r.status != 206:
                    raise OSError(f"expected 206 Partial Content, got {r.status}")
                fh.seek(start)
                while True:
                    chunk = r.read(1 << 20)
                    if not chunk:
                        break
                    fh.write(chunk)
                    got += len(chunk)
                    progress(len(chunk))
            if got != end - start + 1:
                raise OSError(f"short read: {got} of {end - start + 1} bytes")
            state.mark(idx)
            return
        except urllib.error.HTTPError as e:
            progress(-got)
            wait = int(e.headers.get("Retry-After", "0") or 0) if e.code in (429, 503) else 0
            delay = max(wait, min(60, 2 ** min(attempt, 6)))
            if attempt in (1, 5, 20) or attempt % 50 == 0:
                log(f"segment {idx}: HTTP {e.code} (attempt {attempt}), retrying in {delay} s")
            time.sleep(delay)
        except Exception as e:  # noqa: BLE001 - network drop, timeout, reset: wait, then redo the segment
            progress(-got)
            delay = min(60, 2 ** min(attempt, 6))
            if attempt in (1, 5, 20) or attempt % 50 == 0:
                log(f"segment {idx}: {type(e).__name__}: {str(e)[:80]} (attempt {attempt}), retrying in {delay} s")
            time.sleep(delay)


def verify(final: Path, info: dict, log) -> None:
    md5, sha = hashlib.md5(), hashlib.sha256()
    with open(final, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 24), b""):
            md5.update(chunk)
            sha.update(chunk)
    ok = (md5.hexdigest() == info["md5"]) if info["md5"] else None
    (final.parent / (final.name + ".sha256")).write_text(f"{sha.hexdigest()}  {final.name}\n", encoding="utf-8")
    verdict = "OK" if ok else ("MISMATCH" if ok is False else "unverified (record has no checksum)")
    log(f"md5 {md5.hexdigest()} vs record {info['md5'] or 'n/a'} -> {verdict}; sha256 {sha.hexdigest()}")
    if ok is False:
        raise SystemExit(2)


def main() -> None:
    ap = argparse.ArgumentParser(description="Resumable segmented download of one Zenodo file.")
    ap.add_argument("record_id")
    ap.add_argument("name", help="file name exactly as listed on the record")
    ap.add_argument("--dest", default=".")
    ap.add_argument("--connections", type=int, default=8)
    ap.add_argument("--segment-mb", type=int, default=64)
    ap.add_argument("--log", default=None, help="progress log file (default <dest>/<name>.fetch.log)")
    a = ap.parse_args()

    info = record_file(a.record_id, a.name)
    dest = Path(a.dest)
    dest.mkdir(parents=True, exist_ok=True)
    final, part, st_path = dest / a.name, dest / (a.name + ".part"), dest / (a.name + ".parts.json")
    log_path = Path(a.log) if a.log else dest / (a.name + ".fetch.log")

    def log(msg: str) -> None:
        line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"
        print(line, flush=True)
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")

    if final.exists() and final.stat().st_size == info["size"]:
        log(f"already complete: {final} ({info['size']} bytes); verifying")
        verify(final, info, log)
        return

    seg = a.segment_mb << 20
    n = (info["size"] + seg - 1) // seg
    if not part.exists() or part.stat().st_size != info["size"]:
        with open(part, "wb") as fh:
            fh.truncate(info["size"])
        if st_path.exists():
            st_path.unlink()
    state = State(st_path, n)
    todo = [i for i in range(n) if i not in state.done]
    done_bytes = sum(min(seg, info["size"] - i * seg) for i in state.done)
    log(f"{a.name}: {info['size'] / 1e9:.2f} GB in {n} segments of {a.segment_mb} MB; {len(state.done)} done, {len(todo)} to go; {a.connections} connections")

    counter = {"b": done_bytes}
    lock = threading.Lock()
    stop = threading.Event()

    def progress(d: int) -> None:
        with lock:
            counter["b"] += d

    t0, b0 = time.time(), done_bytes
    with ThreadPoolExecutor(max_workers=a.connections) as ex:
        futs = [ex.submit(fetch_segment, info["url"], part, i * seg, min(info["size"], (i + 1) * seg) - 1, state, i, progress, stop, log) for i in todo]
        last = time.time()
        try:
            while any(not f.done() for f in futs):
                time.sleep(5)
                if time.time() - last >= 60:
                    last = time.time()
                    b = counter["b"]
                    rate = (b - b0) / max(1e-9, time.time() - t0)
                    eta = (info["size"] - b) / rate / 60 if rate > 0 else float("inf")
                    log(f"progress {b / 1e9:6.2f}/{info['size'] / 1e9:.2f} GB ({100 * b / info['size']:5.1f} %)  {rate / 1e6:.2f} MB/s  ETA {eta:.0f} min  segments {len(state.done)}/{n}")
        except KeyboardInterrupt:
            stop.set()
            log("interrupted; re-run the same command to resume")
            raise SystemExit(130)
    if len(state.done) != n:
        log("not every segment finished; re-run the same command to resume")
        raise SystemExit(1)
    part.replace(final)
    st_path.unlink(missing_ok=True)
    log(f"download complete in {(time.time() - t0) / 60:.1f} min -> {final}")
    verify(final, info, log)


if __name__ == "__main__":
    main()
