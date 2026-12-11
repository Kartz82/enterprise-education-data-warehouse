"""Phase 3 tests for the attendance API (04-test-plan.md § 2).

Every answer is compared with a brute-force reading of the same store, written here without the
app's code: filter on the stated rules, then sort by ModifiedAt and AttendanceRecordID.
"""
import csv
import math
from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient

from mock_api.app import FIELDS, MAX_PAGE_SIZE, create_app

LAST_DAY = "2026-06-01"

# A small store with the edge cases: equal timestamps, a planted duplicate, a blank date,
# late records, and records either side of an as_of boundary.
SMALL = [
    ["A0000001", "S000001", "SCH01", "2025-10-01", "Present", "2025-10-01T08:00:00"],
    ["A0000002", "S000002", "SCH01", "2025-10-01", "Absent", "2025-10-01T08:00:00"],
    ["A0000002", "S000002", "SCH01", "2025-10-01", "Absent", "2025-10-01T08:00:00"],  # DUPLICATE
    ["A0000003", "S000003", "SCH02", "", "Tardy", "2025-10-01T09:30:00"],             # no date
    ["A0000004", "S000001", "SCH01", "2025-10-02", "Q", "2025-10-02T10:00:00"],
    ["A0000005", "S000004", "SCH02", "2025-10-02", "Present", "2025-10-15T12:00:00"],  # late
    ["A0000006", "S000001", "SCH01", "2025-10-03", "Excused", "2025-10-31T23:59:59"],  # on the boundary
    ["A0000007", "S000002", "SCH01", "2025-10-30", "Present", "2025-11-01T00:00:00"],  # just after it
    ["A0000008", "S000005", "SCH03", "2025-10-03", "Present", "2025-10-03T07:15:00"],
]


