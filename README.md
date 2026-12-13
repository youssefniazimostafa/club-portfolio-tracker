# Club Portfolio Tracker

## The Plan

**Who will use it.** The product is for a member of the Babson Investment Club who wants to check how a portfolio is doing without writing SQL. The person outside the course who will try it is Alexandru Jambori, a friend who invests in stocks.

**What they type and what they see.** The user types a question in plain words, for example "how did portfolio 13 do in tech stocks since September?". They see a table of the holdings in that portfolio, with how many shares were bought, the price paid, the current price and the gain or loss. Next to the table there is a line chart of the value of the portfolio over time, and a short sentence under it that says where the prices come from.

**Real data.** The `prices` table holds real daily closing prices for every asset in the `assets` table (stocks, ETFs and crypto). A Python script, `db/load_prices.py`, downloads them with the `yfinance` library from Yahoo Finance (https://finance.yahoo.com) and saves them as a Parquet file in `db/data/`. The other tables keep the data that `make_data.py` generated.

Source: https://finance.yahoo.com, downloaded on 2026-12-12.

The trade prices were set to the real closing price on the trade date when the database is built, so that gains and losses are measured against real prices.

**Tables and how they connect.** The answer comes from `trades`, `assets` and `prices`. `trades` connects to `assets` through `asset_id`, and `prices` connects to `assets` through `asset_id`. One query joins `trades` and `assets` to find what a portfolio holds, and another joins that with `prices` to find what it is worth on each day.

**The AI step.** A model reads the sentence the user typed and pulls out the portfolio, the asset type and the start date. Those values go into the SQL query as parameters with `?`. The product needs this step because a club member does not know the IDs or column names in the database. They just want to ask a question in normal words.


