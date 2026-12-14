# Banking Transfer System — Microsoft SQL Server

A separate SQL Server edition of the banking transfer REST API. This version uses Microsoft SQL Server Express locally, FastAPI, and `pyodbc`; it does not depend on CockroachDB, HAProxy, or PostgreSQL.

## Requirements

- Microsoft SQL Server Express with an instance such as `SQLEXPRESS`
- SQL Server command line utility `sqlcmd`
- Python 3.10 or later
- A Microsoft ODBC Driver for SQL Server (the application prefers Driver 18, then Driver 17)

## 1. Create the database

From the project root in PowerShell, run the scripts in order:

```powershell
sqlcmd -S ".\SQLEXPRESS" -E -i .\database\01_create_database.sql
sqlcmd -S ".\SQLEXPRESS" -E -i .\database\02_schema.sql
sqlcmd -S ".\SQLEXPRESS" -E -i .\database\03_seed.sql
```

This creates `BankingTransferSqlServer`, the accounts/transfers/deposits/ledger tables, indexes, and five sample accounts. The SQL scripts have not been executed automatically by this project setup.

## 2. Install the API dependencies

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r .\app\requirements.txt
```

## 3. Configure and run

The default connection uses Windows Authentication with `.\SQLEXPRESS` and database `BankingTransferSqlServer`. To change those values, set environment variables in the same PowerShell window:

```powershell
$env:SQLSERVER_SERVER = ".\SQLEXPRESS"
$env:SQLSERVER_DATABASE = "BankingTransferSqlServer"
uvicorn app.api:app --host 127.0.0.1 --port 8000
```

The API selects an installed Microsoft SQL Server ODBC Driver 18 or 17 automatically. You can set `SQLSERVER_DRIVER` or provide a full `SQLSERVER_CONNECTION_STRING` to override it. The default connection string is intended for local development; use verified TLS and appropriate authentication for a remote database.

- API documentation: `http://127.0.0.1:8000/docs`
- Health: `http://127.0.0.1:8000/health`
- App/database retry counters: `http://127.0.0.1:8000/metrics`

## API endpoints

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` | SQL Server connection and version |
| `GET` | `/metrics` | Retry and failure counters |
| `POST` | `/accounts` | Create an account |
| `GET` | `/accounts` | List up to 100 accounts |
| `GET` | `/accounts/{account_id}` | Account and recent ledger entries |
| `POST` | `/accounts/{account_id}/deposit` | Idempotent deposit |
| `POST` | `/transfers` | Atomic idempotent transfer |
| `GET` | `/transfers/{transfer_id}` | Transfer details |

Transfer and deposit requests require a client-generated `idempotency_key` UUID. A retry after a timeout must reuse the same key. Monetary response fields are decimal strings (for example, `"125.50"`) to avoid floating-point rounding.

## Transaction behavior

The API uses SQL Server `SERIALIZABLE` transactions. Transfer code locks account rows in a consistent ID order and commits the debit, credit, transfer record, and two ledger rows together. It retries bounded deadlock and transient connection errors. SQL Server doesn't return CockroachDB's `40001` retry signal, and this version does not claim distributed node failover or multi-node utilization.

## Project status

The SQL schema, seed script, FastAPI API, and documentation are included. The API has not yet been run against the local SQL Server instance in this environment. This is a single-instance SQL Server version and is separate from the CockroachDB course project.


