#!/usr/bin/env python3
r"""Get the public measurement data in one command: download (or copy), check, extract, convert.

The data lives OUTSIDE the repository, in the data root: the folder named by the environment
variable BMS_SILS_DATA if it is set and not empty, else the folder "data" next to the
repository folder (C:\Work\BMS_SILS\data for a clone in C:\Work\BMS_SILS\bms_sils).
docs/data_manifest.yaml lists every file (name, size, SHA-256); docs/data_sources.md says what
is in it and why.

Usage (from the repository root; running the same command again continues where it stopped):
  py -3.12 tools\get_data.py                    the identification set (same as --set ident)
  py -3.12 tools\get_data.py --set small        only the two small cross-check sets (about 5.5 MB)
  py -3.12 tools\get_data.py --set all          ident + the optional thermal and Mendeley module data
  py -3.12 tools\get_data.py --dry-run          show what would be done and the disk space; change nothing
  py -3.12 tools\get_data.py --only zenodo_4032561 zenodo_17348838
  py -3.12 tools\get_data.py --source E:\BMS_SILS\data      copy from a teammate's data root
  py -3.12 tools\get_data.py --data-root D:\bms_data         use another data root
  more options: --connections N (parallel connections per download, default 4),
                --no-convert (skip the .mpr conversion, e.g. when galvani is not installed)

What it does for every requested folder of the data root:
  1. The files listed in the manifest. A file that is already there is checked (size and
     SHA-256); a file that differs is never overwritten or deleted: it is reported and the
     folder is not extracted or converted until that is solved (its other files are still
     checked). A missing file is copied from --source when that copy has the manifest SHA-256,
     otherwise downloaded: Zenodo files with tools/fetch_data.py (several connections,
     resumable, MD5 checked against Zenodo), the Mendeley archive from the public
     "Download All" zip of Mendeley Data (if that fails, the tool prints what to do by hand).
     A new file gets its final name only after its SHA-256 matched the manifest.
  2. Archives are extracted next to the archive at their in-archive paths: everything of
     "Battery Degradation Data.zip", M50.zip and the Mendeley zip; of the Expt 4 zip only
     Processed Timeseries Data/, Settings/, Summary Data/ and the 9 Set 1 .mpr of cells B, D,
     E, F; of Battery_Digital_Twin.zip only the .csv/.json/.txt members under
     Battery_Digital_Twin/data/laboratory/lg_m50/ (the rule of bms_engine.data.oxford2026_extract).
     Member paths that are absolute, carry a drive letter or contain '..' are refused. Each
     member is written to a temporary file and gets its name only after its CRC-32 matched
     the archive. Members already there with the same size and CRC-32 are skipped; a member
     that is there but differs is left alone and reported.
  3. The 9 Expt 4 .mpr files are converted with tools/convert_mpr.py (needs galvani), which
     skips outputs that are up to date.
  4. A summary per folder, then the manifest check of tools/verify_data.py on those folders
     (SHA-256 values computed earlier in the same run are reused when size and modification
     time are unchanged).
Free disk space is checked before anything is downloaded, copied, extracted or converted.
Windows: paths longer than 259 characters need long paths enabled (the Mendeley archive
needs them); without, that folder stops with advice.
One run at a time per data root: a run holds <data root>\.get_data.lock while it works and a
second run on the same data root stops at once with a message (the lock of a run that was
killed is free again and is simply taken over). Ctrl+C stops within a few seconds: finished
files and the finished pieces of a download are kept, so the same command continues later.
MATLAB (bms_engine.data.data_root), tools/verify_data.py and tools/convert_mpr.py look for the
data in BMS_SILS_DATA or <repo>\..\data: after a run with another --data-root the tool prints
the setx command that makes them use it.

Exit code: 0 only if everything requested is present and verified (a dry run: 0); 1 if
anything is missing or failed, or another run is using the data root; 2 for a wrong command
line or a data root (or --source) that cannot be used; 130 after Ctrl+C.
Standard library + PyYAML; galvani only for the .mpr conversion.
"""
from __future__ import annotations

import argparse
import contextlib
import errno
import hashlib
import http.client
import importlib.util
import json
import os
import re
import shutil
import socket
import ssl
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
import zlib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = Path(__file__).resolve().parent
DEFAULT_MANIFEST = REPO_ROOT / "docs" / "data_manifest.yaml"

CHUNK = 8 << 20
SEGMENT_MB = 64              # the segment size of tools/fetch_data.py, so a download started there resumes here
MAX_PATH_CHARS = 259         # longest Windows path without long-path support (MAX_PATH 260 incl. the final NUL)
SPACE_MARGIN = 100 * 10**6   # disk space kept free beyond the estimate
BIG_FILE = 200 * 10**6       # say "checking ..." before hashing files at least this big
CSV_PER_MPR = 0.6            # derived CSV + JSON bytes per .mpr byte (0.563 for the 9 Expt 4 files)
GALVANI_HINT = "py -3.12 -m pip install --user galvani"
EXTRACT_TMP = ".get_data_extract"        # <folder>/.get_data_extract.<process id>.part while a member is extracted
LOCK_NAME = ".get_data.lock"             # in the data root: only one run at a time works on it
LOCK_OFFSET = 1 << 16                    # the locked byte, beyond the text (so that other runs can read it)
RETRY_DELAY = 5                          # seconds before the 2nd try of a record lookup (10 s before the 3rd, ...)
STOP_GRACE = 2.0                         # seconds Ctrl+C waits for the download threads before the tool leaves at once
INTERRUPTED = ("Interrupted. Run the same command again to continue: finished files and download progress "
               "are kept.")
MENDELEY_ZIP_URL = "https://data.mendeley.com/public-api/zip/{id}/download/{version}"
MENDELEY_PAGE = "https://data.mendeley.com/datasets/{id}/{version}"
ZENODO_API = "https://zenodo.org/api/records/{id}"
LONG_PATH_KEY = r"SYSTEM\CurrentControlSet\Control\FileSystem"

# Folders of the data root, processed small to large so the quick ones are done first.
ORDER = ("zenodo_4032561", "zenodo_17348838", "zenodo_6421061", "mendeley_zh58byr53c",
         "zenodo_7235858", "zenodo_23627601", "zenodo_10637534")
SETS = {
    "small": ("zenodo_4032561", "zenodo_17348838"),
    "ident": ("zenodo_7235858", "zenodo_10637534", "zenodo_23627601", "zenodo_4032561", "zenodo_17348838"),
    "all": ("zenodo_7235858", "zenodo_10637534", "zenodo_23627601", "zenodo_4032561", "zenodo_17348838",
            "zenodo_6421061", "mendeley_zh58byr53c"),
}
COLUMNS = ("present", "downloaded", "copied", "extracted", "converted", "missing", "failed")


class ManifestError(Exception):
    """docs/data_manifest.yaml does not say what this tool needs (a problem for the maintainer)."""


class DownloadError(Exception):
    """A download could not be done (network, record changed)."""


class ManualDownloadNeeded(Exception):
    """The Mendeley archive cannot be downloaded automatically; the reason is the message."""


class UnsafeMember(ValueError):
    """An archive member path that could write outside the target folder."""


class Abandoned(Exception):
    """Raised in a download thread after Ctrl+C: the piece in progress is dropped (downloaded again next time)."""


class LockBusy(Exception):
    """Another run is working on the data root; the message says which one."""


def say(msg: str = "") -> None:
    print(msg, flush=True)


def fmt(word: str, text: str) -> str:
    """One status line: the word in a fixed-width column, then the details."""
    return f"  {word:<10} {text}"


def line(word: str, text: str) -> None:
    say(fmt(word, text))


def leave_now(code: int) -> None:
    """End the process at once (download threads that wait for the network cannot be stopped otherwise)."""
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(Exception):
            stream.flush()
    os._exit(code)


_hard_exit = leave_now                   # tests replace it


def human(n: float) -> str:
    if n >= 1e9:
        return f"{n / 1e9:.2f} GB"
    if n >= 1e6:
        return f"{n / 1e6:.1f} MB"
    if n >= 1e3:
        return f"{n / 1e3:.1f} kB"
    return f"{int(n)} B"


def nbytes(n: int) -> str:
    """Exact byte count, with the rounded size for larger numbers."""
    return f"{n:,} B" + (f" ({human(n)})" if n >= 10**4 else "")


def count(n: int, what: str) -> str:
    return f"{n:,} {what}" + ("" if n == 1 else "s")


def default_data_root() -> Path:
    """BMS_SILS_DATA when set and not empty (as bms_engine.data.data_root), else <repo>/../data."""
    env = os.environ.get("BMS_SILS_DATA", "").strip()
    return Path(env) if env else REPO_ROOT.parent / "data"


# Windows error codes and errno values in plain words (the system's own text may be in another language).
_WINERROR = {2: "it does not exist", 3: "the folder does not exist", 5: "access denied (no permission)",
             15: "the drive was not found", 19: "the disk is write-protected",
             21: "the drive is not ready (is the disk connected?)", 32: "it is in use by another program",
             33: "it is locked by another program", 39: "the disk is full", 53: "the network path was not found",
             67: "the network name was not found", 112: "the disk is full",
             123: "the name contains characters that Windows does not allow",
             183: "a file with this name is in the way", 206: "the file name or path is too long",
             267: "it is not a folder", 1392: "the file or folder is damaged"}
_ERRNO = {errno.ENOENT: "it does not exist", errno.EACCES: "access denied (no permission)",
          errno.ENOSPC: "the disk is full", errno.EROFS: "the disk is read-only",
          errno.ENAMETOOLONG: "the file name or path is too long", errno.EEXIST: "a file with this name is in the way",
          errno.ENOTDIR: "a file is in the way where a folder should be"}


def os_reason(e: OSError) -> str:
    """Why an operation failed, in plain English, with the error code."""
    w = getattr(e, "winerror", None)
    text = _WINERROR.get(w) if w else None
    if text is None and e.errno:
        text = _ERRNO.get(e.errno)
    if text is None:
        text = e.strerror or str(e) or type(e).__name__
    code = f"WinError {w}" if w else (f"errno {e.errno}" if e.errno else type(e).__name__)
    return f"{text} [{code}]"


def describe_oserror(e: OSError) -> str:
    return (f"{e.filename}: " if e.filename else "") + os_reason(e)


def discard(path: Path) -> None:
    """Delete a file if it is there. Never raises: a temporary file that another program (a virus
    scanner) holds for more than a moment stays, and a later run removes it."""
    for k in range(3):
        try:
            path.unlink(missing_ok=True)
            return
        except OSError:
            if k < 2:
                time.sleep(0.1 * (k + 1))


