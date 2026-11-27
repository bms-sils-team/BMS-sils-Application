"""Platform parts of a drafted adapter (bms_core/adapter_ai.py: PLATFORM_PARTS, rule 11 of the request).

Host firmware of a pack with a gauge IC leaves the channel protections to that IC. An adapter must not write a model of
the IC: it names the platform part "virtual_gauge", and the platform compiles its own virtual gauge with the drafted
files. The thresholds and delays of the run (the DUT configuration, for example from a gauge settings file) then act
in the gauge, and the firmware reads the result over its own bus calls.

No model is called: the firmware is written by the test (a host application that reads SafetyStatus over a vendor I2C
call, compares no measured value itself and switches both FETs off through the gauge while it reports a temperature
fault) and the answer of the model is prepared. The build needs MSVC."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from bms_core import adapter_ai as aa
from bms_core import dut_build as db
from bms_core.cli import main

ROOT = Path(__file__).resolve().parents[2]
PARAMS = ROOT / "dut" / "dut_params_v2.json"
SCENARIOS = ROOT / "scenarios" / "generated" / "REQSET-M50T-3S4P-V0"
REQSET = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
HAVE_MSVC = db.find_vcvars()[0] is not None
needs_msvc = pytest.mark.skipif(not HAVE_MSVC, reason="MSVC x64 not found (vswhere / BMS_VCVARS64)")

APP_HEADER = """\
#ifndef APP_HOST_H
#define APP_HOST_H

#include <stdint.h>

typedef struct {
    uint32_t safety;      /* SafetyStatus of the gauge as it was read last */
    int comm_ok;          /* 1: the last transfer was acknowledged */
} AppStatus;

void App_Init(void);
void App_Poll(void);
const AppStatus *App_GetStatus(void);

#endif
"""
APP_SOURCE = """\
/* Host application of a pack with a gauge IC. The gauge protects voltage and current by itself; for a temperature
 * fault it opens one FET only, so this application switches both FETs off through the gauge until the fault is gone. */
#include "stm32f4xx_hal.h"
#include "app_host.h"

#define GAUGE_ADDRESS        (0x16U)
#define GAUGE_MAC            (0x00U)
#define GAUGE_SAFETY_STATUS  (0x51U)
#define SAFETY_TEMPERATURE   ((1UL << 12) | (1UL << 13) | (1UL << 26) | (1UL << 27))

extern I2C_HandleTypeDef hi2c1;
static AppStatus s_status;
static int s_fets_off;

static void write_word(uint16_t value)
{
    uint8_t bytes[2];
    bytes[0] = (uint8_t)(value & 0xFFU);
    bytes[1] = (uint8_t)(value >> 8);
    (void)HAL_I2C_Mem_Write(&hi2c1, GAUGE_ADDRESS, GAUGE_MAC, I2C_MEMADD_SIZE_8BIT, bytes, 2U, 10U);
}

void App_Init(void)
{
    s_status.safety = 0U;
    s_status.comm_ok = 0;
    s_fets_off = 0;
}

void App_Poll(void)
{
    uint8_t block[5] = {0U, 0U, 0U, 0U, 0U};
    if (HAL_I2C_Mem_Read(&hi2c1, GAUGE_ADDRESS, GAUGE_SAFETY_STATUS, I2C_MEMADD_SIZE_8BIT, block, 5U, 10U) == HAL_OK
        && block[0] == 4U) {
        s_status.safety = (uint32_t)block[1] | ((uint32_t)block[2] << 8) | ((uint32_t)block[3] << 16)
                          | ((uint32_t)block[4] << 24);
        s_status.comm_ok = 1;
    } else {
        s_status.comm_ok = 0;
        return;
    }
    if ((s_status.safety & SAFETY_TEMPERATURE) != 0UL) {
        if (s_fets_off == 0) {
            write_word(0x270CU);
            write_word(0x043DU);
            s_fets_off = 1;
        }
    } else if (s_fets_off != 0) {
        write_word(0x23A7U);
        s_fets_off = 0;
    }
}

