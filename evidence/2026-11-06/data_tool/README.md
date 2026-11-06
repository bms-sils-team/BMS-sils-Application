# data_tool: verification of `tools/get_data.py` (2026-11-03)

`tools/get_data.py` fetches the public measurement data (it never lives in git) in one command:
download or copy, check against `docs/data_manifest.yaml`, extract, convert. It was written,
verified and fixed by three agents of one workflow on 2026-11-03. Their results, copied unchanged
(file times in `../SOURCES.tsv`):

| file | role | result |
|---|---|---|
| `getdata_G1_result.json` | author (G1) | wrote the tool and `tests/python/test_get_data.py` ("55 offline tests, plus 2 network tests"); live `--set small` into an empty root "exit 0 in 43 s"; `--set ident --source C:\Work\BMS_SILS\data` "exit 0 in 2 min 9 s", then compared with the real data root (same relative paths and sizes, the 9 derived CSVs byte-identical, only the 9 JSON sidecars differ) |
| `getdata_G2_result.json` | verifier (G2) | verdict `OK_WITH_FIXES`, 6 findings (2 medium: an unusable data root crashed with a traceback; two runs on one data root were not prevented; 4 low: offline waits, slow Ctrl+C, no hint for MATLAB after `--data-root`, message details), 18 tests; download sizes in its summary: small 5,514,099 B, ident 13,153,406,866 B (19.43 GB on disk), all 14,001,641,976 B (21.78 GB) |
| `getdata_G3_fixer_result.json` | fixer (G3) | the `result` object of line 3 of `wf_40a8a66f-97c_journal.jsonl` (agent a446804fd551dd218, label "G3 fix findings (resume)"), written out with indentation; all 6 findings reproduced and fixed, "18 new tests, 2 updated"; "97 passed and 2 skipped" for the get_data, verify_data and convert_mpr tests; full suite "338 passed, 2 skipped"; live `--set small` "exit 0 in 39 s", local `--set ident` "exit 0 in 151 s"; the real data root listing (1,985 entries) unchanged |
| `wf_40a8a66f-97c_journal.jsonl` | the workflow journal | copied unchanged, so the extraction above can be checked |

What the records show: the tool works as specified for a teammate without git or Python
experience, refuses unusable paths and concurrent runs with plain messages, resumes interrupted
downloads, never overwrites differing files, and leaves the real data folder untouched. Remaining
limits are listed in the fixer's `issues` (for example, Ctrl+C during the single record lookup is
seen only when that request returns, and the long-path refusal was tested only with long paths
simulated as off).

Regenerate (from the repository root, Python 3.12):

```powershell
py -3.12 -m pytest tests/python/test_get_data.py tests/python/test_verify_data.py tests/python/test_convert_mpr.py -q
py -3.12 tools\get_data.py --dry-run --set ident
```

The network tests run only with `BMS_SILS_NET_TESTS=1`. The live runs of the records used scratch
data roots that no longer exist.
