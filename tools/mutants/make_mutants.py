"""Generate mutant copies of the DUT source for mutation testing (tool-qualification evidence).

Each mutant applies exactly one textual change to dut/Core/Src/bms_protection.c and is built
to its own DLL with the same flags as the real DUT (without /WX: a mutant may warn). A mutant
is "killed" when at least one generated scenario FAILs against the unchanged requirement set
(python -m bms_core mutants). A surviving mutant means the suite has a blind spot and becomes
a new scenario.

Usage (from the repo root):
    py -3.12 tools/mutants/make_mutants.py            # build/mutants/<name>/{bms_protection.c, bms_protection__<name>.dll, MUTANT.txt}
    py -3.12 tools/mutants/make_mutants.py --check    # only verify that every pattern matches exactly once
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "dut" / "Core" / "Src" / "bms_protection.c"
INC = ROOT / "dut" / "Core" / "Inc"
OUT = ROOT / "build" / "mutants"
DEF = ROOT / "tools" / "bms_protection.def"
# vcvars64.bat as bms_core.dut_build finds it (vswhere: Visual Studio 2022 or the Build Tools with the C++ x64 tools;
# BMS_VCVARS64 overrides); this path only when that module cannot be imported or finds nothing
VCVARS_FALLBACK = r"C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat"

# name -> (exact text to replace [must occur exactly once], replacement, seeded defect)
MUTANTS: dict[str, tuple[str, str, str]] = {
    "high_trip_ge_to_gt": (
        "    } else if (measurement >= config->trip_threshold) {",
        "    } else if (measurement > config->trip_threshold) {",
        "inclusive boundary lost on high-limit trip (COV/OCC)"),
    "low_trip_le_to_lt": (
        "    } else if (measurement <= config->trip_threshold) {",
        "    } else if (measurement < config->trip_threshold) {",
        "inclusive boundary lost on low-limit trip (CUV/OCD)"),
    "high_trip_off_by_one": (
        "    } else if (measurement >= config->trip_threshold) {\n        ++count;\n        if (count >= config->trip_delay_ticks) {",
        "    } else if (measurement >= config->trip_threshold) {\n        ++count;\n        if (count > config->trip_delay_ticks) {",
        "high-limit trip one tick late (N+1)"),
    "high_no_counter_reset": (
        "    } else if (measurement >= config->trip_threshold) {\n        ++count;\n        if (count >= config->trip_delay_ticks) {\n            count = 0U;\n            tripped = 1;\n        }\n    } else {\n        count = 0U;\n    }",
        "    } else if (measurement >= config->trip_threshold) {\n        ++count;\n        if (count >= config->trip_delay_ticks) {\n            count = 0U;\n            tripped = 1;\n        }\n    } else {\n        /* mutant: counter not reset */\n    }",
        "high-limit counter not reset on a non-qualifying tick"),
    "high_recovery_le_to_lt": (
        "        if (measurement <= config->recovery_threshold) {",
        "        if (measurement < config->recovery_threshold) {",
        "inclusive boundary lost on high-limit recovery"),
    "high_recovery_off_by_one": (
        "        if (measurement <= config->recovery_threshold) {\n            ++count;\n            if (count >= config->recovery_delay_ticks) {",
        "        if (measurement <= config->recovery_threshold) {\n            ++count;\n            if (count > config->recovery_delay_ticks) {",
        "high-limit recovery one tick late (M+1)"),
    "high_latch_lost": (
        "        } else {\n            count = 0U;\n        }\n    } else if (measurement >= config->trip_threshold) {",
        "        } else {\n            count = 0U;\n            tripped = 0; /* mutant: latch lost inside the hysteresis band */\n        }\n    } else if (measurement >= config->trip_threshold) {",
        "high-limit latch released on a non-recovering tick"),
    "charge_enable_wrong_channel": (
        "        (outputs->cov_trip == 0 && outputs->occ_trip == 0) ? 1 : 0;",
        "        (outputs->cov_trip == 0 && outputs->ocd_trip == 0) ? 1 : 0;",
        "charge permission keys on OCD instead of OCC"),
    "discharge_enable_ignores_ocd": (
        "        (outputs->cuv_trip == 0 && outputs->ocd_trip == 0) ? 1 : 0;",
        "        (outputs->cuv_trip == 0) ? 1 : 0;",
        "discharge permission ignores OCD"),
    "mask_cuv_bit_missing": (
        "    if (outputs->cuv_trip != 0) {\n        mask |= BMS_FAULT_CUV;\n    }\n",
        "",
        "fault mask never sets the CUV bit"),
    "drop_invalid_bit": (
        "BMS_FAULT_OCC | BMS_FAULT_OCD |\n                          BMS_FAULT_INVALID;",
        "BMS_FAULT_OCC | BMS_FAULT_OCD;",
        "fail-safe does not set BMS_FAULT_INVALID"),
    "ocd_sign_flip": (
        "    update_low_limit(inputs->pack_current_a, &config->ocd,",
        "    update_low_limit(-inputs->pack_current_a, &config->ocd,",
        "OCD evaluated on negated current (sign convention error)"),
    "no_max_lt_min_check": (
        "        inputs->max_group_voltage_v < inputs->min_group_voltage_v ||\n",
        "",
        "max < min input inconsistency not rejected"),
    "wrapper_cuv_index_swap": (
        "    config.cuv.trip_threshold = thresholds[2];\n    config.cuv.recovery_threshold = thresholds[3];",
        "    config.cuv.trip_threshold = thresholds[3];\n    config.cuv.recovery_threshold = thresholds[2];",
        "wrapper maps CUV trip/recovery thresholds to swapped array slots"),
}


def check_patterns(original: str) -> bool:
    ok = True
    for name, (old, _new, _what) in MUTANTS.items():
        n = original.count(old)
        if n != 1:
            print(f"PATTERN {name}: occurs {n} times (expected 1)")
            ok = False
    print(f"{len(MUTANTS)} mutant patterns, {'all unique' if ok else 'PROBLEMS'}")
    return ok


def vcvars() -> str:
    """vcvars64.bat of the MSVC x64 toolchain (bms_core.dut_build.find_vcvars), else VCVARS_FALLBACK."""
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    try:
        from bms_core.dut_build import find_vcvars
    except ImportError:
        return VCVARS_FALLBACK
    path, how = find_vcvars()
    if path is None:
        print(f"MSVC x64 not found ({how}); trying {VCVARS_FALLBACK}")
        return VCVARS_FALLBACK
    return str(path)


def build(src: Path, out_dir: Path, dll_name: str) -> bool:
    out_dir.mkdir(parents=True, exist_ok=True)
    cmd = (f'"{vcvars()}" >nul 2>&1 && cd /d "{out_dir}" && '
           f'cl /nologo /W4 /TC /O2 /fp:precise /I "{INC}" /LD "{src}" /Fe:{dll_name} /link /DEF:"{DEF}" /Brepro')
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        print(r.stdout[-1200:], r.stderr[-800:])
    return r.returncode == 0


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    original = SRC.read_text(encoding="utf-8")
    if not check_patterns(original):
        return 2
    if "--check" in argv:
        return 0
    ok = 0
    for name, (old, new, what) in MUTANTS.items():
        mutated = original.replace(old, new)
        assert mutated != original
        d = OUT / name
        d.mkdir(parents=True, exist_ok=True)
        for stale in d.glob("*"):
            stale.unlink()
        (d / "bms_protection.c").write_text(mutated, encoding="utf-8")
        (d / "MUTANT.txt").write_text(f"{name}\n{what}\n", encoding="utf-8")
        if build(d / "bms_protection.c", d, f"bms_protection__{name}.dll"):
            ok += 1
            print(f"built {name:30s} - {what}")
        else:
            print(f"BUILD FAILED {name}")
    print(f"{ok}/{len(MUTANTS)} mutants built under {OUT}")
    return 0 if ok == len(MUTANTS) else 1


if __name__ == "__main__":
    sys.exit(main())