const AppStatus *App_GetStatus(void)
{
    return &s_status;
}
"""
HAL_STAND_IN = """\
#ifndef SILS_STM32F4XX_HAL_H
#define SILS_STM32F4XX_HAL_H

#include <stdint.h>

typedef enum { HAL_OK = 0, HAL_ERROR = 1 } HAL_StatusTypeDef;
typedef struct { int unused; } I2C_HandleTypeDef;
#define I2C_MEMADD_SIZE_8BIT (1U)

HAL_StatusTypeDef HAL_I2C_Mem_Read(I2C_HandleTypeDef *bus, uint16_t address, uint16_t command, uint16_t command_size,
                                   uint8_t *data, uint16_t size, uint32_t timeout_ms);
HAL_StatusTypeDef HAL_I2C_Mem_Write(I2C_HandleTypeDef *bus, uint16_t address, uint16_t command, uint16_t command_size,
                                    uint8_t *data, uint16_t size, uint32_t timeout_ms);

#endif
"""
BUS_SOURCE = """\
/* The bus of the board: a block read at the address of the gauge reaches the virtual gauge of the platform. */
#include "stm32f4xx_hal.h"
#include "virtual_gauge.h"

I2C_HandleTypeDef hi2c1;

HAL_StatusTypeDef HAL_I2C_Mem_Read(I2C_HandleTypeDef *bus, uint16_t address, uint16_t command, uint16_t command_size,
                                   uint8_t *data, uint16_t size, uint32_t timeout_ms)
{
    uint8_t length = 0U;
    (void)bus;
    (void)command_size;
    (void)timeout_ms;
    if (address != VGAUGE_SMBUS_ADDRESS || data == 0 || size < 2U) {
        return HAL_ERROR;
    }
    if (VGauge_ReadBlock((uint8_t)command, &data[1], (uint8_t)(size - 1U), &length) != VGAUGE_OK) {
        return HAL_ERROR;
    }
    data[0] = length;
    return HAL_OK;
}

HAL_StatusTypeDef HAL_I2C_Mem_Write(I2C_HandleTypeDef *bus, uint16_t address, uint16_t command, uint16_t command_size,
                                    uint8_t *data, uint16_t size, uint32_t timeout_ms)
{
    (void)bus;
    (void)command_size;
    (void)timeout_ms;
    if (address != VGAUGE_SMBUS_ADDRESS || data == 0 || size != 2U) {
        return HAL_ERROR;
    }
    if (VGauge_WriteWord((uint8_t)command, (uint16_t)((uint16_t)data[0] | ((uint16_t)data[1] << 8))) != VGAUGE_OK) {
        return HAL_ERROR;
    }
    return HAL_OK;
}
"""
ENTRY_SOURCE = """\
/* The contract entry: one tick of the virtual gauge, then one poll of the host application. */
#include "bms_dut_v2.h"
#include "bms_dut_v2_reset.h"
#include "bms_dut_v2_command.h"
#include "app_host.h"
#include "virtual_gauge.h"

static int s_powered;
static float s_commands[BMS_DUT_V2_COMMAND_VALUES];

/* What reaches the pack from outside. This application has no input for it; the values are kept. */
void bms_dut_command_v2(const float commands[BMS_DUT_V2_COMMAND_VALUES])
{
    uint32_t i;
    for (i = 0U; i < BMS_DUT_V2_COMMAND_VALUES; ++i) {
        s_commands[i] = commands[i];
    }
}

void bms_dut_reset_v2(void)
{
    VGauge_PowerOn();
    App_Init();
    s_powered = 1;
}

