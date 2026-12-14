"""Banking Transfer REST API backed by Microsoft SQL Server."""
from contextlib import asynccontextmanager
from decimal import Decimal
from typing import Optional
from uuid import UUID, uuid4

import pyodbc
from fastapi import FastAPI, HTTPException, Request, Response, status
from pydantic import BaseModel, Field

from app.db import DatabaseUnavailable, close_database, get_metrics, open_database, run_transaction


@asynccontextmanager
async def lifespan(_: FastAPI):
    open_database()
    try:
        yield
    finally:
        close_database()


app = FastAPI(
    title="Banking Transfer System (Microsoft SQL Server)",
    version="2.0.0",
    lifespan=lifespan,
)


@app.exception_handler(DatabaseUnavailable)
def database_unavailable(_: Request, __: DatabaseUnavailable):
    from fastapi.responses import JSONResponse

    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={"detail": "SQL Server is temporarily unavailable. Retry with the same idempotency key."},
    )


class CreateAccountRequest(BaseModel):
    account_id: Optional[UUID] = None
    owner_name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=200)
    initial_balance: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0.00"), max_digits=18, decimal_places=2)
    currency: str = Field(default="EGP", min_length=3, max_length=3)


class DepositRequest(BaseModel):
    idempotency_key: UUID
    amount: Decimal = Field(gt=Decimal("0.00"), max_digits=18, decimal_places=2)


class TransferRequest(BaseModel):
    idempotency_key: UUID
    from_account_id: UUID
    to_account_id: UUID
    amount: Decimal = Field(gt=Decimal("0.00"), max_digits=18, decimal_places=2)


def _uuid_text(value) -> str:
    return str(value)


def _money(value) -> str:
    return format(Decimal(value), ".2f")


def _account_dict(row) -> dict:
    return {
        "account_id": _uuid_text(row[0]),
        "owner_name": row[1],
        "email": row[2],
        "balance": _money(row[3]),
        "currency": row[4],
        "status": row[5],
        "created_at": row[6].isoformat(),
    }


def _transfer_dict(row, replay: bool = False) -> dict:
    return {
        "transfer_id": _uuid_text(row[0]),
        "idempotency_key": _uuid_text(row[1]),
        "from_account_id": _uuid_text(row[2]),
        "to_account_id": _uuid_text(row[3]),
        "amount": _money(row[4]),
        "currency": row[5],
        "status": row[6],
        "created_at": row[7].isoformat(),
        "idempotent_replay": replay,
    }


def _is_unique_violation(exc: pyodbc.Error) -> bool:
    text = " ".join(str(arg) for arg in exc.args)
    return "2601" in text or "2627" in text


@app.get("/health")
def health():
    def _query(cursor):
        return cursor.execute(
            "SELECT @@SERVERNAME, DB_NAME(), CONVERT(nvarchar(128), SERVERPROPERTY('ProductVersion'))"
        ).fetchone()

    row = run_transaction(_query)
    return {"status": "ok", "server": row[0], "database": row[1], "version": row[2]}


@app.get("/metrics")
def metrics():
    return {"database": "Microsoft SQL Server", "app_metrics": get_metrics()}


@app.post("/accounts", status_code=status.HTTP_201_CREATED)
def create_account(req: CreateAccountRequest, response: Response):
    account_id = req.account_id or uuid4()
    currency = req.currency.upper()

    def _op(cursor):
        if req.account_id:
            existing = cursor.execute(
                "SELECT AccountId, OwnerName, Email, Balance, Currency, Status, CreatedAt "
                "FROM dbo.Accounts WITH (UPDLOCK, HOLDLOCK) WHERE AccountId = ?",
                (str(account_id),),
            ).fetchone()
            if existing:
                return existing, True

        cursor.execute(
            "INSERT INTO dbo.Accounts (AccountId, OwnerName, Email, Balance, Currency) VALUES (?, ?, ?, ?, ?)",
            (str(account_id), req.owner_name, req.email, req.initial_balance, currency),
        )
        row = cursor.execute(
            "SELECT AccountId, OwnerName, Email, Balance, Currency, Status, CreatedAt "
            "FROM dbo.Accounts WHERE AccountId = ?",
            (str(account_id),),
        ).fetchone()
        return row, False

    try:
        row, replay = run_transaction(_op)
    except pyodbc.Error as exc:
        if _is_unique_violation(exc):
            raise HTTPException(status_code=409, detail="An account with this email or account ID already exists.") from exc
        raise

    if replay:
        if (row[1], row[2], row[4]) != (req.owner_name, req.email, currency):
            raise HTTPException(status_code=409, detail="account_id already exists with different account data.")
        response.status_code = status.HTTP_200_OK
    result = _account_dict(row)
    result["idempotent_replay"] = replay
    return result