def own_command(args: list[str]) -> str:
    """This tool's command line, started with Python 3.12 (path relative to the current folder when inside it)."""
    script = os.path.abspath(__file__)
    with contextlib.suppress(ValueError):
        rel = os.path.relpath(script)
        if not rel.startswith(".."):
            script = rel
    return subprocess.list2cmdline(["py", "-3.12", script, *args])


def pyyaml_message(error: Exception, args: list[str], version: tuple | None = None,
                   executable: str | None = None) -> str:
    """What to do when PyYAML cannot be imported (most often: the tool was started with another Python)."""
    version = tuple(version or sys.version_info)[:3]
    here = f"Python {'.'.join(str(v) for v in version)} ({executable or sys.executable})"
    if version[:2] != (3, 12):
        return (f"This tool needs PyYAML, which is not installed for the Python that runs it: {here}.\n"
                f"The project uses Python 3.12. Start the tool with it:\n  {own_command(args)}\n"
                "If PyYAML is missing there too, install it once: py -3.12 -m pip install --user pyyaml\n"
                "(If py answers that it cannot find Python 3.12, install Python 3.12 from python.org first.)")
    return (f"This tool needs PyYAML, which is not installed for {here} ({error}).\n"
            "Install it once: py -3.12 -m pip install --user pyyaml")


def galvani_hint() -> str:
    """How to install galvani; on another Python than 3.12 also how to start the tool with 3.12."""
    if sys.version_info[:2] == (3, 12):
        return GALVANI_HINT
    v = sys.version_info
    return (f"{GALVANI_HINT} (note: this tool is running on Python {v.major}.{v.minor}.{v.micro}, {sys.executable}; "
            "the project uses Python 3.12: start the tool with py -3.12 tools\\get_data.py and the same options)")


def setx_command(name: str, value: str) -> str:
    """The command that sets a user environment variable for good (new terminals and programs see it)."""
    if os.name == "nt":
        return f"setx {name} {subprocess.list2cmdline([value])}"
    import shlex
    return f"export {name}={shlex.quote(value)}   (add this line to ~/.profile)"


def same_folder(a: Path, b: Path) -> bool:
    with contextlib.suppress(OSError):
        if a.exists() and b.exists():
            return os.path.samefile(a, b)
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def data_root_note(data_root: Path) -> str | None:
    """None when MATLAB and the tools already look in data_root, else how to make them do so."""
    default = default_data_root()
    if same_folder(data_root, default):
        return None
    if os.environ.get("BMS_SILS_DATA", "").strip():
        now = f"the folder in the environment variable BMS_SILS_DATA, {os.path.abspath(default)}"
    else:
        now = f"{os.path.abspath(default)} (BMS_SILS_DATA is not set)"
    return ("Note: MATLAB (bms_engine.data.data_root), tools/verify_data.py and tools/convert_mpr.py look for the "
            f"data in {now}, not in {data_root}. To make them use this data root, run once:\n"
            f"  {setx_command('BMS_SILS_DATA', str(data_root))}\n"
            "then open a new terminal and restart MATLAB (programs that are already running keep the old value).")


_BAD_PATH_CHARS = '"<>|?*'


def quote_trap(text: str, option: str) -> str:
    """The message for a path that holds a double quote: the PowerShell trailing-backslash trap."""
    head, _, tail = text.partition('"')
    rest = " ".join(tail.split())
    fixed = head.rstrip("\\/ ") or head
    msg = ('it contains a double quote ("), which a Windows path cannot contain. This happens in PowerShell '
           'when a quoted path ends with a backslash, like "D:\\my data\\": the backslash before the closing '
           'quote makes the quote part of the path')
    if rest:
        msg += f", and the rest of the command line ({rest}) became part of the path as well: it was not used"
    if re.fullmatch(r"[A-Za-z]:", fixed):                 # a drive root: no quotes needed, keep the backslash
        return msg + f". Write it without quotes: {option} {fixed}\\"
    return msg + f'. Leave out the last backslash: {option} "{fixed}"'


def path_problem(text: str, option: str) -> str | None:
    """Why a folder path cannot be used on this computer (None when it looks usable). Writes nothing."""
    if not text.strip():
        return "the path is empty"
    if os.name == "nt":
        body = text[4:] if text.startswith(("\\\\?\\", "\\\\.\\")) else text
        if '"' in body:
            return quote_trap(body, option)
        bad = sorted({c for c in body if c in _BAD_PATH_CHARS or ord(c) < 32})
        if bad:
            return f"it contains {' '.join(repr(c) for c in bad)}, which Windows does not allow in a path"
        if ":" in os.path.splitdrive(body)[1]:
            return "it contains ':' after the drive letter, which Windows does not allow in a folder name"
    p = Path(os.path.abspath(text))
    if p.anchor and not Path(p.anchor).exists():
        if re.fullmatch(r"[A-Za-z]:[\\/]?", p.anchor):
            return f"the drive {p.anchor[:2]} was not found. Is the USB disk (or the network drive) connected?"
        return (f"the network folder {p.anchor.rstrip(os.sep)} cannot be reached. Is the network connected, "
                "and is the name right?")
    q = p
    while not q.exists() and q.parent != q:
        q = q.parent
    if q.exists() and not q.is_dir():
        return "it is a file, not a folder" if q == p else f"{q} is a file, so it cannot hold a folder"
    return None


def tool(name: str):
    """tools/<name>.py, loaded once by file path (works without tools/ on sys.path, e.g. python -P)."""
    key = f"_bms_sils_tools_{name}"
    mod = sys.modules.get(key)
    if mod is None:
        spec = importlib.util.spec_from_file_location(key, TOOLS_DIR / f"{name}.py")
        mod = importlib.util.module_from_spec(spec)
        sys.modules[key] = mod               # dataclasses need the module registered while it runs
        try:
            spec.loader.exec_module(mod)
        except BaseException:
            del sys.modules[key]
            raise
    return mod


# ---------------------------------------------------------------- checksums
def file_hashes(path: Path, with_md5: bool = False) -> tuple[str, str | None]:
    sha = hashlib.sha256()
    md5 = hashlib.md5() if with_md5 else None
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(CHUNK), b""):
            sha.update(chunk)
            if md5 is not None:
                md5.update(chunk)
    return sha.hexdigest(), (md5.hexdigest() if md5 is not None else None)


def file_crc32(path: Path) -> int:
    crc = 0
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(CHUNK), b""):
            crc = zlib.crc32(chunk, crc)
    return crc & 0xFFFFFFFF


class HashMemo:
    """SHA-256 of files hashed in this run, keyed by path, size and modification time."""

    def __init__(self) -> None:
        self._d: dict[tuple, str] = {}

    @staticmethod
    def _key(path: Path) -> tuple:
        st = os.stat(path)
        return os.path.normcase(os.path.abspath(path)), st.st_size, st.st_mtime_ns

    def sha256(self, path: Path) -> str:
        key = self._key(path)
        if key not in self._d:
            self._d[key] = file_hashes(path)[0]
        return self._d[key]

    def remember(self, path: Path, sha: str) -> None:
        self._d[self._key(path)] = sha


def move_into_place(src: Path, dst: Path, tries: int = 10) -> None:
    """Give a finished temporary file its final name. Never replaces an existing file (FileExistsError);
    retried briefly because a virus scanner may still hold a file that was just written."""
    for k in range(tries):
        if dst.exists() or dst.is_symlink():
            raise FileExistsError(f"{dst} appeared while this tool was writing it; it was left untouched")
        try:
            if os.name == "nt":
                os.rename(src, dst)          # fails if dst exists
            else:
                os.replace(src, dst)
            return
        except PermissionError:
            if k == tries - 1:
                raise
            time.sleep(0.2 * (k + 1))


def tmp_name(folder_dir: Path, prefix: str) -> Path:
    """<prefix>.<process id>.part: a temporary file of this run (no other run can use the same name)."""
    return folder_dir / f"{prefix}.{os.getpid()}.part"


def remove_leftovers(folder_dir: Path, prefix: str) -> None:
    """Delete <prefix>.part and <prefix>.<process id>.part left by runs that were stopped. Safe: this
    run holds the data-root lock, so no other run is writing them."""
    try:
        names = os.listdir(folder_dir)
    except OSError:
        return
    for n in names:
        if n == prefix + ".part" or (n.startswith(prefix + ".") and n.endswith(".part")
                                     and n[len(prefix) + 1:-len(".part")].isdigit()):
            discard(folder_dir / n)


