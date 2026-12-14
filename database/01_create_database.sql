-- Run with sqlcmd against the SQL Server instance.
-- Creates a separate database for the SQL Server version.
IF DB_ID(N'BankingTransferSqlServer') IS NULL
BEGIN
    CREATE DATABASE BankingTransferSqlServer;
END;
GO
