# Mac checklist: Phase 1 (SQL Server under Rosetta)

Run this on the Mac once Phase 1 has passed in the build workspace. It proves the container works on Apple Silicon with macOS 26 (A-04). About 20 minutes the first time.

## 1. One-time setup

1. Docker Desktop › Settings › General: turn on **Use Rosetta for x86_64/amd64 emulation on Apple Silicon**. Apply and restart.
2. Install the ODBC driver and command-line tools:
   ```bash
   brew tap microsoft/mssql-release https://github.com/Microsoft/homebrew-mssql-release
   HOMEBREW_ACCEPT_EULA=Y brew install msodbcsql18 mssql-tools18
   ```
3. Get the repo. In the existing folder (your private brief in `documentation/private/` is untouched, because git ignores it):
   ```bash
   cd ~/Desktop/Projects/enterprise-education-data-warehouse
   git init -b main
   git remote add origin https://github.com/Kartz82/enterprise-education-data-warehouse.git
   git fetch origin
   git checkout -f -B main origin/main
   ```
4. Python environment:
   ```bash
   python3 -m venv .venv && source .venv/bin/activate
   pip install -r requirements.txt
   ```
5. Secrets: `cp .env.example .env`, then open `.env` and fill in `MSSQL_SA_PASSWORD` and `ETL_LOGIN_PASSWORD` (8+ characters, 3 of: upper case, lower case, digits, symbols). Don't paste them into chat.

## 2. The test

In every new terminal, first run `source .venv/bin/activate` (the Makefile calls plain `python3`), and make sure
`/Applications/Docker.app/Contents/Resources/bin` is on your `PATH` so `docker compose` is found.

```bash
make up                 # expect: Container edw-sqlserver  Healthy
make deploy             # expect: "Deployed 3 scripts" (the count grows in later phases)
make smoke              # expect: 1 passed
make test-integration   # expect: 4 passed
```

Send me the output of the last two commands, or a screenshot.

## 3. If the container won't start or the smoke test fails

1. `docker logs edw-sqlserver | tail -40` and send me the output.
2. Fallback: install OrbStack (free for personal use), quit Docker Desktop, run `orb config set rosetta true`, then repeat section 2. The same `docker compose` commands work under OrbStack.
3. If OrbStack fails too, stop and tell me. The next options need a decision from you.
