# Recorded Tier B runs for re-judging (tests/python/test_applicability.py)

Byte-for-byte copies of run files kept in `evidence/2026-11-06/` (the tests never read the evidence
folder itself). `MANIFEST.tsv` lists every copy with its source and SHA-256; each SHA-256 equals the
one in `evidence/2026-11-06/SOURCES.tsv`. `.gitattributes` keeps the bytes unchanged in git.

| folder | what | used for |
|---|---|---|
| `capcheck_k1/K1-T-1S1P`, `capcheck_k1/K1-T-2S3P` | capability check K1 of 2026-11-03: the OCD step of `SCN-OCD-CL-302` on a 1S1P and a 2S3P pack (job, signals, plant, engine result, run record) | gap G7: `REQ-OCD-TRIP-01` (applicability Np 4..4) was recorded PASS; re-judged now it must be NOT_APPLICABLE, while `REQ-CUV-SAFE-01` is judged as recorded |
| `closed_loop_3s4p/RUN-20261103-0001..0014` | the 14 runs of the 3S4P closed-loop suite `SUITE-B-20261103-164352` (job, signals, plant, engine result) | every requirement applies on 3S4P at 25 degC: re-judged, every check must equal the recorded one |
| `closed_loop_3s4p/SUITE-B-20261103-164352/suite_result.json` | the suite result with the recorded checks and the traceability matrix of the 14 runs | the expected checks and the per-requirement traceability |
| `capcheck_k2/B_bad/RUN-20261103-0001` | capability check K2 of 2026-11-03: `SCN-COV-CL-301` on 4S4P with the team copy whose COV trips one tick early (job, signals, plant, engine result, run record; recorded FAIL: CHK-FALSE-TRIP, CHK-TRACE-REFMODEL); added 2026-11-09 | the requested current is judged in time: a level scheduled after the end of the 12 s run must not make `REQ-COV-TRIP-01` NOT_APPLICABLE (review of 2026-11-08), and a discharge level later in the run limits the COV judgement to the charge part before it (the tests edit a temporary copy of `job.json` only) |

Run folders keep their names; the K1 run folders are the `K1-T-*` folders of
`evidence/2026-11-06/capability_check/_capcheck_k1/`, the B_bad folder is
`evidence/2026-11-06/capability_check/_capcheck_k2/B_bad/RUN-20261103-0001/`. Nothing here is edited by hand;
`tests/python/test_applicability.py` checks every file against `MANIFEST.tsv`.