@pytest.fixture(scope="module")
def small_store(tmp_path_factory):
    path = tmp_path_factory.mktemp("api") / "attendance.csv"
    with path.open("w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(FIELDS)
        w.writerows(SMALL)
    return path


def _read(path):
    with path.open(newline="") as f:
        return list(csv.reader(f))[1:]


def expected(rows, as_of, date_from=None, date_to=None, modified_since=None, modified_until=None):
    """Brute force: the rules of 01-sources.md § 2.2, one record at a time."""
    limit = as_of if "T" in as_of else as_of + "T23:59:59.999"
    out = []
    for r in rows:
        m = datetime.fromisoformat(r[5])
        if m > datetime.fromisoformat(limit):
            continue
        if modified_since and m <= datetime.fromisoformat(modified_since):
            continue
        if modified_until and m > datetime.fromisoformat(modified_until):
            continue
        if (date_from or date_to) and not r[3]:
            continue
        if date_from and date.fromisoformat(r[3]) < date.fromisoformat(date_from):
            continue
        if date_to and date.fromisoformat(r[3]) > date.fromisoformat(date_to):
            continue
        out.append(r)
    out.sort(key=lambda r: (datetime.fromisoformat(r[5]), r[0]))  # stable, like the store
    return [{k: (v or None) for k, v in zip(FIELDS, r)} for r in out]


def fetch_all(client, page_size=MAX_PAGE_SIZE, **params):
    first = client.get("/attendance", params={**params, "page": 1, "page_size": page_size}).json()
    records = list(first["records"])
    for page in range(2, first["total_pages"] + 1):
        body = client.get("/attendance", params={**params, "page": page, "page_size": page_size}).json()
        assert (body["page"], body["total_records"]) == (page, first["total_records"])
        records.extend(body["records"])
    return first, records


@pytest.fixture(scope="module")
def full_client(dirty):
    root, _ = dirty
    return TestClient(create_app(root / "api" / "attendance.csv", LAST_DAY))


# ---------------------------------------------------------------- test_paging_complete

def test_paging_complete(dirty, full_client):
    rows = _read(dirty[0] / "api" / "attendance.csv")
    want = expected(rows, LAST_DAY)
    first, got = fetch_all(full_client)
    assert first["total_records"] == len(want) == len(got) == len(rows)
    assert first["total_pages"] == math.ceil(len(want) / MAX_PAGE_SIZE)
    assert got == want  # every record once, in order, duplicates included
    past = full_client.get("/attendance", params={"page": first["total_pages"] + 1, "page_size": MAX_PAGE_SIZE})
    assert past.json()["records"] == [] and past.json()["total_records"] == len(want)


@pytest.mark.parametrize("page_size", [1, 2, 3, 4, 9, 10])
def test_paging_complete_small(small_store, page_size):
    client = TestClient(create_app(small_store, LAST_DAY))
    first, got = fetch_all(client, page_size=page_size)
    want = expected(SMALL, LAST_DAY)
    assert (first["total_records"], first["total_pages"]) == (len(want), math.ceil(len(want) / page_size))
    assert got == want
    assert [r["AttendanceRecordID"] for r in got].count("A0000002") == 2


# ---------------------------------------------------------------- test_filters

FILTER_CASES = [
    {},
    {"date_from": "2025-10-02"},
    {"date_to": "2025-10-01"},
    {"date_from": "2025-10-02", "date_to": "2025-10-03"},
    {"modified_since": "2025-10-01T08:00:00"},                 # exclusive: drops both 08:00 records
    {"modified_until": "2025-10-01T08:00:00"},                 # inclusive: keeps them
    {"modified_since": "2025-10-01T09:30:00", "modified_until": "2025-10-15T12:00:00"},
    {"modified_since": "1900-01-01", "modified_until": "2025-10-31T23:59:59.999"},
    {"date_from": "2025-10-02", "modified_since": "2025-10-02T10:00:00"},
    {"date_from": "2026-01-01"},                               # nothing matches
]


@pytest.mark.parametrize("params", FILTER_CASES, ids=lambda p: ",".join(p) or "none")
def test_filters(small_store, params):
    client = TestClient(create_app(small_store, LAST_DAY))
    first, got = fetch_all(client, page_size=2, **params)
    want = expected(SMALL, LAST_DAY, **params)
    assert first["total_records"] == len(want)
    assert got == want


def test_filters_real_store(dirty, full_client):
    rows = _read(dirty[0] / "api" / "attendance.csv")
    params = {"date_from": "2025-11-03", "date_to": "2025-11-07",
              "modified_since": "2025-11-03T12:00:00", "modified_until": "2025-11-20T23:59:59.999"}
    want = expected(rows, LAST_DAY, **params)
    first, got = fetch_all(full_client, page_size=1000, **params)
    assert first["total_records"] == len(want) > 0
    assert got == want


@pytest.mark.parametrize("params", [{"page": 0}, {"page_size": 0}, {"page_size": MAX_PAGE_SIZE + 1},
                                    {"date_from": "2025-13-01"}, {"modified_since": "yesterday"}])
def test_filters_reject_bad_parameters(small_store, params):
    client = TestClient(create_app(small_store, LAST_DAY))
    assert client.get("/attendance", params=params).status_code == 422


# ---------------------------------------------------------------- test_as_of

def test_as_of(dirty):
    root, result = dirty
    as_of = "2025-10-31"
    rows = _read(root / "api" / "attendance.csv")
    client = TestClient(create_app(root / "api" / "attendance.csv", as_of))
    first, got = fetch_all(client, modified_until="2099-12-31T00:00:00")
    assert got == expected(rows, as_of)
    assert max(datetime.fromisoformat(r["ModifiedAt"]) for r in got) <= datetime(2025, 10, 31, 23, 59, 59, 999000)

    # Late facts about days up to as_of but modified after it are held back until a later as_of.
    served = {r["AttendanceRecordID"] for r in got}
    held = [e for e in result.manifest["defects"] if e["defect_code"] == "LATE_ARRIVING_FACT"
            and e["record_key"]["AttendanceDate"] <= as_of < e["detail"]["ModifiedAt"][:10]]
    assert held
    held_ids = {rows[e["row"] - 2][0] for e in held}  # row 1 is the header
    assert not held_ids & served


def test_as_of_boundary_and_health(small_store):
    client = TestClient(create_app(small_store, "2025-10-31"))
    ids = [r["AttendanceRecordID"] for r in fetch_all(client)[1]]
    assert "A0000006" in ids and "A0000007" not in ids
    assert client.get("/health").json() == {"status": "ok", "as_of": "2025-10-31T23:59:59.999", "records": 8}

    exact = TestClient(create_app(small_store, "2025-10-15T12:00:00"))
    ids = [r["AttendanceRecordID"] for r in fetch_all(exact)[1]]
    assert "A0000005" in ids and "A0000006" not in ids
