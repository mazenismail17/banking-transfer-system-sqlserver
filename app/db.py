"""SQL Server connection and transaction helpers."""
from __future__ import annotations

import os
import random
import threading
import time
from typing import Callable, TypeVar

import pyodbc

T = TypeVar("T")


class DatabaseUnavailable(Exception):
    """A transient database problem remained after bounded retries."""


_metrics_lock = threading.Lock()
_metrics = {
    "total_transactions": 0,
    "deadlock_retries": 0,
    "connection_retries": 0,
    "failed_transactions": 0,
}


def _connection_string() -> str:
    override = os.getenv("SQLSERVER_CONNECTION_STRING")
    if override:
        return override

    server = os.getenv("SQLSERVER_SERVER", r".\SQLEXPRESS")
    database = os.getenv("SQLSERVER_DATABASE", "BankingTransferSqlServer")
    configured_driver = os.getenv("SQLSERVER_DRIVER")
    installed_drivers = pyodbc.drivers()
    driver = configured_driver or next(
        (name for name in ("ODBC Driver 18 for SQL Server", "ODBC Driver 17 for SQL Server") if name in installed_drivers),
        "ODBC Driver 17 for SQL Server",
    )

    parts = [f"DRIVER={{{driver}}}", f"SERVER={server}", f"DATABASE={database}"]
    username = os.getenv("SQLSERVER_USER")
    password = os.getenv("SQLSERVER_PASSWORD")
    if username:
        parts.extend((f"UID={username}", f"PWD={password or ''}"))
    else:
        parts.append("Trusted_Connection=yes")

    # This default is for a local development instance. Use a verified TLS
    # connection string when connecting to a server outside this machine.
    parts.extend(("Encrypt=no", "TrustServerCertificate=yes"))
    return ";".join(parts) + ";"


def connect():
    return pyodbc.connect(_connection_string(), timeout=5, autocommit=False)


def open_database() -> None:
    connection = connect()
    try:
        connection.cursor().execute("SELECT 1").fetchone()
    finally:
        connection.close()


def close_database() -> None:
    # pyodbc owns connection pooling; each transaction closes its own handle.
    return None


def get_metrics() -> dict[str, int]:
    with _metrics_lock:
        return dict(_metrics)


def _classify_retry(exc: pyodbc.Error) -> str | None:
    text = " ".join(str(arg) for arg in exc.args).upper()
    if "1205" in text or "40001" in text:
        return "deadlock"
    if any(code in text for code in ("08S01", "08001", "08003", "08004", "08007", "HYT00", "HYT01")):
        return "connection"
    return None


def run_transaction(fn: Callable[[pyodbc.Cursor], T], max_retries: int = 5) -> T:
    """Run one serializable transaction, retrying SQL Server deadlocks and transient disconnects."""
    with _metrics_lock:
        _metrics["total_transactions"] += 1

    attempt = 0
    while True:
        connection = None
        try:
            connection = connect()
            cursor = connection.cursor()
            connection.timeout = 30
            cursor.execute("SET XACT_ABORT ON; SET TRANSACTION ISOLATION LEVEL SERIALIZABLE;")
            result = fn(cursor)
            connection.commit()
            return result
        except pyodbc.Error as exc:
            if connection is not None:
                try:
                    connection.rollback()
                except pyodbc.Error:
                    pass
            retry_kind = _classify_retry(exc)
            if retry_kind is None:
                raise
            attempt += 1
            with _metrics_lock:
                _metrics["deadlock_retries" if retry_kind == "deadlock" else "connection_retries"] += 1
                if attempt > max_retries:
                    _metrics["failed_transactions"] += 1
            if attempt > max_retries:
                raise DatabaseUnavailable("SQL Server could not complete the transaction after retries.") from exc
            time.sleep(random.uniform(0, min(2.0, 0.05 * (2 ** attempt))))
        except Exception:
            if connection is not None:
                try:
                    connection.rollback()
                except pyodbc.Error:
                    pass
            raise
        finally:
            if connection is not None:
                connection.close()