# ---------------------------------------------------------------- one run at a time per data root
def _lock_fd(fd: int) -> None:
    if os.name == "nt":
        import msvcrt
        os.lseek(fd, LOCK_OFFSET, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


def _unlock_fd(fd: int) -> None:
    if os.name == "nt":
        import msvcrt
        os.lseek(fd, LOCK_OFFSET, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    else:
        import fcntl
        fcntl.flock(fd, fcntl.LOCK_UN)


_LOCKED = {errno.EACCES, errno.EAGAIN, errno.EDEADLK, getattr(errno, "EWOULDBLOCK", errno.EAGAIN)}


class DataRootLock:
    """An exclusive lock on <data root>/.get_data.lock for the time of a run.

    The operating system holds the lock (a byte-range lock on Windows, flock elsewhere) and frees
    it when the run ends in any way, also when the process is killed: a lock file left behind is
    not a lock, the next run simply takes it over. The file holds the process id, computer, start
    time and command of the run that holds it, for the message another run prints."""

    def __init__(self, data_root: Path, command: str = ""):
        self.path = data_root / LOCK_NAME
        self.command = command
        self.fd: int | None = None
        self.warning = ""                    # set when the disk does not support locks (the run goes on)

    def acquire(self) -> "DataRootLock":
        for attempt in range(10):
            try:
                fd = os.open(self.path, os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0), 0o644)
            except PermissionError:
                if attempt == 9:
                    raise
                time.sleep(0.2)                  # the lock file of a run that just ended is being deleted
                continue
            try:
                _lock_fd(fd)
            except OSError as e:
                if e.errno in _LOCKED or isinstance(e, BlockingIOError):
                    who = self._holder(fd)
                    os.close(fd)
                    raise LockBusy(
                        f"another get_data.py run is already working on this data root{who}. Two runs at once "
                        "would get in each other's way: wait until that run has finished (or stop it with "
                        "Ctrl+C in its window), then run this command again.") from None
                self.warning = (f"this disk does not support file locks ({os_reason(e)}), so the tool cannot "
                                "keep a second run away: start only one run at a time on this data root")
            if os.name != "nt":                  # a run that just ended removed the file: lock the new one
                try:
                    same = os.path.samestat(os.fstat(fd), os.stat(self.path))
                except OSError:
                    same = False
                if not same:
                    os.close(fd)
                    continue
            self.fd = fd
            info = {"pid": os.getpid(), "computer": socket.gethostname(),
                    "started": time.strftime("%Y-%m-%d %H:%M:%S"), "command": self.command}
            with contextlib.suppress(OSError):
                os.lseek(fd, 0, os.SEEK_SET)
                os.ftruncate(fd, 0)
                os.write(fd, json.dumps(info).encode("utf-8"))
            return self
        raise LockBusy("another get_data.py run keeps replacing the lock file of this data root; try again "
                       "in a moment")

    @staticmethod
    def _holder(fd: int) -> str:
        try:
            os.lseek(fd, 0, os.SEEK_SET)
            info = json.loads(os.read(fd, 4096).decode("utf-8"))
            text = f" (process {int(info['pid'])} on {info.get('computer') or 'this computer'}"
            if info.get("started"):
                text += f", started {info['started']}"
            if info.get("command"):
                text += f": {info['command']}"
            return text + ")"
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return ""

    def release(self) -> None:
        fd, self.fd = self.fd, None
        if fd is None:
            return
        if os.name != "nt":                      # delete while still locked (see the check in acquire)
            with contextlib.suppress(OSError):
                self.path.unlink()
        with contextlib.suppress(OSError):
            _unlock_fd(fd)
        with contextlib.suppress(OSError):
            os.close(fd)
        if os.name == "nt":                      # fails harmlessly if the next run has opened it already
            discard(self.path)

    def __enter__(self) -> "DataRootLock":
        return self

    def __exit__(self, *exc) -> None:
        self.release()


# ---------------------------------------------------------------- what is extracted
def member_name(info: zipfile.ZipInfo) -> str:
    return info.filename.replace("\\", "/")


def select_all(info: zipfile.ZipInfo) -> bool:
    return True


EXPT4_ROOT = "Expt 4 - Drive Cycle Aging (Control)/"
EXPT4_FOLDERS = tuple(EXPT4_ROOT + f for f in ("Processed Timeseries Data/", "Settings/", "Summary Data/"))
EXPT4_SET1 = EXPT4_ROOT + "Raw Data/Degradation Cycling/Set 1/"
EXPT4_CELLS = frozenset("BDEF")
_EXPT4_CELL = re.compile(r" - cell ([A-Z])(?=[ _(])")


def select_expt4(info: zipfile.ZipInfo) -> bool:
    """Processed Timeseries Data/, Settings/, Summary Data/ and the Set 1 .mpr of cells B, D, E, F."""
    name = member_name(info)
    if name.startswith(EXPT4_FOLDERS):
        return True
    if not name.startswith(EXPT4_SET1):
        return False
    rest = name[len(EXPT4_SET1):]
    if not rest or "/" in rest or not rest.lower().endswith(".mpr"):
        return False
    m = _EXPT4_CELL.search(rest)
    return m is not None and m.group(1) in EXPT4_CELLS


OXFORD_PREFIX = "Battery_Digital_Twin/data/laboratory/lg_m50/"
OXFORD_EXTENSIONS = (".csv", ".json", ".txt")


def matlab_ext(name: str) -> str:
    """The extension as MATLAB fileparts returns it: from the last '.' of the last path component."""
    last = name.rsplit("/", 1)[-1]
    k = last.rfind(".")
    return last[k:] if k >= 0 else ""


def select_oxford(info: zipfile.ZipInfo) -> bool:
    """The rule of engine/+bms_engine/+data/oxford2026_extract.m: members under the lg_m50
    prefix that are not folders and whose extension (lower case) is .csv, .json or .txt."""
    name = member_name(info)
    if not name.startswith(OXFORD_PREFIX) or name.endswith("/") or info.is_dir():
        return False
    return matlab_ext(name).lower() in OXFORD_EXTENSIONS


@dataclass(frozen=True)
class ArchivePlan:
    archive: str                                   # manifest name of the zip
    select: Callable[[zipfile.ZipInfo], bool]      # which members to extract
    what: str                                      # the selection in plain words
    n_files: int                                   # figures of the published archive, used before it is downloaded
    n_bytes: int
    longest: int                                   # longest selected in-archive path (characters)
    mpr: int = 0                                   # selected .mpr files to convert
    derived_bytes: int = 0                         # what the conversion writes (CSV + JSON)
    longest_derived: int = 0                       # longest "derived/<path>.json.tmp" (characters)


ARCHIVES = {
    "zenodo_7235858": ArchivePlan(
        "Battery Degradation Data.zip", select_all, "all members",
        952, 3_768_829_602, 165),
    "zenodo_10637534": ArchivePlan(
        "Expt 4 - Drive Cycle Aging (Control).zip", select_expt4,
        "Processed Timeseries Data/, Settings/, Summary Data/ and the 9 Set 1 .mpr of cells B, D, E, F",
        316, 1_966_712_771, 165, mpr=9, derived_bytes=478_249_373, longest_derived=153),
    "zenodo_23627601": ArchivePlan(
        "Battery_Digital_Twin.zip", select_oxford,
        "the .csv/.json/.txt members under Battery_Digital_Twin/data/laboratory/lg_m50/",
        83, 60_899_218, 124),
    "zenodo_6421061": ArchivePlan(
        "M50.zip", select_all, "all members",
        34, 745_235_427, 52),
    "mendeley_zh58byr53c": ArchivePlan(
        "Full factorial design of experiments dataset for parallel-connected lithium-ion cells imbalanced "
        "performance investigation.zip", select_all, "all members",
        194, 762_469_662, 267),
}

_DRIVE = re.compile(r"^[A-Za-z]:")


def member_parts(name: str) -> tuple[str, ...]:
    """Path components of an archive member, or UnsafeMember for absolute paths, drive letters,
    '..' (and components Windows would turn into '..' or '.') and ':' (NTFS streams)."""
    n = name.replace("\\", "/")
    if n.startswith("/"):
        raise UnsafeMember("absolute path")
    if _DRIVE.match(n):
        raise UnsafeMember("drive letter")
    parts = tuple(p for p in n.split("/") if p not in ("", "."))
    if any(p == ".." for p in parts):
        raise UnsafeMember("'..' in the path")
    if any(p.rstrip(". ") == "" for p in parts):
        raise UnsafeMember("a path component made of dots or spaces only")
    if any(":" in p for p in parts):
        raise UnsafeMember("':' in the path")
    if not parts:
        raise UnsafeMember("empty path")
    return parts


def select_members(zf: zipfile.ZipFile, arch: ArchivePlan) -> list[tuple[zipfile.ZipInfo, tuple[str, ...]]]:
    out, bad = [], []
    for info in zf.infolist():
        if not arch.select(info):
            continue
        try:
            out.append((info, member_parts(info.filename)))
        except UnsafeMember as e:
            bad.append(f"{info.filename!r} ({e})")
    if bad:
        raise UnsafeMember(f"{len(bad)} member path(s) refused as unsafe: " + "; ".join(bad[:5])
                           + (" ..." if len(bad) > 5 else ""))
    return out


def derived_json(folder_dir: Path, parts: tuple[str, ...]) -> Path:
    """The sidecar path tools/convert_mpr.py derives for <folder>/<parts>.mpr."""
    return folder_dir / "derived" / Path(*parts).with_suffix(".json")


# ---------------------------------------------------------------- environment checks
def long_paths_enabled() -> bool:
    """True when Windows accepts paths longer than 259 characters (always True elsewhere)."""
    if os.name != "nt":
        return True
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, LONG_PATH_KEY) as key:
            value, _ = winreg.QueryValueEx(key, "LongPathsEnabled")
        return int(value) == 1
    except (OSError, ValueError, TypeError):
        return False


@dataclass(frozen=True)
class LongPathIssue:
    n_over: int          # paths longer than MAX_PATH_CHARS
    length: int          # characters of the longest one
    longest: str
    room: int            # the longest data root with which every path fits (below 3: no data root does)


def long_path_issue(items: list[tuple[int, str]], data_root: Path, enabled: bool) -> LongPathIssue | None:
    """items: (length, path text) of every path a run may create. None when all fit."""
    if enabled:
        return None
    over = [it for it in items if it[0] > MAX_PATH_CHARS]
    if not over:
        return None
    n_max, longest = max(over)
    return LongPathIssue(len(over), n_max, longest, len(str(data_root)) - (n_max - MAX_PATH_CHARS))


def shorter_root_advice(room: int, data_root: Path) -> str:
    """'use a data root of at most N characters ...', or '' when no data root is short enough."""
    if room < 3:
        return ""
    example = (Path(os.path.abspath(data_root)).anchor or "C:\\") + "bms"
    return (f"use a data root of at most {room} characters (now {len(str(data_root))}: {data_root})"
            + (f", e.g. --data-root {example}" if len(example) <= room else ""))


def long_path_text(issue: LongPathIssue, data_root: Path) -> str:
    advice = shorter_root_advice(issue.room, data_root)
    shorter = (f"or {advice}" if advice else
               "a shorter data root cannot help here: the paths inside the archive alone are too long")
    return (f"{issue.n_over} path(s) would be longer than {MAX_PATH_CHARS} characters (the longest has "
            f"{issue.length}: {issue.longest}) and Windows long paths are not enabled. Enable them once in an "
            "administrator PowerShell:\n      New-ItemProperty -Path HKLM:\\" + LONG_PATH_KEY + " -Name "
            "LongPathsEnabled -Value 1 -PropertyType DWORD -Force\n    then open a new terminal (restart Windows if "
            f"it still fails) and run this command again; {shorter}.")


def long_path_problem(items: list[tuple[int, str]], data_root: Path, enabled: bool) -> str | None:
    issue = long_path_issue(items, data_root, enabled)
    return None if issue is None else long_path_text(issue, data_root)


def long_path_summary(issues: list[tuple[str, LongPathIssue]], data_root: Path) -> str:
    """One line for all folders: which need long paths and the one data-root length that would do for all."""
    if not issues:
        return "not enabled (the requested folders do not need them)"
    names = [f for f, _ in issues]
    text = (f"not enabled, and {count(len(issues), 'folder')} {'needs' if len(issues) == 1 else 'need'} them "
            f"({', '.join(names)}): enable long paths (the command is shown with each folder)")
    helped = [(f, i) for f, i in issues if i.room >= 3]
    if len(helped) == len(issues):
        return text + ", or " + shorter_root_advice(min(i.room for _, i in issues), data_root)
    if helped:
        return (text + f"; a data root of at most {min(i.room for _, i in helped)} characters would do for "
                f"{', '.join(f for f, _ in helped)}, but no data root is short enough for "
                f"{', '.join(f for f, i in issues if i.room < 3)}")
    return text + " (a shorter data root cannot help)"


