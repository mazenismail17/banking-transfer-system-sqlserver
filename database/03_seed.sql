USE BankingTransferSqlServer;
GO

SET XACT_ABORT ON;
BEGIN TRANSACTION;

IF NOT EXISTS (SELECT 1 FROM dbo.Accounts WHERE Email = N'alice@example.com')
    INSERT INTO dbo.Accounts (AccountId, OwnerName, Email, Balance, Currency, Status)
    VALUES ('11111111-1111-1111-1111-111111111111', N'Alice Hassan', N'alice@example.com', 10000.00, 'EGP', 'ACTIVE');
IF NOT EXISTS (SELECT 1 FROM dbo.Accounts WHERE Email = N'bob@example.com')
    INSERT INTO dbo.Accounts (AccountId, OwnerName, Email, Balance, Currency, Status)
    VALUES ('22222222-2222-2222-2222-222222222222', N'Bob Mansour', N'bob@example.com', 10000.00, 'EGP', 'ACTIVE');
IF NOT EXISTS (SELECT 1 FROM dbo.Accounts WHERE Email = N'carol@example.com')
    INSERT INTO dbo.Accounts (AccountId, OwnerName, Email, Balance, Currency, Status)
    VALUES ('33333333-3333-3333-3333-333333333333', N'Carol Ibrahim', N'carol@example.com', 10000.00, 'EGP', 'ACTIVE');
IF NOT EXISTS (SELECT 1 FROM dbo.Accounts WHERE Email = N'david@example.com')
    INSERT INTO dbo.Accounts (AccountId, OwnerName, Email, Balance, Currency, Status)
    VALUES ('44444444-4444-4444-4444-444444444444', N'David Adel', N'david@example.com', 10000.00, 'EGP', 'ACTIVE');
IF NOT EXISTS (SELECT 1 FROM dbo.Accounts WHERE Email = N'eve@example.com')
    INSERT INTO dbo.Accounts (AccountId, OwnerName, Email, Balance, Currency, Status)
    VALUES ('55555555-5555-5555-5555-555555555555', N'Eve Nabil', N'eve@example.com', 5000.00, 'EGP', 'ACTIVE');

COMMIT TRANSACTION;
GO
