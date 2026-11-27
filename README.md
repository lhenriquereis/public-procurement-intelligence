# Public Procurement Intelligence

A B2G commercial intelligence prototype using the Brazilian National Public Procurement Portal (PNCP). It retrieves real public procurement notices, stores a local SQLite snapshot and provides a Streamlit dashboard for commercial qualification.

## Architecture

PNCP REST API → paginated Python ingestion → normalized records → SQLite → filtering and opportunity scoring → CRM-oriented CSV / Excel.

## Quick start (Windows PowerShell)

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe -m src.collect --start 2026-11-18 --end 2026-11-24 --state RJ
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1 --browser.gatherUsageStats false
```

The CLI reports each page before the request and after processing, with unique record counts, page progress and elapsed time. Connection/read timeouts are 10/60 seconds per request; a failed or interrupted collection does not save a partial query. Change dates and state using CLI flags. Default modality: electronic auction (6). Pages contain 10 records. The collector refuses incomplete or inconsistent pagination; narrow the query or set `--max-pages` (maximum 200). Only a successful complete query replaces the local snapshot. No API key or paid AI is required.

## Data source

- [PNCP official portal](https://www.gov.br/pncp/pt-br)
- [Consultation API documentation](https://pncp.gov.br/api/consulta/swagger-ui/index.html)
- Endpoint: `/api/consulta/v1/contratacoes/publicacao`

## Commercial qualification

The dashboard identifies open candidates using the published status (ID 1) and opening/closing dates; these are provisional and require checking the official notice. Keyword matching is accent-insensitive and based on the procurement description. Scoring: up to 50 points for keyword fit, 30 for known estimated value, and 20 for remaining time. With no keywords, all date/status-qualified candidates are eligible, but the score is at most 50. The score is a heuristic, not a probability of winning. CSV and XLSX exports include only eligible filtered candidates; CSV is a staging file for CRM import, not a direct integration. XLSX preserves text IDs and CNPJs, numeric amounts, filters and frozen headers. Both exports flatten multiline descriptions; XLSX limits individual text cells to Excel’s 32,767-character capacity. Source descriptions remain unchanged in SQLite. The dashboard abbreviates the known estimated total (K/M/B/T) and shows the full value in the metric tooltip.

## Data quality and limitations

- Unique PNCP control number; monetary estimates stored in integer cents.
- Zero, negative and missing estimates are treated as unknown, not as free purchases.
- UTF-8 decoding; data freshness is visible in the dashboard.
- Dates without timezone are interpreted as São Paulo local time; verify individual notice timezone.
- Snapshot covers one query and one modality, not the whole Brazilian market; changes during pagination may require a retry.
- The total estimated value is not actual spending, revenue or addressable market size.
- No company-private information is required. Local databases and exports are excluded from Git.
- Tests use synthetic API responses, not live calls. The UI and live collection must be validated separately.
