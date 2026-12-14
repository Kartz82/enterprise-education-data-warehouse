# Mac checklist: Phase 7 (Definition of done #1)

The one command that rebuilds everything and loads a full batch, run on the Mac (DEC-21).

```bash
cd ~/Desktop/Projects/enterprise-education-data-warehouse
source .venv/bin/activate
export PATH="/Applications/Docker.app/Contents/Resources/bin:$PATH"
git pull
pip install -q -r requirements.txt
make rebuild
```

Expected, at the end:

```
Reconciliation: Assessment Pass, Attendance Pass, Course Pass, School Pass, Student Pass, Teacher Pass
Defect manifest: 12189 planted rows expected in quarantine, 12189 found, 0 mismatches
Rebuild succeeded in … s (batch 1)
```

In the workspace it takes about 105 s; under Rosetta, expect it to be slower. `make rebuild` drops and recreates `EduDW`: it's the "start over" command (DEC-26).

Optional, the full test suite (about 7 minutes in the workspace; it creates its own `EduDW_IT_*` databases and leaves `EduDW` alone):

```bash
make test
```

Expected: `40 passed, 27 deselected` (unit) and `26 passed, 41 deselected` (integration; the 40 unit tests and the Mac smoke test are deselected there), about 7 minutes.

Send back the last ten lines of `make rebuild` (and the two `passed` lines if you ran `make test`).