def free_bytes(path: Path) -> int | None:
    """Free space on the disk of path (or of its nearest existing folder); None if it cannot be read."""
    p = Path(os.path.abspath(path))
    try:
        while not p.is_dir() and p.parent != p:
            p = p.parent
        return shutil.disk_usage(p).free
    except OSError:
        return None


def space_problem(data_root: Path, need: int, what: str) -> str | None:
    if need <= 0:
        return None
    free = free_bytes(data_root)
    if free is None or need + SPACE_MARGIN <= free:        # unknown: a full disk is reported when it happens
        return None
    return (f"not enough free disk space to {what}: {human(need)} needed (plus {human(SPACE_MARGIN)} to spare), "
            f"{human(free)} free on {Path(os.path.abspath(data_root)).anchor or data_root}. Free up space, or "
            "choose a data root on a bigger disk (--data-root or the BMS_SILS_DATA environment variable).")


def is_disk_full(e: OSError) -> bool:
    return e.errno == errno.ENOSPC or getattr(e, "winerror", None) in (39, 112)


# ---------------------------------------------------------------- manifest
@dataclass(frozen=True)
class Dataset:
    folder: str
    host: str                  # "zenodo" or "mendeley"
    record: str                # Zenodo record id, or Mendeley dataset id
    version: str               # Mendeley dataset version ("" for Zenodo)
    page: str                  # landing page
    role: str
    files: tuple               # ((name, size, sha256), ...)

    def where(self) -> str:
        if self.host == "zenodo":
            return f"Zenodo record {self.record}"
        return f"Mendeley Data {self.record} version {self.version}"


def parse_dataset(entry: dict) -> Dataset:
    folder = str(entry.get("folder", ""))
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", folder):
        raise ManifestError(f"{folder!r} is not a usable folder name")
    doi = str(entry.get("doi") or "").strip()
    m_doi = re.fullmatch(r"10\.5281/zenodo\.(\d+)", doi)
    m_dir = re.fullmatch(r"zenodo_(\d+)", folder)
    if m_doi or m_dir:
        if m_doi and m_dir and m_doi.group(1) != m_dir.group(1):
            raise ManifestError(f"{folder}: the folder name and the DOI {doi} name different Zenodo records")
        host, record, version = "zenodo", (m_doi or m_dir).group(1), ""
        page = f"https://zenodo.org/records/{record}"
    else:
        m = re.fullmatch(r"10\.17632/([a-z0-9]+)\.(\d+)", doi)
        if not m:
            raise ManifestError(f"{folder}: cannot tell where to download it from (doi {doi!r})")
        host, record, version = "mendeley", m.group(1), m.group(2)
        page = MENDELEY_PAGE.format(id=record, version=version)
    files = []
    for f in entry.get("files") or []:
        name = str(f.get("name", ""))
        size, sha = f.get("size_bytes"), str(f.get("sha256") or "").strip().lower()
        if (not name or name.startswith("(") or "/" in name or "\\" in name or name in (".", "..")
                or not isinstance(size, int) or isinstance(size, bool) or size < 0
                or not re.fullmatch(r"[0-9a-f]{64}", sha)):
            raise ManifestError(f"{folder}: the manifest entry {name!r} needs an exact file name, size_bytes "
                                "and sha256 before this tool can get it")
        files.append((name, size, sha))
    if not files:
        raise ManifestError(f"{folder}: the manifest lists no files")
    arch = ARCHIVES.get(folder)
    if arch is not None and arch.archive not in [n for n, _, _ in files]:
        raise ManifestError(f"{folder}: this tool expects the archive {arch.archive!r}, which the manifest does not list")
    return Dataset(folder, host, record, version, page, str(entry.get("role", "")), tuple(files))


def choose_folders(ap: argparse.ArgumentParser, entries: dict, set_name: str | None,
                   only: list[str] | None) -> tuple[list[str], str]:
    """The folders to process (in ORDER) and a label for the header."""
    if only:
        scope = list(SETS[set_name]) if set_name else list(entries)
        chosen: list[str] = []
        for token in only:
            t = token.strip().rstrip("/\\").lower()
            hits = [f for f in entries if f.lower() == t or f.lower().split("_", 1)[-1] == t]
            if not hits:
                ap.error(f"--only {token}: no such folder in docs/data_manifest.yaml (folders: {', '.join(entries)})")
            if hits[0] not in scope:
                ap.error(f"--only {token}: {hits[0]} is not part of --set {set_name} ({', '.join(SETS[set_name])}); "
                         "leave out --set to choose from all folders")
            if hits[0] not in chosen:
                chosen.append(hits[0])
        label = "--only " + " ".join(chosen) + (f" (within --set {set_name})" if set_name else "")
    else:
        name = set_name or "ident"
        lost = [f for f in SETS[name] if f not in entries]
        if lost:
            raise ManifestError(f"--set {name} needs {', '.join(lost)}, which docs/data_manifest.yaml does not list")
        chosen = list(SETS[name])
        label = f"--set {name}"
    rank = {f: k for k, f in enumerate(ORDER)}
    chosen.sort(key=lambda f: (rank.get(f, len(rank)), f))
    return chosen, label


# ---------------------------------------------------------------- downloads
# What this run learnt about the network (cleared at the start of every run): a record or a host that
# failed is not tried again for every file, so that a run without internet ends in seconds.
_RECORDS: dict[str, dict] = {}            # Zenodo record id -> the record
_RECORD_ERRORS: dict[str, str] = {}       # Zenodo record id -> why it could not be read
_HOST_DOWN: dict[str, str] = {}           # host name -> why it could not be reached


def reset_network_memory() -> None:
    _RECORDS.clear()
    _RECORD_ERRORS.clear()
    _HOST_DOWN.clear()


_NET_REASONS = ((socket.gaierror, "the server name could not be looked up (no internet connection?)"),
                (ConnectionRefusedError, "the connection was refused (a proxy or a firewall in the way?)"),
                (TimeoutError, "no answer in time"),
                (ssl.SSLError, "the secure (HTTPS) connection failed"),
                (ConnectionError, "the connection was broken off"))


def net_reason(e: BaseException | None) -> str:
    """Why a request failed, in plain English (the text of Windows itself may be in another language)."""
    if e is None:
        return "no reason given"
    if isinstance(e, urllib.error.HTTPError):
        return f"the server answered HTTP {e.code} {e.reason}"
    r = e.reason if isinstance(e, urllib.error.URLError) else e
    if not isinstance(r, BaseException):
        return str(r)
    for cls, text in _NET_REASONS:
        if isinstance(r, cls):
            if isinstance(r, ssl.SSLError):
                return f"{text} [{getattr(r, 'reason', None) or r}]"
            w, n = getattr(r, "winerror", None), getattr(r, "errno", None)
            return f"{text} [{f'WinError {w}' if w else (f'errno {n}' if n else type(r).__name__)}]"
    return os_reason(r) if isinstance(r, OSError) else f"{type(r).__name__}: {r}"


def http_json(url: str, tries: int = 4) -> dict:
    """GET a JSON document; tried 4 times over about 30 s. A host that could not be reached at all is
    remembered for the rest of the run: later requests to it fail at once."""
    fd = tool("fetch_data")
    host = urllib.parse.urlsplit(url).hostname or url
    if host in _HOST_DOWN:
        raise DownloadError(f"{host} could not be reached a moment ago ({_HOST_DOWN[host]}), so it is not tried "
                            "again in this run. Check the internet connection, then run the same command again")
    last: BaseException | None = None
    t0 = time.monotonic()
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=fd.UA), timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code in (404, 410):
                raise DownloadError(f"{url} answered HTTP {e.code} (not found)") from e
            last = e
        except (urllib.error.URLError, OSError, ValueError, http.client.HTTPException) as e:
            last = e
        if attempt < tries - 1:
            time.sleep(RETRY_DELAY * (attempt + 1))
    why = net_reason(last)
    if not isinstance(last, (urllib.error.HTTPError, ValueError, http.client.HTTPException)):
        _HOST_DOWN[host] = why                    # no connection at all, not a server answer
    raise DownloadError(f"could not read {url}: {why} (tried {tries} times in {time.monotonic() - t0:.0f} s). "
                        "Check the internet connection, then run the same command again")


def zenodo_file_info(record: str, name: str) -> dict:
    """{'size', 'md5', 'url'} of a file on a Zenodo record (the shape of fetch_data.record_file;
    the record is read once per run, and a record that could not be read is not tried again)."""
    if record in _RECORD_ERRORS:
        raise DownloadError(f"Zenodo record {record} could not be read a moment ago (see the first file of this "
                            "record above), so it is not tried again in this run")
    if record not in _RECORDS:
        try:
            _RECORDS[record] = http_json(ZENODO_API.format(id=record))
        except DownloadError as e:
            _RECORD_ERRORS[record] = str(e)
            raise
    for f in _RECORDS[record].get("files", []):
        if f.get("key") == name:
            return {"size": int(f["size"]), "md5": (f.get("checksum") or "").replace("md5:", ""),
                    "url": f["links"]["self"]}
    raise DownloadError(f"{name!r} is not on Zenodo record {record} (the record lists "
                        f"{[f.get('key') for f in _RECORDS[record].get('files', [])]})")


def part_paths(folder_dir: Path, name: str) -> tuple[Path, Path]:
    """The partial download and its segment state (the names tools/fetch_data.py uses)."""
    return folder_dir / (name + ".part"), folder_dir / (name + ".parts.json")


