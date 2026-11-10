# Schema test fixtures

Small hand-written files for `tests/python/test_schema_v11.py` and `tests/python/test_loader_v11.py`.
They are test data, not requirement sets or safety concepts of the platform; every value is illustrative.

| file | what it is |
|---|---|
| `reqset_v11_features.yaml` | a requirement set that uses every key schema 1.1 adds: `reqset.derived_from`, `reqset.safety_concept`, `max_exclusive` ranges (half-open temperature regions of OCC and OCD), `reaction_budget`, `copied_from`, `mission` |
| `concept_fixture.schema.json` | a small closed schema of the safety-concept shape (header, goals, approvals), used to test `bms_core.requirements.load_concept_document` independently of the real concept schema |
| `concept_minimal.yaml` | a minimal document that the fixture schema accepts (dates quoted) |

The tests derive every invalid variant from these files in a temporary folder, so the files here stay valid.

`concept_fixture.schema.json` and `concept_minimal.yaml` do not have the shape of the platform's safety concept (for
example, their approvals list is at the top level; the real concept keeps it in `safety_concept.approvals`). A
fixture with the real shape starts from `requirements/safety/SC-M50T-3S4P-V0.yaml` (with the approval entries the team
lead confirmed on 2026-11-09) or from `tests/fixtures/safety/approvals_pending/` (the same concept with no entries)
and is validated with `requirements/schema/safety_concept.schema.json`.
