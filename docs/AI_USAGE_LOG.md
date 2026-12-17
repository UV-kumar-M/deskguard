# AI Usage Log

## 2026-12-18 — Phase 4 offline evaluations and security gates

- Used Copilot assistance to add deterministic evaluation datasets and runner, API security
  and integration tests, and Microsoft Edge Playwright specifications.
- Corrected direct prompt-injection handling to refuse before tool planning and record only
  a content-free denial audit event. Corrected the evaluation database to use a temporary
  file-backed SQLite database after exercising FastMCP's worker-thread execution.
- Verified all 93 backend tests (87.24% branch coverage), Ruff, Bandit, offline evals (RAG
  100%, agent 100%, defended ASR 0%, 3.015 seconds), frontend lint/build, and Playwright
  test discovery.
- `pip_audit` ran but reported known vulnerabilities in installed `chromadb` and `orjson`;
  advisory data provided no fix versions. No package upgrade was attempted because no safe
  fixed version was identified.
- Playwright browser execution was not run against the already-listening local services to
  avoid modifying their database or invoking an environment whose offline/provider settings
  could not be verified. The suite is configured for Edge and its six tests were discovered.
- No `.env` files or credentials were read or modified; no database schema or domain-table
  changes were made.