@app.get("/accounts")
def list_accounts():
    rows = run_transaction(
        lambda cursor: cursor.execute(
            "SELECT TOP (100) AccountId, OwnerName, Email, Balance, Currency, Status, CreatedAt "
            "FROM dbo.Accounts ORDER BY CreatedAt DESC"
        ).fetchall()
    )
    return [_account_dict(row) for row in rows]


@app.get("/accounts/{account_id}")
def get_account(account_id: UUID):
    def _query(cursor):
        account = cursor.execute(
            "SELECT AccountId, OwnerName, Email, Balance, Currency, Status, CreatedAt, UpdatedAt "
            "FROM dbo.Accounts WHERE AccountId = ?",
            (str(account_id),),
        ).fetchone()
        if not account:
            return None, []
        ledger = cursor.execute(
            "SELECT TOP (25) EntryId, TransferId, DepositId, EntryType, Amount, BalanceAfter, CreatedAt "
            "FROM dbo.LedgerEntries WHERE AccountId = ? ORDER BY CreatedAt DESC, EntryId DESC",
            (str(account_id),),
        ).fetchall()
        return account, ledger

    account, entries = run_transaction(_query)
    if not account:
        raise HTTPException(status_code=404, detail="Account not found.")
    result = _account_dict(account[:7])
    result["updated_at"] = account[7].isoformat()
    result["recent_ledger"] = [
        {
            "entry_id": row[0],
            "transfer_id": _uuid_text(row[1]) if row[1] else None,
            "deposit_id": _uuid_text(row[2]) if row[2] else None,
            "entry_type": row[3],
            "amount": _money(row[4]),
            "balance_after": _money(row[5]),
            "created_at": row[6].isoformat(),
        }
        for row in entries
    ]
    return result


@app.post("/accounts/{account_id}/deposit", status_code=status.HTTP_201_CREATED)
def deposit(account_id: UUID, req: DepositRequest, response: Response):
    def _op(cursor):
        existing = cursor.execute(
            "SELECT DepositId, AccountId, Amount, CreatedAt FROM dbo.Deposits WITH (UPDLOCK, HOLDLOCK) "
            "WHERE IdempotencyKey = ?",
            (str(req.idempotency_key),),
        ).fetchone()
        if existing:
            if _uuid_text(existing[1]).lower() != str(account_id).lower() or Decimal(existing[2]) != req.amount:
                raise HTTPException(status_code=409, detail="idempotency_key was already used with different deposit data.")
            balance = cursor.execute("SELECT Balance FROM dbo.Accounts WHERE AccountId = ?", (str(account_id),)).fetchone()
            if not balance:
                raise HTTPException(status_code=404, detail="Account not found.")
            return existing, balance[0], True

        account = cursor.execute(
            "SELECT Balance, Status FROM dbo.Accounts WITH (UPDLOCK, HOLDLOCK) WHERE AccountId = ?",
            (str(account_id),),
        ).fetchone()
        if not account:
            raise HTTPException(status_code=404, detail="Account not found.")
        if account[1] != "ACTIVE":
            raise HTTPException(status_code=400, detail="Account is not ACTIVE.")

        cursor.execute(
            "UPDATE dbo.Accounts SET Balance = Balance + ?, UpdatedAt = SYSUTCDATETIME() WHERE AccountId = ?",
            (req.amount, str(account_id)),
        )
        cursor.execute(
            "INSERT INTO dbo.Deposits (IdempotencyKey, AccountId, Amount) VALUES (?, ?, ?)",
            (str(req.idempotency_key), str(account_id), req.amount),
        )
        deposit_row = cursor.execute(
            "SELECT DepositId, AccountId, Amount, CreatedAt FROM dbo.Deposits WHERE IdempotencyKey = ?",
            (str(req.idempotency_key),),
        ).fetchone()
        new_balance = cursor.execute("SELECT Balance FROM dbo.Accounts WHERE AccountId = ?", (str(account_id),)).fetchone()[0]
        cursor.execute(
            "INSERT INTO dbo.LedgerEntries (DepositId, AccountId, EntryType, Amount, BalanceAfter) "
            "VALUES (?, ?, 'DEPOSIT', ?, ?)",
            (str(deposit_row[0]), str(account_id), req.amount, new_balance),
        )
        return deposit_row, new_balance, False

    try:
        row, balance, replay = run_transaction(_op)
    except pyodbc.Error as exc:
        if _is_unique_violation(exc):
            raise HTTPException(status_code=409, detail="Deposit request conflicted with an existing idempotency key.") from exc
        raise
    if replay:
        response.status_code = status.HTTP_200_OK
    return {
        "deposit_id": _uuid_text(row[0]),
        "account_id": _uuid_text(row[1]),
        "amount": _money(row[2]),
        "new_balance": _money(balance),
        "created_at": row[3].isoformat(),
        "idempotent_replay": replay,
    }