int bms_dut_step_v2(float max_group_voltage_v, float min_group_voltage_v, float pack_current_a, float temperature_c,
                    const float thresholds[BMS_DUT_V2_THRESHOLDS], const uint32_t delays[BMS_DUT_V2_THRESHOLDS],
                    const uint32_t count_in[BMS_DUT_V2_CHANNELS], const int32_t tripped_in[BMS_DUT_V2_CHANNELS],
                    uint32_t count_out[BMS_DUT_V2_CHANNELS], int32_t tripped_out[BMS_DUT_V2_CHANNELS],
                    int32_t *charge_enable_out, int32_t *discharge_enable_out, uint32_t *fault_mask_out)
{
    VGaugeSettings settings;
    VGaugePackValues pack;
    VGaugeProtectionState state_in;
    VGaugeProtectionState state_out;
    uint32_t mask = 0UL;
    uint32_t i;
    if (s_powered == 0) {
        bms_dut_reset_v2();
    }
    for (i = 0U; i < BMS_DUT_V2_CHANNELS; ++i) {
        settings.protection[i].trip = thresholds[2U * i];
        settings.protection[i].recovery = thresholds[2U * i + 1U];
        settings.protection[i].trip_ticks = delays[2U * i];
        settings.protection[i].recovery_ticks = delays[2U * i + 1U];
        state_in.count[i] = count_in[i];
        state_in.tripped[i] = tripped_in[i];
        state_out.count[i] = 0U;
        state_out.tripped[i] = 1;
    }
    pack.max_cell_voltage_v = max_group_voltage_v;
    pack.min_cell_voltage_v = min_group_voltage_v;
    pack.current_a = pack_current_a;
    pack.temperature_c = temperature_c;
    VGauge_Step(&settings, &pack, &state_in, &state_out, 100U);
    App_Poll();
    for (i = 0U; i < BMS_DUT_V2_CHANNELS; ++i) {
        count_out[i] = state_out.count[i];
        tripped_out[i] = state_out.tripped[i];
        mask |= (state_out.tripped[i] != 0) ? (1UL << i) : 0UL;
    }
    *charge_enable_out = VGauge_ChargeFetOn();
    *discharge_enable_out = VGauge_DischargeFetOn();
    if (App_GetStatus()->comm_ok == 0) {
        *fault_mask_out = BMS_DUT_V2_FAULT_ALL_CHANNELS | BMS_DUT_V2_FAULT_INVALID;
        return -1;
    }
    *fault_mask_out = mask;
    return 0;
}
"""


def _firmware(tmp_path: Path) -> Path:
    fw = tmp_path / "fw"
    (fw / "Core" / "Inc").mkdir(parents=True)
    (fw / "Core" / "Src").mkdir(parents=True)
    (fw / "Core" / "Inc" / "app_host.h").write_text(APP_HEADER, encoding="ascii", newline="\n")
    (fw / "Core" / "Src" / "app_host.c").write_text(APP_SOURCE, encoding="ascii", newline="\n")
    return fw


def _draft(**over) -> dict:
    item = {"contract": "x", "firmware": "y", "how": "z"}
    draft = {
        "summary": "The firmware reads a gauge IC over I2C and has no protection of its own; the adapter builds with the "
                   "platform's virtual gauge and lets the firmware's bus call reach it.",
        "mapping": {"step": "VGauge_Step, then App_Poll.", "inputs": [item], "outputs": [item], "configuration": [item],
                    "state": "s_status of the firmware and the gauge; the reset entry powers both on.",
                    "stand_ins": [{"header": "Core/Inc/stm32f4xx_hal.h", "provides": "HAL_I2C_Mem_Read", "why": "no vendor library on a PC"}],
                    "excluded_sources": [], "assumptions": [], "open_questions": []},
        "files": [{"path": "stand_ins/stm32f4xx_hal.h", "purpose": "stand-in for the vendor header", "content": HAL_STAND_IN},
                  {"path": "sils/sils_bus.c", "purpose": "the bus call, reaching the virtual gauge", "content": BUS_SOURCE},
                  {"path": "sils/sils_entry.c", "purpose": "the contract entry", "content": ENTRY_SOURCE}],
        "platform_parts": ["virtual_gauge"],
    }
    draft.update(over)
    return draft


class Canned:
    def __init__(self, answers):
        self.answers, self.prompts = list(answers), []

    def problem(self):
        return None

    def describe(self):
        return {"backend": "canned", "model": "none", "effort": None, "account": "none"}

    def draft(self, system, prompt, schema):
        self.prompts.append(prompt)
        return self.answers.pop(0), {"seconds": 0.0}


# ----------------------------------------------------------------------------------------------- the request, the check
def test_the_request_offers_the_virtual_gauge_with_its_header_and_the_example_entry(tmp_path):
    prompt = aa.build_prompt(_firmware(tmp_path), None)
    assert '11. Platform parts.' in prompt and 'Platform part "virtual_gauge"' in prompt
    header = (ROOT / "dut" / "examples" / "gauge_host_smbus" / "sim" / "virtual_gauge.h").read_text(encoding="utf-8")
    entry = (ROOT / "dut" / "examples" / "gauge_host_smbus" / "sim" / "sim_entry.c").read_text(encoding="utf-8")
    assert header.rstrip() in prompt and entry.rstrip() in prompt
    assert "A status, safety or protection register is never answered by the adapter." in prompt
    # rule 12: what reaches the pack from outside, with the headers of the optional entries
    assert "12. What reaches the pack from outside." in prompt
    for name in ("bms_dut_v2_command.h", "bms_dut_v2_telemetry.h", "bms_dut_v2_report.h"):
        assert (ROOT / "dut" / "interface" / name).read_text(encoding="utf-8").rstrip() in prompt, name
    # the gauge's own source is not sent: the adapter builds with it, it does not copy it
    assert "static int protection_step" not in prompt and prompt.count("----- BEGIN virtual_gauge.c -----") == 0
    # what the gauge answers since it got more registers, and its calls for the board around it
    about, rules = aa.PLATFORM_PARTS["virtual_gauge"]["about"], " ".join(aa.RULES.split())
    assert about in prompt
    for register in ("Voltage 0x09", "AverageCurrent 0x0B", "RemainingCapacity 0x0F", "FullChargeCapacity 0x10", "PFStatus 0x53",
                     "GaugingStatus 0x56", "DAStatus2 0x72", "shutdown command 0x0010", "manual permanent failure key"):
        assert register in about, register
    assert ("the gauge answers the words 0x08, 0x09, 0x0A, 0x0B, 0x0D, 0x0F and 0x10, the blocks 0x51, 0x53, 0x54, 0x56, "
            "0x71 and 0x72") in rules
    for call in ("VGauge_SetSeriesCells", "VGauge_SetBusVoltage", "VGauge_InjectPermanentFail", "VGauge_OperationStatus",
                 "VGauge_IsShutDown"):
        assert call in about and call in rules and f" {call}(" in header, call
    # the cell count is set by a call (the app builds an adapter without build flags) and named in the mapping
    assert ("set the number of cells in series the firmware is written for with VGauge_SetSeriesCells (1 to 4) before the "
            'first step, and in the reset entry too, and name it in "mapping.configuration"') in rules
    assert "are build constants of its header and stay at their defaults" in rules and "/DVGAUGE_" not in aa.RULES
    # a charger voltage is no contract input: the adapter says which one it hands to the gauge
    assert "the voltage of a charger at the pack terminal is not part of the contract." in rules
    assert 'states that voltage in "mapping.inputs" and lists it under "open_questions"' in rules
    assert "the adapter itself still answers no status register" in rules


def test_a_draft_names_only_known_parts_and_adds_no_file_of_a_part(tmp_path):
    fw = aa.collect_sources(_firmware(tmp_path))
    assert aa.check_draft(_draft(), fw) is None
    assert aa.check_draft(_draft(platform_parts=[]), fw) is None                 # the bus file would then not link, the check passes
    assert "does not have the asked form" in aa.check_draft(_draft(platform_parts=["power_stage"]), fw)
    own = _draft()
    own["files"].append({"path": "sils/virtual_gauge.c", "purpose": "a gauge of my own", "content": "int gauge_of_my_own;\n"})
    assert "is that of a file of the platform part 'virtual_gauge', which the platform adds itself (rule 11)" in aa.check_draft(own, fw)
    own["platform_parts"] = []
    assert aa.check_draft(own, fw) is None                                       # without the part the name is free
    clash = fw + [{"path": "Core/Src/virtual_gauge.c", "kind": "c", "bytes": 1, "sha256": "0", "text": ""}]
    assert "cannot be built with this firmware: the firmware has a file named virtual_gauge.c too" in aa.check_draft(_draft(), clash)
    assert aa.platform_part_names(_draft()) == ["virtual_gauge"] and aa.platform_part_names({"platform_parts": []}) == []
    assert aa.platform_part_names(None) == []


# ----------------------------------------------------------------------------------------------- the build and the run
@pytest.fixture(scope="module")
def drafted(tmp_path_factory):
    if not HAVE_MSVC:
        pytest.skip("MSVC x64 not found (vswhere / BMS_VCVARS64)")
    tmp = tmp_path_factory.mktemp("gauge_part")
    fw = _firmware(tmp)
    record = aa.draft_adapter(fw, tmp / "work", Canned([_draft()]), consent=True)
    assert record["status"] == "draft_built", record["reason"]
    return fw, tmp / "work", record


@needs_msvc
def test_the_part_is_copied_compiled_and_recorded(drafted):
    fw, work, record = drafted
    assert record["firmware"]["plain_build"]["status"] == "build_failed"          # alone the firmware has no vendor header
    (part,) = record["draft"]["platform_parts"]
    assert part["name"] == "virtual_gauge" and [f["path"] for f in part["files"]] == ["virtual_gauge.h", "virtual_gauge.c"]
    for f in part["files"]:
        data = (work / "platform" / f["path"]).read_bytes()
        assert data == (ROOT / f["from"]).read_bytes() and f["sha256"] == aa._sha256(data) and f["bytes"] == len(data)
    sources = [Path(s).as_posix() for s in record["build"]["sources"]]
    assert sources[0].endswith("fw/Core/Src/app_host.c") and sources[-1].endswith("work/platform/virtual_gauge.c")
    assert any(s.endswith("work/adapter/sils/sils_entry.c") for s in sources)
    assert Path(record["build"]["include_dirs"][-1]).as_posix().endswith("work/platform")
    assert not (work / "adapter" / "virtual_gauge.c").exists(), "the part is no drafted file"
    assert aa.changes_since_draft(work) == []


@needs_msvc
def test_the_protections_of_the_run_act_in_the_gauge_and_the_firmware_reads_them(drafted, tmp_path, capsys):
    _fw, work, _record = drafted
    record, built = aa.approve_build(work, "a person", out_dir=tmp_path / "build")
    assert record["status"] == "approved" and built.ok
    assert (built.record.get("command") or {}).get("entry") == "bms_dut_command_v2", "the drafted command entry is exported"
    desc = json.loads((tmp_path / "build" / aa.DESCRIPTOR_NAME).read_text(encoding="utf-8"))
    assert any(Path(s).name == "virtual_gauge.c" for s in desc["sources"])
    assert any(Path(i).as_posix().endswith("work/platform") for i in desc["include_dirs"])
    # the whole Tier A suite: the gauge runs the protections with the DUT configuration of the run, the firmware reads
    # them over its bus call. No scenario fails, as for the platform's own gauge example.
    capsys.readouterr()
    out = tmp_path / "suite.json"
    code = main(["suite", str(SCENARIOS), "--reqset", str(REQSET), "--dut-params", str(PARAMS), "--dll", str(built.dll),
                 "--out", str(out)])
    printed = capsys.readouterr().out
    counts = json.loads(out.read_text(encoding="utf-8"))["counts"]
    assert code == 0 and counts.get("FAIL", 0) == 0 and counts["PASS"] >= 160, counts
    assert aa.ADAPTER_NOTE in printed and "approved by a person" in printed


@needs_msvc
def test_a_changed_part_copy_stops_the_approval(drafted, tmp_path):
    import shutil
    _fw, work, _record = drafted
    copy = tmp_path / "work"
    shutil.copytree(work, copy)
    (copy / "platform" / "virtual_gauge.c").write_text("int another_gauge;\n", encoding="ascii")
    assert aa.changes_since_draft(copy) == ["the platform part file virtual_gauge.c is not the one the draft was built with"]
    with pytest.raises(aa.AdapterError, match="the platform part file virtual_gauge.c is not the one the draft was built with"):
        aa.approve(copy, "a person")
    (copy / "platform" / "extra.c").write_text("int extra;\n", encoding="ascii")
    assert "does not hold exactly their files (extra.c)" in aa.changes_since_draft(copy)[0]


# --------------------------------------------------------------- the descriptor and the working copy of the platform
@needs_msvc
def test_the_descriptor_is_written_again_for_the_platform_that_runs_now(drafted, tmp_path, capsys):
    """The descriptor of an approval names the folder of the contract header in the working copy of the platform that
    took the approval. When that working copy is gone (2026-11-27: six approved adapters of 2026-11-16 and 11-18 could
    not run for that reason), adapter-descriptor writes the folder of this platform into it; the approval, the DLL and
    both records stay what they were."""
    import shutil
    _fw, work, _record = drafted
    copy = tmp_path / "work"
    shutil.copytree(work, copy)
    _approved, built = aa.approve_build(copy, "a person")
    path = built.dll.parent / aa.DESCRIPTOR_NAME
    first = path.read_bytes()
    desc = json.loads(first)
    assert Path(desc["include_dirs"][-1]) == aa.DEFAULT_INTERFACE_HEADER.parent
    same = aa.write_descriptor_of_today(copy)
    assert same["changed"] is False and same["before"] == same["after"] and path.read_bytes() == first   # nothing written

    gone = (tmp_path / "removed_tree" / "dut" / "interface").as_posix()        # what a removed working copy leaves
    path.write_text(json.dumps({**desc, "include_dirs": desc["include_dirs"][:-1] + [gone]}, indent=2), encoding="utf-8")
    kept = (built.dll, copy / aa.RECORD_NAME, built.dll.parent / aa.RECORD_NAME, built.dll.parent / db.RECORD_NAME)
    before = [aa._sha256(p.read_bytes()) for p in kept]
    capsys.readouterr()
    assert main(["adapter-descriptor", str(copy)]) == 0
    printed = capsys.readouterr().out
    assert f"  {gone} -> {aa.DEFAULT_INTERFACE_HEADER.parent.as_posix()}" in printed
    assert "the approval, the DLL and every file are as they were" in printed
    assert json.loads(path.read_text(encoding="utf-8")) == desc
    assert before == [aa._sha256(p.read_bytes()) for p in kept]
    assert "approved by a person" in aa.descriptor_note(path)
    assert main(["adapter-descriptor", str(copy)]) == 0
    assert "the descriptor already names the folders of this platform" in capsys.readouterr().out


@needs_msvc
def test_no_descriptor_is_written_for_what_is_not_the_approval(tmp_path, monkeypatch, capsys):
    """adapter-descriptor approves nothing: a draft, a file that changed after the approval and a platform with another
    contract header are refused, and the descriptor of the approval stays as it is."""
    work = tmp_path / "work"
    record = aa.draft_adapter(_firmware(tmp_path), work, Canned([_draft()]), consent=True)
    assert record["status"] == "draft_built", record["reason"]
    with pytest.raises(aa.AdapterError, match="this adapter is not approved"):
        aa.write_descriptor_of_today(work)
    assert main(["adapter-descriptor", str(work)]) == 2
    assert "this adapter is not approved" in capsys.readouterr().err

    _approved, built = aa.approve_build(work, "a person")
    path = built.dll.parent / aa.DESCRIPTOR_NAME
    first = path.read_bytes()
    other = tmp_path / "another_platform" / "dut" / "interface" / "bms_dut_v2.h"
    other.parent.mkdir(parents=True)
    other.write_bytes(aa.DEFAULT_INTERFACE_HEADER.read_bytes() + b"/* another contract */\n")
    with monkeypatch.context() as m:
        m.setattr(aa, "DEFAULT_INTERFACE_HEADER", other)
        with pytest.raises(aa.AdapterError, match="the contract header of this platform is not the one the approved build"):
            aa.write_descriptor_of_today(work)
    entry = work / "adapter" / "sils" / "sils_entry.c"
    entry.write_text(entry.read_text(encoding="ascii") + "\n/* changed after the approval */\n", encoding="ascii", newline="\n")
    with pytest.raises(aa.AdapterError, match="draft the adapter again"):
        aa.write_descriptor_of_today(work)
    assert path.read_bytes() == first
