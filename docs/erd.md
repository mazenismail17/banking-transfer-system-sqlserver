# Banking Transfer System ERD — Microsoft SQL Server edition

```mermaid
erDiagram
    ACCOUNTS ||--o{ TRANSFERS : sends
    ACCOUNTS ||--o{ TRANSFERS : receives
    ACCOUNTS ||--o{ DEPOSITS : receives
    ACCOUNTS ||--o{ LEDGER_ENTRIES : has
    TRANSFERS ||--o{ LEDGER_ENTRIES : records
    DEPOSITS ||--o{ LEDGER_ENTRIES : records

    ACCOUNTS {
        UNIQUEIDENTIFIER AccountId PK
        NVARCHAR OwnerName
        NVARCHAR Email UK
        DECIMAL Balance
        CHAR Currency
        VARCHAR Status
        DATETIME2 CreatedAt
        DATETIME2 UpdatedAt
    }
    TRANSFERS {
        UNIQUEIDENTIFIER TransferId PK
        UNIQUEIDENTIFIER IdempotencyKey UK
        UNIQUEIDENTIFIER FromAccountId FK
        UNIQUEIDENTIFIER ToAccountId FK
        DECIMAL Amount
        CHAR Currency
        VARCHAR Status
        DATETIME2 CreatedAt
    }
    DEPOSITS {
        UNIQUEIDENTIFIER DepositId PK
        UNIQUEIDENTIFIER IdempotencyKey UK
        UNIQUEIDENTIFIER AccountId FK
        DECIMAL Amount
        DATETIME2 CreatedAt
    }
    LEDGER_ENTRIES {
        BIGINT EntryId PK
        UNIQUEIDENTIFIER TransferId FK "nullable for deposits"
        UNIQUEIDENTIFIER DepositId FK "nullable for transfers"
        UNIQUEIDENTIFIER AccountId FK
        VARCHAR EntryType
        DECIMAL Amount
        DECIMAL BalanceAfter
        DATETIME2 CreatedAt
    }
```

## SQL Server design notes

- Money values use `DECIMAL(18,2)` in SQL Server and are returned by the API as decimal strings to avoid floating-point rounding.
- `UNIQUEIDENTIFIER` keys preserve API UUID identifiers. `NEWSEQUENTIALID()` is used for database-generated IDs to reduce random index-page writes on this single SQL Server instance.
- Unique idempotency-key constraints protect transfer and deposit requests. The API compares a reused key's stored request data and returns HTTP 409 when the payload differs.
- A transfer, both balance updates, its transfer record, and two ledger rows run in one `SERIALIZABLE` transaction. Account locks are acquired in sorted ID order with `UPDLOCK` and `HOLDLOCK`.
- A deposit, its balance update, deposit record, and ledger row also commit together.
- SQL Server Express is a single database instance; it does not provide the CockroachDB project's distributed Raft cluster or HAProxy failover design.
