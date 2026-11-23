"""Copy the licence files of the Python that runs this script and of its installed packages into a folder (step 4 of
tools/standalone/build_standalone.ps1, run with the virtual environment of the standalone build)."""

import importlib.metadata as md
import sys
from pathlib import Path

NAMES = ("LICENSE", "LICENCE", "COPYING", "NOTICE", "AUTHORS")


def main(out: Path) -> int:
    out.mkdir(parents=True, exist_ok=True)
    count = 0
    python_licence = Path(sys.base_prefix) / "LICENSE.txt"
    if python_licence.is_file():
        (out / "Python-LICENSE.txt").write_bytes(python_licence.read_bytes())
        count += 1
    for dist in md.distributions():
        name = dist.metadata["Name"]
        for f in dist.files or []:
            fname = Path(str(f)).name
            if fname.upper().startswith(NAMES):
                src = Path(str(f.locate()))
                if src.is_file():
                    (out / f"{name}-{fname}").write_bytes(src.read_bytes())
                    count += 1
    print(f"{count} licence file(s) -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
