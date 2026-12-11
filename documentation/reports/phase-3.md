# Phase 3 report: attendance API

Run 2026-12-11 in the cloud build workspace (DEC-21), Python 3.13, FastAPI 0.167.0, httpx 0.29.0. Only real output is quoted below.

## What was built

| Path | Role |
|---|---|
| `python/mock_api/app.py` | `GET /attendance` and `GET /health`, built for one `as_of` (DEC-04) |
| `python/mock_api/serve.py` | Runs the API with uvicorn: `python -m mock_api.serve --as-of <date>` |
| `make api AS_OF=<date>` | The same, through make (default `AS_OF` is the last school day, 2026-06-01) |
| `tests/unit/test_mock_api.py` | The Phase 3 tests |
| `tests/conftest.py` | Generator fixtures shared by the Phase 2 and Phase 3 tests |
| `requirements.txt` | Adds `httpx`, which FastAPI's test client needs |

Behavior settled while building it is recorded in `01-sources.md` § 2.2. The main points: blanks are served as `null`, duplicates keep their store order, and bad parameters get HTTP 422.
The modified-time filters use a binary search on the sorted store, and each filter's result is cached, so paging through 900,000 records doesn't re-filter on every page.

## Tests

| Command | Expected | Actual |
|---|---|---|
| `python -m pytest tests/unit` | All pass | `40 passed in 58.51s` (15 from Phases 1–2, 25 new) |
| `make test-integration` | 4 passed | `4 passed, 41 deselected in 0.39s` |

Each API answer is compared with a brute-force reading of the same store, written in the test without the app's code.

| Test | Proves |
|---|---|
| `test_paging_complete` | Paging the full generated store (909,042 records, 182 pages of 5,000) returns every record once, in order, duplicates included; `total_records` and `total_pages` are right; a page past the end is empty |
| `test_paging_complete_small` (×6 page sizes) | The same on a hand-built store with tied timestamps and a duplicate |
| `test_filters` (×10 cases) | Date filters are inclusive; `modified_since` is exclusive and `modified_until` inclusive, tested on exact timestamps; combinations; a record with no date never matches a date filter |
| `test_filters_real_store` | A combined date and modified window on the generated store |
| `test_filters_reject_bad_parameters` (×5) | page 0, `page_size` 0 or 5,001, and unreadable dates get HTTP 422 |
| `test_as_of` | With `as_of` 2025-10-31: exactly the records modified by then are served, and late facts about earlier days that were modified after it are held back |
| `test_as_of_boundary_and_health` | A record at 23:59:59 on the `as_of` day is served and one at 00:00:00 the next day isn't; an exact datetime `as_of` works; `/health` reports it |

**Checking the tests themselves:** with `modified_since` made inclusive, `test_filters` failed (`3 failed`). With the `as_of` cut-off removed, `test_as_of` failed (`2 failed`). With the code restored, all 25 pass.

**Live server:** `make api AS_OF=2025-10-31`, then:

```
GET /health                      → {"status":"ok","as_of":"2025-10-31T23:59:59.999","records":246016}
GET /attendance?...&page=2&page_size=2 → 200, total_records 246016, total_pages 123008, two records
GET /attendance?page_size=6000   → 422
```

The server was stopped afterwards.

## Mac check, 2026-12-11

On the owner's Mac (Python 3.12.0, `main` at `716c6a4`, requirements reinstalled for httpx):
`make test-unit` → `40 passed, 5 deselected, 1 warning in 28.55s`.

The warning comes from the installed Starlette, not from this repo: `StarletteDeprecationWarning: Using httpx with
starlette.testclient is deprecated; install httpx2 instead`. It didn't appear in the workspace run (FastAPI 0.167.0),
so the Mac resolved a newer Starlette within the `requirements.txt` ranges. Nothing fails. Left as is for now; open
item: pin exact versions so every machine installs the same set.

**Phase 3 is done.**

## What to defend in an interview

1. **Paging needs a total order.** Sorting by `ModifiedAt` alone would let tied records swap between pages. Adding `AttendanceRecordID`, and keeping store order for exact duplicates, means every page boundary falls in the same place on every request.
2. **Exclusive start, inclusive end.** `modified_since` excludes its timestamp and `modified_until` includes it. Back-to-back windows then never overlap and never leave a gap, which is what the Phase 4 watermark relies on.
3. **The cut-off is fixed at start-up.** The API can't show the future, so a full load as of October followed by an incremental load can be compared with one load as of June (Phase 7).