@app.post("/transfers", status_code=status.HTTP_201_CREATED)
def create_transfer(req: TransferRequest, response: Response):
    if req.from_account_id == req.to_account_id:
        raise HTTPException(status_code=400, detail="Source and destination accounts must be different.")

    def _op(cursor):
        existing = cursor.execute(
            "SELECT TransferId, IdempotencyKey, FromAccountId, ToAccountId, Amount, Currency, Status, CreatedAt "
            "FROM dbo.Transfers WITH (UPDLOCK, HOLDLOCK) WHERE IdempotencyKey = ?",
            (str(req.idempotency_key),),
        ).fetchone()
        if existing:
            expected = (str(req.from_account_id).lower(), str(req.to_account_id).lower(), req.amount)
            actual = (str(existing[2]).lower(), str(existing[3]).lower(), Decimal(existing[4]))
            if actual != expected:
                raise HTTPException(status_code=409, detail="idempotency_key was already used with different transfer data.")
            return existing, True

        locked_accounts = {}
        for identifier in sorted((req.from_account_id, req.to_account_id), key=lambda value: value.int):
            row = cursor.execute(
                "SELECT AccountId, Balance, Currency, Status FROM dbo.Accounts WITH (UPDLOCK, HOLDLOCK) WHERE AccountId = ?",
                (str(identifier),),
            ).fetchone()
            if row:
                locked_accounts[str(row[0]).lower()] = row

        source = locked_accounts.get(str(req.from_account_id).lower())
        destination = locked_accounts.get(str(req.to_account_id).lower())
        if not source or not destination:
            raise HTTPException(status_code=404, detail="One or both accounts were not found.")
        if source[3] != "ACTIVE" or destination[3] != "ACTIVE":
            raise HTTPException(status_code=400, detail="Both accounts must be ACTIVE.")
        if source[2] != destination[2]:
            raise HTTPException(status_code=400, detail="Currency mismatch between accounts.")
        if Decimal(source[1]) < req.amount:
            raise HTTPException(status_code=400, detail="Insufficient funds.")

        source_after = cursor.execute(
            "UPDATE dbo.Accounts SET Balance = Balance - ?, UpdatedAt = SYSUTCDATETIME() "
            "OUTPUT INSERTED.Balance WHERE AccountId = ? AND Balance >= ?",
            (req.amount, str(req.from_account_id), req.amount),
        ).fetchone()
        if not source_after:
            raise HTTPException(status_code=400, detail="Insufficient funds.")
        destination_after = cursor.execute(
            "UPDATE dbo.Accounts SET Balance = Balance + ?, UpdatedAt = SYSUTCDATETIME() "
            "OUTPUT INSERTED.Balance WHERE AccountId = ?",
            (req.amount, str(req.to_account_id)),
        ).fetchone()

        transfer_id = uuid4()
        cursor.execute(
            "INSERT INTO dbo.Transfers (TransferId, IdempotencyKey, FromAccountId, ToAccountId, Amount, Currency, Status) "
            "VALUES (?, ?, ?, ?, ?, ?, 'COMPLETED')",
            (str(transfer_id), str(req.idempotency_key), str(req.from_account_id), str(req.to_account_id), req.amount, source[2]),
        )
        cursor.execute(
            "INSERT INTO dbo.LedgerEntries (TransferId, AccountId, EntryType, Amount, BalanceAfter) "
            "VALUES (?, ?, 'DEBIT', ?, ?), (?, ?, 'CREDIT', ?, ?)",
            (str(transfer_id), str(req.from_account_id), req.amount, source_after[0],
             str(transfer_id), str(req.to_account_id), req.amount, destination_after[0]),
        )
        created = cursor.execute(
            "SELECT TransferId, IdempotencyKey, FromAccountId, ToAccountId, Amount, Currency, Status, CreatedAt "
            "FROM dbo.Transfers WHERE TransferId = ?",
            (str(transfer_id),),
        ).fetchone()
        return created, False

    try:
        row, replay = run_transaction(_op)
    except pyodbc.Error as exc:
        if _is_unique_violation(exc):
            raise HTTPException(status_code=409, detail="Transfer request conflicted with an existing idempotency key.") from exc
        raise
    if replay:
        response.status_code = status.HTTP_200_OK
    return _transfer_dict(row, replay)


@app.get("/transfers/{transfer_id}")
def get_transfer(transfer_id: UUID):
    row = run_transaction(
        lambda cursor: cursor.execute(
            "SELECT TransferId, IdempotencyKey, FromAccountId, ToAccountId, Amount, Currency, Status, CreatedAt "
            "FROM dbo.Transfers WHERE TransferId = ?",
            (str(transfer_id),),
        ).fetchone()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Transfer not found.")
    return _transfer_dict(row)
