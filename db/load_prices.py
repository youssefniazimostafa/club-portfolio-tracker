# Downloads real daily closing prices from Yahoo Finance for every asset
# in the database and saves them to db/data/prices.parquet.
# I run it with uv run python db/load_prices.py

import os

import duckdb
import polars as pl
import yfinance as yf

START = "2025-10-31"
END = "2026-10-30"
# yfinance stops one day before the end date, so I ask for one day more.
DAY_AFTER_END = "2026-10-31"

# The folder this file is in, so the script works from any folder.
HERE = os.path.dirname(os.path.abspath(__file__))
DATABASE = os.path.join(HERE, "database.duckdb")
PARQUET = os.path.join(HERE, "data", "prices.parquet")


def read_assets():
    # One row per asset with its current ticker (the ticker with no end date).
    con = duckdb.connect(DATABASE, read_only=True)
    assets = con.sql("""
        SELECT a.asset_id, a.type, t.ticker
        FROM assets a
        JOIN asset_tickers t ON t.asset_id = a.asset_id
        WHERE t.valid_to IS NULL
        ORDER BY a.asset_id
    """).fetchall()
    con.close()
    return assets


def yahoo_symbol(ticker, asset_type):
    # Yahoo calls Bitcoin BTC-USD, not BTC.
    if asset_type == "crypto":
        return ticker + "-USD"
    return ticker


def download_closes(asset_id, symbol):
    # auto_adjust=False keeps the real closing price in the "Close" column.
    data = yf.Ticker(symbol).history(start=START, end=DAY_AFTER_END, auto_adjust=False)
    rows = []
    # iterrows() gives one day at a time, with the date and the numbers of that day.
    for day, numbers in data.iterrows():
        price_date = day.date()
        close = float(numbers["Close"])
        rows.append([asset_id, price_date, close])
    return rows


all_rows = []
for asset_id, asset_type, ticker in read_assets():
    symbol = yahoo_symbol(ticker, asset_type)
    rows = download_closes(asset_id, symbol)
    print(asset_id, symbol, len(rows), "rows")
    all_rows = all_rows + rows

# orient="row" tells polars that each inner list is one row, not one column.
prices = pl.DataFrame(all_rows, schema=["asset_id", "price_date", "close"], orient="row")
prices.write_parquet(PARQUET)
print("saved", len(prices), "rows to", PARQUET)