def downloaded_bytes(folder_dir: Path, name: str, size: int) -> int:
    """Bytes of an interrupted download that are already done (0 if none)."""
    part, state = part_paths(folder_dir, name)
    if not (part.is_file() and part.stat().st_size == size and state.is_file()):
        return 0
    seg = SEGMENT_MB << 20
    n = max(1, -(-size // seg))
    try:
        saved = json.loads(state.read_text(encoding="utf-8"))
        if saved.get("n") != n:
            return 0
        return sum(min(seg, size - i * seg) for i in set(saved["done"]) if 0 <= i < n)
    except (OSError, ValueError, KeyError, TypeError):
        return 0


def fetch_to_part(url: str, size: int, part: Path, state_path: Path, connections: int, label: str) -> None:
    """Download url into part with the segments, state file and retries of tools/fetch_data.py."""
    fd = tool("fetch_data")
    seg = SEGMENT_MB << 20
    n = max(1, -(-size // seg))
    if not part.is_file() or part.stat().st_size != size:
        with open(part, "wb") as fh:
            fh.truncate(size)
        state_path.unlink(missing_ok=True)
    if size == 0:
        return
    state = fd.State(state_path, n)
    todo = [i for i in range(n) if i not in state.done]
    if not todo:
        return
    done = sum(min(seg, size - i * seg) for i in state.done)
    if done:
        say(f"    resuming: {human(done)} of {human(size)} already downloaded")
    counter = {"b": done}
    lock = threading.Lock()
    stop = threading.Event()

    def progress(d: int) -> None:
        if stop.is_set():
            raise Abandoned()           # Ctrl+C: the thread drops its piece at the next block of data
        with lock:
            counter["b"] += d

    def log(msg: str) -> None:
        say(f"    {label}: {msg}")

    t0, b0, last = time.time(), done, time.time()
    ex = ThreadPoolExecutor(max_workers=max(1, min(connections, len(todo))))
    futs: list = []
    try:
        for i in todo:
            futs.append(ex.submit(fd.fetch_segment, url, part, i * seg, min(size, (i + 1) * seg) - 1, state, i,
                                  progress, stop, log))
        while not all(f.done() for f in futs):
            time.sleep(0.25)
            if size >= 50 * 10**6 and time.time() - last >= 30:
                last = time.time()
                b = counter["b"]
                rate = (b - b0) / max(1e-9, last - t0)
                eta = f", about {(size - b) / rate / 60:.0f} min to go" if rate > 0 else ""
                say(f"    {100 * b / size:5.1f} % of {human(size)}, {rate / 1e6:.2f} MB/s{eta}")
    except KeyboardInterrupt:
        stop.set()
        for f in futs:
            f.cancel()
        say("\nStopping: the pieces of the download that are in progress are dropped (they are downloaded again "
            "next time); the finished pieces are kept.")
        deadline = time.monotonic() + STOP_GRACE
        with contextlib.suppress(KeyboardInterrupt):          # a second Ctrl+C: leave at once (below)
            while not all(f.done() for f in futs) and time.monotonic() < deadline:
                time.sleep(0.05)
        if not all(f.done() for f in futs):
            # A thread still waits for the network (a slow or stalled connection) and cannot be stopped
            # from here: leave at once. Holding the state lock makes sure that the list of finished
            # pieces is not being written at this moment. The data-root lock ends with the process.
            with state.lock:
                say(INTERRUPTED)
                _hard_exit(130)
        raise
    finally:
        ex.shutdown(wait=False)
    for f in futs:
        f.result()                                  # an unexpected error inside a segment worker
    if len(state.done) != n:
        raise DownloadError("not every piece of the download finished; run the same command again to resume")


def download_zenodo(record: str, name: str, size: int, folder_dir: Path, connections: int) -> tuple[Path, str]:
    """Download a Zenodo file into <name>.part. Returns (part path, MD5 published by Zenodo)."""
    info = zenodo_file_info(record, name)
    if info["size"] != size:
        raise DownloadError(f"Zenodo record {record} lists {name} with {info['size']:,} bytes, the manifest with "
                            f"{size:,}: the record or the manifest has changed; tell the maintainer")
    part, state = part_paths(folder_dir, name)
    fetch_to_part(info["url"], size, part, state, connections, name)
    return part, info["md5"]


def remote_size(url: str) -> int:
    """Total size of the file behind url, from a one-byte range request; ManualDownloadNeeded if unusable."""
    fd = tool("fetch_data")
    req = urllib.request.Request(url, headers={**fd.UA, "Range": "bytes=0-0"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            status, content_range = r.status, r.headers.get("Content-Range", "")
    except urllib.error.HTTPError as e:
        raise ManualDownloadNeeded(f"Mendeley Data answered HTTP {e.code}") from e
    except (urllib.error.URLError, OSError) as e:
        raise ManualDownloadNeeded(f"Mendeley Data could not be reached: {e}") from e
    m = re.fullmatch(r"bytes 0-0/(\d+)", content_range.strip())
    if status != 206 or not m:
        raise ManualDownloadNeeded(f"the download link does not support resuming (HTTP {status}, "
                                   f"Content-Range {content_range!r})")
    return int(m.group(1))


def download_mendeley(dataset_id: str, version: str, name: str, size: int, folder_dir: Path,
                      connections: int) -> Path:
    """Download the "Download All" zip of a Mendeley Data dataset into <name>.part.
    The public link redirects to a fresh short-lived storage link on every request, so every
    segment request of tools/fetch_data.py goes through it."""
    url = MENDELEY_ZIP_URL.format(id=dataset_id, version=version)
    total = remote_size(url)
    if total != size:
        raise ManualDownloadNeeded(f"the zip offered by Mendeley Data has {total:,} bytes, the manifest expects "
                                   f"{size:,}")
    part, state = part_paths(folder_dir, name)
    fetch_to_part(url, size, part, state, connections, name)
    return part


def mendeley_instructions(ds: Dataset, name: str, size: int, folder_dir: Path) -> str:
    return (f"Download it by hand (no login needed):\n"
            f"      1. Open {ds.page} in a web browser.\n"
            f"      2. Click \"Download All\". The file is \"{name}\" ({size:,} bytes, {human(size)}).\n"
            f"      3. Put that zip, keeping exactly this name, into the folder {folder_dir}{os.sep}\n"
            f"      4. Run the same command again: it checks the size, the SHA-256 and the zip CRC, then extracts it.")


def copy_with_sha256(src: Path, dst: Path) -> str:
    sha = hashlib.sha256()
    with open(src, "rb") as fi, open(dst, "wb") as fo:
        for chunk in iter(lambda: fi.read(CHUNK), b""):
            sha.update(chunk)
            fo.write(chunk)
    return sha.hexdigest()


# ---------------------------------------------------------------- plan (cheap checks only)
@dataclass
class Ctx:
    data_root: Path
    source: Path | None = None
    connections: int = 4
    convert: bool = True
    dry_run: bool = False
    long_paths: bool = True
    memo: HashMemo = field(default_factory=HashMemo)
    command: str = ""                                    # the command line, written into the lock file
    created_root: bool = False                           # the data root was created by this run


@dataclass
class Plan:
    ds: Dataset
    arch: ArchivePlan | None
    lines: list[str] = field(default_factory=list)
    stops: list[str] = field(default_factory=list)      # what makes a real run stop this folder
    long_path: str | None = None
    lp_issue: LongPathIssue | None = None
    n_download: int = 0
    download_bytes: int = 0                              # still to transfer
    n_copy: int = 0
    copy_bytes: int = 0
    n_extract: int = 0
    extract_bytes: int = 0
    n_convert: int = 0
    convert_bytes: int = 0
    disk_bytes: int = 0                                  # new disk space this folder needs
    estimated: bool = False                              # extraction figures of the published archive


def path_item(p: Path, extra: int = 0) -> tuple[int, str]:
    s = str(p)
    return len(s) + extra, s


def derived_up_to_date_by_size(folder_dir: Path, parts: tuple[str, ...], mpr_size: int) -> bool:
    """Dry-run check of a conversion: both outputs there and the sidecar names a source of this size
    (and the current converter version when tools/convert_mpr.py can be loaded)."""
    js = derived_json(folder_dir, parts)
    if not (js.is_file() and js.with_suffix(".csv").is_file()):
        return False
    try:
        side = json.loads(js.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    try:
        version_ok = side.get("converter_version") == tool("convert_mpr").CONVERTER_VERSION
    except ImportError:
        version_ok = True
    return version_ok and side.get("source_size_bytes") == mpr_size


def make_plan(ctx: Ctx, ds: Dataset) -> Plan:
    """What a run would do for one folder, from sizes and names only (no hashing, no writing)."""
    arch = ARCHIVES.get(ds.folder)
    p = Plan(ds, arch)
    fdir = ctx.data_root / ds.folder
    items: list[tuple[int, str]] = []
    sizes = {n: s for n, s, _ in ds.files}
    for name, size, _sha in ds.files:
        target = fdir / name
        items.append(path_item(part_paths(fdir, name)[1]))
        if target.is_file():
            actual = target.stat().st_size
            if actual == size:
                p.lines.append(fmt("present", f"{name} ({size:,} B; its SHA-256 is checked in a real run)"))
            else:
                p.stops.append(f"{target} exists with {actual:,} bytes instead of {size:,}: a real run leaves it "
                               "alone and stops this folder")
            continue
        if target.exists():
            p.stops.append(f"{target} exists but is not a file")
            continue
        src = ctx.source / ds.folder / name if ctx.source is not None else None
        if src is not None and src.is_file() and src.stat().st_size == size:
            p.n_copy += 1
            p.copy_bytes += size
            p.disk_bytes += size
            p.lines.append(fmt("copy", f"{name} ({size:,} B) from {src} (if its SHA-256 matches; else download)"))
            continue
        have = downloaded_bytes(fdir, name, size)
        part = part_paths(fdir, name)[0]
        p.n_download += 1
        p.download_bytes += size - have
        if not (part.is_file() and part.stat().st_size == size):
            p.disk_bytes += size
        how = ds.where() + (' ("Download All" zip; if that fails, the tool explains the manual download)'
                            if ds.host == "mendeley" else "")
        resume = f"; resumes, {have:,} B already downloaded" if have else ""
        p.lines.append(fmt("download", f"{name} ({size:,} B) from {how}{resume}"))
    if arch is not None:
        plan_archive(ctx, p, fdir, sizes[arch.archive], items)
    p.lp_issue = long_path_issue(items, ctx.data_root, ctx.long_paths)
    if p.lp_issue is not None:
        p.long_path = long_path_text(p.lp_issue, ctx.data_root)
        p.stops.append(p.long_path)
    return p


def archive_path_items(fdir: Path, arch: ArchivePlan, files: list[tuple[zipfile.ZipInfo, tuple[str, ...]]]) -> list:
    """(length, text) of the files and folders an extraction (and conversion) creates. A folder counts
    12 characters more: without long paths Windows needs room for an 8.3 name in a new folder."""
    items = [path_item(fdir.joinpath(*parts)) for _, parts in files]
    folders = {str(fdir.joinpath(*parts).parent) for _, parts in files}
    if arch.mpr:
        for _, parts in files:
            if parts[-1].lower().endswith(".mpr"):
                js = derived_json(fdir, parts)
                items.append(path_item(js, 4))              # tools/convert_mpr.py writes <name>.json.tmp first
                folders.add(str(js.parent))
    items += [(len(f) + 12, f"{f} (a new folder needs 12 characters to spare)") for f in folders]
    return items


def plan_archive(ctx: Ctx, p: Plan, fdir: Path, zip_size: int, items: list) -> None:
    arch = p.arch
    zpath = fdir / arch.archive
    if not (zpath.is_file() and zpath.stat().st_size == zip_size):
        p.estimated = True
        p.n_extract += arch.n_files
        p.extract_bytes += arch.n_bytes
        p.disk_bytes += arch.n_bytes
        items.append((len(str(fdir)) + 1 + arch.longest, f"{fdir}{os.sep}<longest member of {arch.archive}>"))
        p.lines.append(fmt("extract", f"{arch.archive}: {arch.what}, {count(arch.n_files, 'file')}, "
                                      f"{arch.n_bytes:,} B (figures of the published archive)"))
        if arch.mpr:
            items.append((len(str(fdir)) + 1 + arch.longest_derived, f"{fdir}{os.sep}<longest derived file>"))
            if ctx.convert:
                p.n_convert += arch.mpr
                p.convert_bytes += arch.derived_bytes
                p.disk_bytes += arch.derived_bytes
            p.lines.append(fmt("convert", f"{arch.mpr} .mpr -> derived/ CSV + JSON with tools/convert_mpr.py (about "
                                          f"{human(arch.derived_bytes)})" + ("" if ctx.convert else ": skipped (--no-convert)")))
        return
    try:
        with zipfile.ZipFile(zpath) as zf:
            members = select_members(zf, arch)
    except UnsafeMember as e:
        p.stops.append(f"{arch.archive}: {e}")
        return
    except (zipfile.BadZipFile, OSError) as e:
        p.stops.append(f"{zpath} cannot be read as a zip archive ({e})")
        return
    files = [(i, parts) for i, parts in members if not i.is_dir()]
    items += archive_path_items(fdir, arch, files)
    there, differ, todo = [], [], []
    for i, parts in files:
        t = fdir.joinpath(*parts)
        if not t.exists():
            todo.append(i)
        elif t.is_file() and t.stat().st_size == i.file_size:
            there.append(i)
        else:
            differ.append(t)
    p.n_extract += len(todo)
    p.extract_bytes += sum(i.file_size for i in todo)
    p.disk_bytes += sum(i.file_size for i in todo)
    p.lines.append(fmt("extract", f"{arch.archive}: {arch.what}, {count(len(files), 'file')} "
                                  f"({sum(i.file_size for i, _ in files):,} B): {len(there):,} already there (by size; "
                                  f"the CRC-32 is checked in a real run), {len(todo):,} to extract "
                                  f"({sum(i.file_size for i in todo):,} B)"))
    if differ:
        p.stops.append(f"{count(len(differ), 'extracted file')} differ in size from {arch.archive}; a real run leaves "
                       f"them alone and reports them: {list_some(differ)}")
    if arch.mpr:
        mprs = [(i, parts) for i, parts in files if parts[-1].lower().endswith(".mpr")]
        conv = [(i, parts) for i, parts in mprs if not derived_up_to_date_by_size(fdir, parts, i.file_size)]
        if ctx.convert:
            p.n_convert += len(conv)
            p.convert_bytes += int(CSV_PER_MPR * sum(i.file_size for i, _ in conv))
            p.disk_bytes += int(CSV_PER_MPR * sum(i.file_size for i, _ in conv))
        p.lines.append(fmt("convert", f"{len(mprs)} .mpr -> derived/ CSV + JSON: {len(mprs) - len(conv)} up to date, "
                                      f"{len(conv)} to convert" + ("" if ctx.convert else " (skipped: --no-convert)")))


# ---------------------------------------------------------------- run
@dataclass
class Result:
    folder: str
    counts: dict = field(default_factory=lambda: dict.fromkeys(COLUMNS, 0))
    problems: list = field(default_factory=list)

    def add(self, key: str, n: int = 1) -> None:
        self.counts[key] += n

    def problem(self, key: str, text: str, n: int = 1) -> None:
        self.counts[key] += n
        self.problems.append(text)
        line("PROBLEM", text)


def remove_download_leftovers(folder_dir: Path, name: str) -> None:
    """Partial downloads (with their segment state) and copies of a file that is now in place."""
    part, state = part_paths(folder_dir, name)
    if state.is_file():
        discard(part)
        discard(state)
    remove_leftovers(folder_dir, name + ".copy")


def obtain(ctx: Ctx, ds: Dataset, name: str, size: int, sha: str, res: Result) -> bool:
    """Make <folder>/<name> present and verified. True on success."""
    fdir = ctx.data_root / ds.folder
    target = fdir / name
    if target.exists() or target.is_symlink():
        if not target.is_file():
            res.problem("failed", f"{target} exists but is not a file. It was left alone; move it away and run again.")
            return False
        actual = target.stat().st_size
        if actual == size:
            if size >= BIG_FILE:
                line("checking", f"{name} ({human(size)}) ...")
            got = ctx.memo.sha256(target)
            if got == sha:
                res.add("present")
                line("present", f"{name} ({size:,} B, SHA-256 OK)")
                remove_download_leftovers(fdir, name)
                return True
            detail = f"its SHA-256 is {got}, the manifest says {sha}"
        else:
            detail = f"it has {actual:,} bytes, the manifest says {size:,}"
        res.problem("failed", f"{target} exists but differs from the manifest ({detail}). It was left untouched. "
                              "If it is an incomplete or older copy, move or delete it yourself, then run this "
                              "command again.")
        return False

    if ctx.source is not None:
        src = ctx.source / ds.folder / name
        if src.is_file():
            if src.stat().st_size != size:
                line("not used", f"{src}: {src.stat().st_size:,} bytes instead of {size:,}")
            else:
                need = space_problem(ctx.data_root, size, f"copy {name}")
                if need:
                    res.problem("missing", need)
                    return False
                fdir.mkdir(parents=True, exist_ok=True)
                remove_leftovers(fdir, name + ".copy")
                line("copying", f"{name} ({human(size)}) from {src}")
                tmp = tmp_name(fdir, name + ".copy")
                try:
                    got = copy_with_sha256(src, tmp)
                except OSError as e:
                    discard(tmp)
                    if is_disk_full(e):
                        res.problem("failed", f"the disk is full while copying {name}. Free up space and run the "
                                              "same command again.")
                        return False
                    line("not used", f"{src}: it could not be copied ({describe_oserror(e)})")
                except BaseException:
                    discard(tmp)                 # Ctrl+C: no half-copied file stays behind
                    raise
                else:
                    if got == sha:
                        try:
                            move_into_place(tmp, target)
                        except OSError as e:
                            discard(tmp)
                            res.problem("failed", str(e) if isinstance(e, FileExistsError) else
                                        f"{target} could not be given its name ({describe_oserror(e)}). Run the "
                                        "same command again.")
                            return False
                        ctx.memo.remember(target, sha)
                        remove_download_leftovers(fdir, name)
                        res.add("copied")
                        line("copied", f"{name} (SHA-256 OK)")
                        return True
                    discard(tmp)
                    line("not used", f"{src}: its SHA-256 ({got}) differs from the manifest")
        else:
            line("no source", f"{src} does not exist")

    fdir.mkdir(parents=True, exist_ok=True)
    part = part_paths(fdir, name)[0]
    if not (part.is_file() and part.stat().st_size == size):
        need = space_problem(ctx.data_root, size, f"download {name}")
        if need:
            res.problem("missing", need)
            return False
    try:
        line("download", f"{name} ({size:,} B) from {ds.where()}")
        if ds.host == "zenodo":
            part, md5 = download_zenodo(ds.record, name, size, fdir, ctx.connections)
        else:
            part, md5 = download_mendeley(ds.record, ds.version, name, size, fdir, ctx.connections), None
    except ManualDownloadNeeded as e:
        res.problem("missing", f"{name} could not be downloaded automatically: {e}.\n    "
                    + mendeley_instructions(ds, name, size, fdir))
        return False
    except DownloadError as e:
        res.problem("missing", f"{name} could not be downloaded: {e}")
        return False
    except OSError as e:
        res.problem("failed", f"{name} could not be downloaded: {describe_oserror(e)}. Solve that, then run the "
                              "same command again (the download continues where it stopped).")
        return False
    return finish_download(ctx, ds, name, size, sha, part, md5, res)


def finish_download(ctx: Ctx, ds: Dataset, name: str, size: int, sha: str, part: Path, md5: str | None,
                    res: Result) -> bool:
    """Check a complete <name>.part (MD5 against the host if known, SHA-256 against the manifest)
    and give it its final name."""
    fdir = part.parent
    target = fdir / name
    state = part_paths(fdir, name)[1]
    if size >= BIG_FILE:
        line("checking", f"{name} ({human(size)}) ...")
    got_size = part.stat().st_size
    got_sha, got_md5 = file_hashes(part, with_md5=bool(md5))
    if got_size != size or (md5 and got_md5 != md5):
        discard(part)
        discard(state)
        what = (f"{got_size:,} bytes instead of {size:,}" if got_size != size
                else f"MD5 {got_md5} differs from the {md5} published by {ds.where()}")
        res.problem("failed", f"{name}: the download was damaged ({what}); it was removed. Run the same command "
                              "again to download it again.")
        return False
    if got_sha != sha:
        why = (f"{ds.where()} confirmed the MD5, so the record and the manifest disagree: tell the maintainer"
               if md5 else "delete that file and run again to retry; if it happens again, the file on the server "
                           "has changed: tell the maintainer")
        res.problem("failed", f"{name}: the downloaded file's SHA-256 ({got_sha}) differs from the manifest ({sha}). "
                              f"It was NOT put in place and is kept as {part}; {why}.")
        return False
    try:
        move_into_place(part, target)
    except OSError as e:
        res.problem("failed", (str(e) if isinstance(e, FileExistsError) else
                               f"{target} could not be given its name ({describe_oserror(e)})")
                    + f"; the checked download is kept as {part}")
        return False
    discard(state)
    ctx.memo.remember(target, sha)
    res.add("downloaded")
    line("downloaded", f"{name} ({'MD5 and ' if md5 else ''}SHA-256 OK)")
    return True


def extract_member(zf: zipfile.ZipFile, info: zipfile.ZipInfo, target: Path, tmp: Path) -> None:
    """Write one member to tmp (zipfile raises BadZipFile when the CRC-32 differs), then move it into place."""
    n = 0
    with zf.open(info) as src, open(tmp, "wb") as dst:
        for chunk in iter(lambda: src.read(CHUNK), b""):
            dst.write(chunk)
            n += len(chunk)
    if n != info.file_size:
        raise zipfile.BadZipFile(f"{n:,} bytes instead of {info.file_size:,}")
    target.parent.mkdir(parents=True, exist_ok=True)
    move_into_place(tmp, target)


def list_some(paths: list, k: int = 5) -> str:
    shown = "; ".join(str(p) for p in paths[:k])
    return shown + (f"; and {len(paths) - k} more" if len(paths) > k else "")


def extract(ctx: Ctx, ds: Dataset, arch: ArchivePlan, res: Result) -> list[Path] | None:
    """Extract the selected members. Returns the .mpr files to convert (present and correct), or None."""
    fdir = ctx.data_root / ds.folder
    zpath = fdir / arch.archive
    try:
        zf = zipfile.ZipFile(zpath)
    except (zipfile.BadZipFile, OSError) as e:
        res.problem("failed", f"{zpath} cannot be read as a zip archive ({e})")
        return None
    with zf:
        try:
            members = select_members(zf, arch)
        except UnsafeMember as e:
            res.problem("failed", f"{arch.archive}: {e}. Nothing was extracted.")
            return None
        files = [(i, parts) for i, parts in members if not i.is_dir()]
        mprs = [parts for i, parts in files if parts[-1].lower().endswith(".mpr")] if arch.mpr else []
        if arch.mpr and len(mprs) != arch.mpr:
            res.problem("failed", f"{arch.archive}: expected {arch.mpr} .mpr files to convert, found {len(mprs)}. "
                                  "Nothing was extracted; tell the maintainer.")
            return None
        lp = long_path_problem(archive_path_items(fdir, arch, files), ctx.data_root, ctx.long_paths)
        if lp:
            res.problem("failed", f"{arch.archive}: {lp}")
            return None
        total = sum(i.file_size for i, _ in files)
        line("extract", f"{arch.archive}: {arch.what} ({count(len(files), 'file')}, {human(total)})")
        good: set[tuple[str, ...]] = set()
        todo, conflicts = [], []
        there = [(i, parts) for i, parts in files if fdir.joinpath(*parts).exists()]
        if sum(i.file_size for i, _ in there) >= BIG_FILE:
            line("checking", f"{count(len(there), 'file')} already extracted "
                             f"({human(sum(i.file_size for i, _ in there))}) ...")
        for i, parts in files:
            t = fdir.joinpath(*parts)
            if t.exists() or t.is_symlink():
                if t.is_file() and t.stat().st_size == i.file_size and file_crc32(t) == i.CRC:
                    good.add(parts)
                    res.add("present")
                else:
                    conflicts.append(t)
            else:
                todo.append((i, parts, t))
        need = sum(i.file_size for i, _, _ in todo)
        sp = space_problem(ctx.data_root, need, f"extract {count(len(todo), 'file')} of {arch.archive}")
        if sp:
            res.problem("missing", sp, n=len(todo))
            return [fdir.joinpath(*parts) for parts in mprs if parts in good]
        errors: list[str] = []
        for i, parts in members:
            if i.is_dir():
                try:
                    fdir.joinpath(*parts).mkdir(parents=True, exist_ok=True)
                except OSError as e:
                    errors.append(f"{i.filename} ({describe_oserror(e)})")
        remove_leftovers(fdir, EXTRACT_TMP)
        tmp = tmp_name(fdir, EXTRACT_TMP)
        t0 = last = time.time()
        done_bytes = 0
        try:
            for k, (i, parts, t) in enumerate(todo):
                try:
                    extract_member(zf, i, t, tmp)
                except (zipfile.BadZipFile, zlib.error, EOFError, RuntimeError, NotImplementedError, OSError) as e:
                    discard(tmp)
                    if isinstance(e, OSError) and is_disk_full(e):
                        res.problem("failed", f"the disk is full; {count(len(todo) - k, 'file')} of {arch.archive} "
                                              "could not be extracted. Free up space and run the same command again.",
                                    n=len(todo) - k)
                        break
                    errors.append(f"{i.filename} ({type(e).__name__}: {e})")
                    continue
                good.add(parts)
                res.add("extracted")
                done_bytes += i.file_size
                if time.time() - last >= 30:
                    last = time.time()
                    say(f"    {k + 1:,} of {count(len(todo), 'file')} extracted ({human(done_bytes)} of {human(need)}, "
                        f"{(last - t0) / 60:.1f} min)")
        finally:
            discard(tmp)
        n_present = len(files) - len(todo) - len(conflicts)
        if todo:
            line("extracted", f"{count(res.counts['extracted'], 'file')} (CRC-32 OK); {n_present:,} were already there")
        else:
            line("present", ("all " if not conflicts else "") + f"{count(n_present, 'file')} already extracted "
                            "(size and CRC-32 OK)")
        if errors:
            res.problem("failed", f"{arch.archive}: {count(len(errors), 'member')} could not be extracted (nothing was "
                                  f"written for them): {list_some(errors)}", n=len(errors))
        if conflicts:
            res.problem("failed", f"{count(len(conflicts), 'file')} already there but different from {arch.archive} "
                                  "(size or CRC-32). Left untouched; delete them and run again to extract them "
                                  f"afresh: {list_some(conflicts)}", n=len(conflicts))
    return [fdir.joinpath(*parts) for parts in mprs if parts in good]


def galvani_available() -> bool:
    return importlib.util.find_spec("galvani") is not None


def derived_up_to_date(cm, src: Path, out_csv: Path, out_json: Path, memo: HashMemo) -> bool:
    """The test tools/convert_mpr.py applies before converting: both outputs there and the sidecar
    records the same source SHA-256 and converter version."""
    if not (out_csv.is_file() and out_json.is_file()):
        return False
    try:
        side = json.loads(out_json.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return side.get("converter_version") == cm.CONVERTER_VERSION and side.get("source_sha256") == memo.sha256(src)


def convert(ctx: Ctx, ds: Dataset, mprs: list[Path], expected: int, res: Result) -> None:
    if not ctx.convert:
        line("convert", f"skipped (--no-convert): {count(expected, '.mpr file')}")
        return
    lost = expected - len(mprs)                      # .mpr that are not correctly extracted: reported above
    if lost:
        res.add("missing", lost)
    if not mprs:
        return
    try:
        cm = tool("convert_mpr")
    except ImportError as e:
        res.problem("missing", f"the .mpr files cannot be converted ({e}). Install galvani (it brings numpy): "
                               f"{galvani_hint()}, then run this command again (or add --no-convert).", n=len(mprs))
        return
    todo = []
    for src in mprs:
        out_csv, out_json = cm.derived_paths(src, ctx.data_root)
        if derived_up_to_date(cm, src, out_csv, out_json, ctx.memo):
            res.add("present")
        else:
            todo.append((src, out_csv, out_json))
    line("convert", f"{count(len(mprs), '.mpr file')} -> derived/ CSV + JSON: {len(mprs) - len(todo)} up to date, "
                    f"{len(todo)} to convert")
    if not todo:
        return
    if not galvani_available():
        res.problem("missing", f"galvani is not installed, so {count(len(todo), '.mpr file')} could not be converted. "
                               "Install it: "
                               f"{galvani_hint()}, then run this command again (or add --no-convert to skip this).",
                    n=len(todo))
        return
    need = int(CSV_PER_MPR * sum(src.stat().st_size for src, _, _ in todo))
    sp = space_problem(ctx.data_root, need, f"convert {count(len(todo), '.mpr file')}")
    if sp:
        res.problem("missing", sp, n=len(todo))
        return
    for src, out_csv, out_json in todo:
        line("converting", f"{src.name} ...")
        try:
            cm.convert(src, out_csv, out_json, data_root=ctx.data_root, log=lambda m: say(f"    {m}"))
        except Exception as e:  # noqa: BLE001 - report every file, go on with the next
            res.problem("failed", f"conversion of {src.name} failed: {type(e).__name__}: {e}")
            continue
        res.add("converted")


def process(ctx: Ctx, plan: Plan) -> Result:
    ds = plan.ds
    res = Result(ds.folder)
    say(f"\n[{ds.folder}] {ds.where()} - {ds.page}")
    if plan.long_path:
        res.problem("failed", plan.long_path)
        say("  this folder is skipped until the problem above is solved")
        return res
    ok = True
    for name, size, sha in ds.files:
        ok = obtain(ctx, ds, name, size, sha, res) and ok
    if not ok:
        if plan.arch is not None:
            say("  extraction and conversion of this folder wait until the problem above is solved")
        return res
    if plan.arch is not None:
        mprs = extract(ctx, ds, plan.arch, res)
        if mprs is not None and plan.arch.mpr:
            convert(ctx, ds, mprs, plan.arch.mpr, res)
    return res


def verify_folders(ctx: Ctx, manifest: dict, folders: list[str]) -> bool:
    """The manifest check of tools/verify_data.py on these folders; True if every file is present and OK."""
    vd = tool("verify_data")
    sub = {"datasets": [d for d in manifest.get("datasets", []) if str(d.get("folder")) in folders]}
    original = vd.sha256_of
    vd.sha256_of = lambda p: ctx.memo.sha256(Path(p))     # reuse this run's hashes (same size and time)
    try:
        rep = vd.verify(sub, ctx.data_root, hash_present=True)
    finally:
        vd.sha256_of = original
    rep.unknown_folders = []                               # only the requested folders are reported here
    say("\nManifest check (tools/verify_data.py) of the requested folders:")
    for text in vd.format_report(rep, ctx.data_root).splitlines():
        say(f"  {text}")
    complete = all(f.status == "present" and f.sha_result == "ok" and f.size_result == "ok" for f in rep.files)
    return complete and not rep.errors


def print_plan(ctx: Ctx, plans: list[Plan], label: str) -> int:
    say(f"DRY RUN ({label}): nothing is downloaded, copied, extracted, converted or written.")
    for p in plans:
        say(f"\n[{p.ds.folder}] {p.ds.where()} - {p.ds.page}")
        for text in p.lines:
            say(text)
        for text in p.stops:
            line("STOP", text)
    print_totals(ctx, plans)
    return 0


def print_totals(ctx: Ctx, plans: list[Plan]) -> int:
    nd, bd = sum(p.n_download for p in plans), sum(p.download_bytes for p in plans)
    nc, bc = sum(p.n_copy for p in plans), sum(p.copy_bytes for p in plans)
    ne, be = sum(p.n_extract for p in plans), sum(p.extract_bytes for p in plans)
    nv, bv = sum(p.n_convert for p in plans), sum(p.convert_bytes for p in plans)
    need = sum(p.disk_bytes for p in plans)
    free = free_bytes(ctx.data_root)
    est = " (figures of the published archives for those not downloaded yet)" if any(p.estimated for p in plans) else ""
    say("")
    say(f"Download: {count(nd, 'file')}, {nbytes(bd)}")
    if ctx.source is not None:
        say(f"Copy:     {count(nc, 'file')}, {nbytes(bc)} from {ctx.source} (a file whose SHA-256 differs is downloaded)")
    say(f"Extract:  {count(ne, 'file')}, {nbytes(be)}{est}")
    say(f"Convert:  {count(nv, '.mpr file')}" + (f", about {human(bv)}" if nv else "")
        + ("" if ctx.convert else " (skipped: --no-convert)"))
    disk = Path(os.path.abspath(ctx.data_root)).anchor
    if free is None:
        say(f"Disk space: about {human(need)} needed (plus {human(SPACE_MARGIN)} to spare); the free space on "
            f"{disk} could not be read")
    else:
        enough = need + SPACE_MARGIN <= free
        say(f"Disk space: about {human(need)} needed (plus {human(SPACE_MARGIN)} to spare), {human(free)} free on "
            f"{disk} -> {'enough' if enough else 'NOT ENOUGH'}")
    if os.name == "nt":
        say("Windows long paths: " + ("enabled" if ctx.long_paths else long_path_summary(
            [(p.ds.folder, p.lp_issue) for p in plans if p.lp_issue is not None], ctx.data_root)))
    return need


def print_summary(results: list[Result]) -> None:
    say("\nSummary (number of files; present = already there and checked: manifest files, extracted files, "
        "up-to-date conversions)")
    width = max([len("folder")] + [len(r.folder) for r in results])
    say("  " + "folder".ljust(width) + "".join(f"{c:>11}" for c in COLUMNS))
    for r in results:
        say("  " + r.folder.ljust(width) + "".join(f"{r.counts[c]:>11,}" for c in COLUMNS))


def run(ctx: Ctx, manifest: dict, datasets: list[Dataset], label: str) -> int:
    reset_network_memory()
    if ctx.dry_run:
        root_note = "" if ctx.data_root.is_dir() else " (does not exist yet)"
    else:
        root_note = " (created)" if ctx.created_root else ""
    say(f"Data root: {ctx.data_root}{root_note}")
    say(f"Folders ({label}): {', '.join(d.folder for d in datasets)}")
    if ctx.source is not None:
        say(f"Source to copy from: {ctx.source}")
    if ctx.dry_run:
        rc = print_plan(ctx, [make_plan(ctx, ds) for ds in datasets], label)
        note = data_root_note(ctx.data_root)
        if note:
            say("\n" + note)
        return rc
    lock = DataRootLock(ctx.data_root, ctx.command)
    try:
        lock.acquire()
    except LockBusy as e:
        say(f"\nSTOPPED: {e}")
        return 1
    except OSError as e:
        say(f"\nSTOPPED: this tool cannot write in the data root {ctx.data_root} ({describe_oserror(e)}). Choose a "
            "folder you can write to with --data-root.")
        return 2
    with lock:
        if lock.warning:
            say(f"Note: {lock.warning}.")
        rc = work(ctx, manifest, datasets, label)
    if rc != 0 and ctx.created_root:
        with contextlib.suppress(OSError):
            ctx.data_root.rmdir()                # created by this run and still empty: leave no trace
    note = data_root_note(ctx.data_root)
    if note:
        say("\n" + note)
    return rc


def work(ctx: Ctx, manifest: dict, datasets: list[Dataset], label: str) -> int:
    """The real run, with the data-root lock held: plan, check the disk space, get every folder, verify."""
    plans = [make_plan(ctx, ds) for ds in datasets]
    need = print_totals(ctx, plans)
    sp = space_problem(ctx.data_root, need, "get everything requested")
    if sp:
        say(f"\nSTOPPED before changing anything: {sp} Or get fewer folders with --only.")
        return 1
    results = [process(ctx, p) for p in plans]
    print_summary(results)
    verified = verify_folders(ctx, manifest, [d.folder for d in datasets])
    problems = [(r.folder, t) for r in results for t in r.problems]
    done = sum(r.counts[c] for r in results for c in ("downloaded", "copied", "extracted", "converted"))
    bad = sum(r.counts[c] for r in results for c in ("missing", "failed"))
    say("")
    if problems:
        say(f"Problems ({len(problems)}):")
        for k, (folder, text) in enumerate(problems, 1):
            say(f"  {k}. [{folder}] {text}")
    if verified and not bad:
        if done == 0:
            say("Nothing to do: everything requested was already present and verified "
                "(nothing was downloaded, copied, extracted or converted).")
        say("Result: everything requested is present and verified.")
        return 0
    say("Result: NOT complete (see the problems above). Files that differ from the manifest or the archives were "
        "left untouched and finished work is kept: solve the problems, then run the same command again.")
    return 1


EPILOG = r"""sets (folders of the data root):
  small  zenodo_4032561, zenodo_17348838 (about 5.5 MB; a quick check that downloading works)
  ident  zenodo_7235858, zenodo_10637534, zenodo_23627601 + small (default; about 13.2 GB to download,
         about 19.4 GB on disk after extraction and conversion)
  all    ident + zenodo_6421061 (thermal) + mendeley_zh58byr53c (1S4P modules; about 14.0 GB to
         download, 21.8 GB on disk)

Running the same command again continues an interrupted download and does nothing when all is in
place. Files that differ from docs/data_manifest.yaml are never overwritten or deleted.
Only one run at a time works on a data root; Ctrl+C stops within seconds and keeps finished work.
Exit code: 0 everything requested is present and verified (a dry run: 0); 1 something is missing
or failed, or another run is using the data root; 2 wrong command line, or a data root or --source
that cannot be used; 130 interrupted (Ctrl+C)."""


def sentence(text: str) -> str:
    return text if text.endswith((".", "?", "!")) else text + "."


def bad_root(ap: argparse.ArgumentParser, origin: str, text: str, problem: str) -> int:
    """Stop with exit code 2 because the data root cannot be used; origin says where the path came from."""
    if origin == "--data-root":
        ap.error(f"--data-root {text}: {problem}")
    if origin == "BMS_SILS_DATA":
        where = "the environment variable BMS_SILS_DATA"
        advice = ("Give another folder with --data-root, or change BMS_SILS_DATA for good: "
                  + setx_command("BMS_SILS_DATA", "D:\\other folder") + " (then open a new terminal).")
    else:
        where = "the default: the folder data next to the repository folder"
        advice = "Give a data root with --data-root."
    print(f"get_data.py: the data root {text} (from {where}) cannot be used: {sentence(problem)}\n{advice}",
          file=sys.stderr)
    return 2


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, ValueError):
            stream.reconfigure(errors="replace")
    ap = argparse.ArgumentParser(
        prog="get_data.py", description=__doc__.split("\n\n")[0], epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--set", choices=("ident", "small", "all"), default=None,
                    help="which datasets (default: ident); see 'sets' below")
    ap.add_argument("--only", nargs="+", metavar="FOLDER",
                    help="only these folders of the data root, e.g. zenodo_4032561 (within --set if given, "
                         "else from all folders of the manifest)")
    ap.add_argument("--source", metavar="PATH",
                    help="another data root to copy from (a teammate's copy on a USB disk or a shared folder); a "
                         "file is copied only if its SHA-256 equals the manifest, otherwise it is downloaded")
    ap.add_argument("--data-root", metavar="PATH",
                    help="where the data goes (default: the BMS_SILS_DATA environment variable if set and not "
                         r"empty, else <repo>\..\data)")
    ap.add_argument("--dry-run", action="store_true",
                    help="only show what would be downloaded, copied, extracted and converted, the download size "
                         "and the disk space needed versus free; change nothing")
    ap.add_argument("--connections", type=int, default=4, metavar="N",
                    help="parallel connections per download (default 4)")
    ap.add_argument("--no-convert", action="store_true",
                    help="skip the conversion of the Expt 4 .mpr files (it needs galvani)")
    args = ap.parse_args(argv)
    words = list(argv) if argv is not None else sys.argv[1:]
    if args.connections < 1:
        ap.error("--connections must be at least 1")
    try:
        vd = tool("verify_data")
    except ImportError as e:
        print(pyyaml_message(e, words), file=sys.stderr)
        return 2
    try:
        manifest = vd.load_manifest(DEFAULT_MANIFEST)
        entries = {str(d.get("folder")): d for d in manifest["datasets"]}
        folders, label = choose_folders(ap, entries, args.set, args.only)
        datasets = [parse_dataset(entries[f]) for f in folders]
    except Exception as e:  # noqa: BLE001 - unreadable or incomplete manifest (YAML errors included)
        print(f"docs/data_manifest.yaml: {type(e).__name__}: {e}", file=sys.stderr)
        return 2
    if args.data_root is not None:
        origin, root_text = "--data-root", args.data_root
    else:
        origin = "BMS_SILS_DATA" if os.environ.get("BMS_SILS_DATA", "").strip() else "default"
        root_text = str(default_data_root())
    problem = path_problem(root_text, "setx BMS_SILS_DATA" if origin == "BMS_SILS_DATA" else "--data-root")
    if problem:
        return bad_root(ap, origin, root_text, problem)
    data_root = Path(os.path.abspath(root_text))
    source = None
    if args.source is not None:
        problem = path_problem(args.source, "--source")
        if problem:
            ap.error(f"--source {args.source}: {problem}")
        source = Path(os.path.abspath(args.source))
        if not source.is_dir():
            ap.error(f"--source {source}: there is no such folder (it should be a data root that holds the "
                     "zenodo_... folders, e.g. E:\\BMS_SILS\\data)")
        if same_folder(source, data_root):
            ap.error("--source is the data root itself")
    created = False
    if not args.dry_run:
        existed = data_root.is_dir()
        try:
            data_root.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            return bad_root(ap, origin, root_text, f"it cannot be created: {describe_oserror(e)}")
        created = not existed
    ctx = Ctx(data_root=data_root, source=source, connections=args.connections, convert=not args.no_convert,
              dry_run=args.dry_run, long_paths=long_paths_enabled(),
              command=subprocess.list2cmdline(["get_data.py", *words]), created_root=created)
    try:
        return run(ctx, manifest, datasets, label)
    except KeyboardInterrupt:
        say("\n" + INTERRUPTED)
        return 130
    except OSError as e:
        say(f"\nSTOPPED by an error of the operating system: {describe_oserror(e)}.\nFinished files and download "
            "progress are kept. Solve the problem (is the disk still connected? is it full? may you write there?), "
            "then run the same command again.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
