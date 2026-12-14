USE BankingTransferSqlServer;
GO

SET ANSI_NULLS ON;
SET QUOTED_IDENTIFIER ON;
GO

IF OBJECT_ID(N'dbo.Accounts', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.Accounts
    (
        AccountId   UNIQUEIDENTIFIER NOT NULL CONSTRAINT DF_Accounts_AccountId DEFAULT NEWSEQUENTIALID(),
        OwnerName   NVARCHAR(120) NOT NULL,
        Email       NVARCHAR(200) NOT NULL,
        Balance     DECIMAL(18, 2) NOT NULL CONSTRAINT DF_Accounts_Balance DEFAULT (0.00),
        Currency    CHAR(3) NOT NULL CONSTRAINT DF_Accounts_Currency DEFAULT ('EGP'),
        Status      VARCHAR(10) NOT NULL CONSTRAINT DF_Accounts_Status DEFAULT ('ACTIVE'),
        CreatedAt   DATETIME2(3) NOT NULL CONSTRAINT DF_Accounts_CreatedAt DEFAULT SYSUTCDATETIME(),
        UpdatedAt   DATETIME2(3) NOT NULL CONSTRAINT DF_Accounts_UpdatedAt DEFAULT SYSUTCDATETIME(),

        CONSTRAINT PK_Accounts PRIMARY KEY (AccountId),
        CONSTRAINT UQ_Accounts_Email UNIQUE (Email),
        CONSTRAINT CK_Accounts_Balance_NonNegative CHECK (Balance >= 0),
        CONSTRAINT CK_Accounts_Status CHECK (Status IN ('ACTIVE', 'FROZEN', 'CLOSED'))
    );
END;
GO

IF OBJECT_ID(N'dbo.Transfers', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.Transfers
    (
        TransferId      UNIQUEIDENTIFIER NOT NULL CONSTRAINT DF_Transfers_TransferId DEFAULT NEWSEQUENTIALID(),
        IdempotencyKey  UNIQUEIDENTIFIER NOT NULL,
        FromAccountId   UNIQUEIDENTIFIER NOT NULL,
        ToAccountId     UNIQUEIDENTIFIER NOT NULL,
        Amount          DECIMAL(18, 2) NOT NULL,
        Currency        CHAR(3) NOT NULL,
        Status          VARCHAR(10) NOT NULL CONSTRAINT DF_Transfers_Status DEFAULT ('COMPLETED'),
        CreatedAt       DATETIME2(3) NOT NULL CONSTRAINT DF_Transfers_CreatedAt DEFAULT SYSUTCDATETIME(),

        CONSTRAINT PK_Transfers PRIMARY KEY (TransferId),
        CONSTRAINT UQ_Transfers_IdempotencyKey UNIQUE (IdempotencyKey),
        CONSTRAINT FK_Transfers_FromAccount FOREIGN KEY (FromAccountId) REFERENCES dbo.Accounts(AccountId),
        CONSTRAINT FK_Transfers_ToAccount FOREIGN KEY (ToAccountId) REFERENCES dbo.Accounts(AccountId),
        CONSTRAINT CK_Transfers_Amount_Positive CHECK (Amount > 0),
        CONSTRAINT CK_Transfers_DifferentAccounts CHECK (FromAccountId <> ToAccountId),
        CONSTRAINT CK_Transfers_Status CHECK (Status IN ('COMPLETED', 'FAILED'))
    );
END;
GO

IF OBJECT_ID(N'dbo.Deposits', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.Deposits
    (
        DepositId       UNIQUEIDENTIFIER NOT NULL CONSTRAINT DF_Deposits_DepositId DEFAULT NEWSEQUENTIALID(),
        IdempotencyKey  UNIQUEIDENTIFIER NOT NULL,
        AccountId       UNIQUEIDENTIFIER NOT NULL,
        Amount          DECIMAL(18, 2) NOT NULL,
        CreatedAt       DATETIME2(3) NOT NULL CONSTRAINT DF_Deposits_CreatedAt DEFAULT SYSUTCDATETIME(),

        CONSTRAINT PK_Deposits PRIMARY KEY (DepositId),
        CONSTRAINT UQ_Deposits_IdempotencyKey UNIQUE (IdempotencyKey),
        CONSTRAINT FK_Deposits_Account FOREIGN KEY (AccountId) REFERENCES dbo.Accounts(AccountId),
        CONSTRAINT CK_Deposits_Amount_Positive CHECK (Amount > 0)
    );
END;
GO

IF OBJECT_ID(N'dbo.LedgerEntries', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.LedgerEntries
    (
        EntryId       BIGINT IDENTITY(1,1) NOT NULL,
        TransferId    UNIQUEIDENTIFIER NULL,
        DepositId     UNIQUEIDENTIFIER NULL,
        AccountId     UNIQUEIDENTIFIER NOT NULL,
        EntryType     VARCHAR(7) NOT NULL,
        Amount        DECIMAL(18, 2) NOT NULL,
        BalanceAfter  DECIMAL(18, 2) NOT NULL,
        CreatedAt     DATETIME2(3) NOT NULL CONSTRAINT DF_LedgerEntries_CreatedAt DEFAULT SYSUTCDATETIME(),

        CONSTRAINT PK_LedgerEntries PRIMARY KEY (EntryId),
        CONSTRAINT FK_LedgerEntries_Transfer FOREIGN KEY (TransferId) REFERENCES dbo.Transfers(TransferId),
        CONSTRAINT FK_LedgerEntries_Deposit FOREIGN KEY (DepositId) REFERENCES dbo.Deposits(DepositId),
        CONSTRAINT FK_LedgerEntries_Account FOREIGN KEY (AccountId) REFERENCES dbo.Accounts(AccountId),
        CONSTRAINT CK_LedgerEntries_SourceAndType CHECK
        (
            (TransferId IS NOT NULL AND DepositId IS NULL AND EntryType IN ('DEBIT', 'CREDIT')) OR
            (TransferId IS NULL AND DepositId IS NOT NULL AND EntryType = 'DEPOSIT')
        ),
        CONSTRAINT CK_LedgerEntries_Amount_Positive CHECK (Amount > 0),
        CONSTRAINT CK_LedgerEntries_Balance_NonNegative CHECK (BalanceAfter >= 0)
    );
END;
GO

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_Transfers_FromAccount_CreatedAt' AND object_id = OBJECT_ID(N'dbo.Transfers'))
    CREATE INDEX IX_Transfers_FromAccount_CreatedAt ON dbo.Transfers (FromAccountId, CreatedAt DESC);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_Transfers_ToAccount_CreatedAt' AND object_id = OBJECT_ID(N'dbo.Transfers'))
    CREATE INDEX IX_Transfers_ToAccount_CreatedAt ON dbo.Transfers (ToAccountId, CreatedAt DESC);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_LedgerEntries_Account_CreatedAt' AND object_id = OBJECT_ID(N'dbo.LedgerEntries'))
    CREATE INDEX IX_LedgerEntries_Account_CreatedAt ON dbo.LedgerEntries (AccountId, CreatedAt DESC) INCLUDE (TransferId, DepositId, EntryType, Amount, BalanceAfter);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_LedgerEntries_Transfer' AND object_id = OBJECT_ID(N'dbo.LedgerEntries'))
    CREATE INDEX IX_LedgerEntries_Transfer ON dbo.LedgerEntries (TransferId) WHERE TransferId IS NOT NULL;
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_LedgerEntries_Deposit' AND object_id = OBJECT_ID(N'dbo.LedgerEntries'))
    CREATE INDEX IX_LedgerEntries_Deposit ON dbo.LedgerEntries (DepositId) WHERE DepositId IS NOT NULL;
GO

