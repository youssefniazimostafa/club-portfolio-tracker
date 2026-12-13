import marimo

__generated_with = "0.24.2"
app = marimo.App(width="medium")


@app.cell
def _():
    import marimo as mo
    import duckdb
    import altair as alt
    from datetime import date

    return alt, date, duckdb, mo


@app.cell
def _(duckdb, mo):
    # Open the database so it can only be read. The page can never change the data.
    database = mo.notebook_dir() / "db" / "database.duckdb"
    con = duckdb.connect(str(database), read_only=True)
    return (con,)


@app.cell
def _(con):
    def get_holdings(portfolio_id, asset_type):
        # What the portfolio holds now, one row per asset.
        # asset_type is 'stock', 'etf', 'crypto' or 'all'. 'all' means no filter.
        sql = """
            SELECT a.name AS asset_name,
                   a.type AS asset_type,
                   ROUND(SUM(CASE WHEN t.side = 'buy' THEN t.quantity ELSE -t.quantity END), 4) AS units_held,
                   ROUND(SUM(CASE WHEN t.side = 'buy' THEN t.quantity * t.price_per_unit END)
                         / SUM(CASE WHEN t.side = 'buy' THEN t.quantity END), 2) AS avg_price_paid,
                   ROUND(p.close, 2) AS current_price,
                   ROUND(SUM(CASE WHEN t.side = 'buy' THEN t.quantity ELSE -t.quantity END)
                         * (p.close
                            - SUM(CASE WHEN t.side = 'buy' THEN t.quantity * t.price_per_unit END)
                              / SUM(CASE WHEN t.side = 'buy' THEN t.quantity END)), 2) AS gain_loss
            FROM trades t
            JOIN assets a ON a.asset_id = t.asset_id
            JOIN prices p ON p.asset_id = t.asset_id
                         AND p.price_date = (SELECT MAX(price_date) FROM prices)
            WHERE t.portfolio_id = ?
              AND (? = 'all' OR a.type = ?)
            GROUP BY a.name, a.type, p.close
            HAVING ROUND(SUM(CASE WHEN t.side = 'buy' THEN t.quantity ELSE -t.quantity END), 4) <> 0
            ORDER BY a.name
        """
        # The list fills the three ? in order. asset_type is there twice because the SQL uses it twice.
        return con.execute(sql, [portfolio_id, asset_type, asset_type]).pl()

    return (get_holdings,)


@app.cell
def _(con):
    def get_value_over_time(portfolio_id, asset_type, start_date):
        # The total value of the portfolio on each date from start_date on.
        # asset_type is 'stock', 'etf', 'crypto' or 'all'. 'all' means no filter.
        sql = """
            SELECT p.price_date,
                   ROUND(SUM(CASE WHEN t.side = 'buy' THEN t.quantity ELSE -t.quantity END * p.close), 2) AS total_value
            FROM trades t
            JOIN assets a ON a.asset_id = t.asset_id
            JOIN prices p ON p.asset_id = t.asset_id
                         AND p.price_date >= t.trade_date
            WHERE t.portfolio_id = ?
              AND (? = 'all' OR a.type = ?)
              AND p.price_date >= ?
              AND p.price_date IN (SELECT price_date FROM prices WHERE asset_id = 11)
            GROUP BY p.price_date
            ORDER BY p.price_date
        """
        return con.execute(sql, [portfolio_id, asset_type, asset_type, start_date]).pl()

    return (get_value_over_time,)


@app.cell
def _(mo):
    mo.md("""
    # Club Portfolio Tracker

    Pick a portfolio, an asset type and a start date to see what the portfolio holds and how its value changed over time.
    """)
    return


@app.cell
def _(con, date, mo):
    # Fill the portfolio dropdown from the portfolios table.
    # The dict maps the label the user sees to the portfolio id.
    portfolio_options = {}
    for _id, _name in con.execute("SELECT portfolio_id, name FROM portfolios ORDER BY portfolio_id").fetchall():
        portfolio_options[str(_id) + ". " + _name] = _id

    # The dropdown starts on the first label, which is portfolio 1.
    first_label = list(portfolio_options.keys())[0]
    portfolio_dropdown = mo.ui.dropdown(options=portfolio_options, value=first_label, label="Portfolio")

    type_dropdown = mo.ui.dropdown(options=["all", "stock", "etf", "crypto"], value="all", label="Asset type")

    date_picker = mo.ui.date(start=date(2025, 10, 31), stop=date(2026, 10, 30),
                             value=date(2025, 10, 31), label="Start date")

    # hstack puts the three inputs in one row.
    mo.hstack([portfolio_dropdown, type_dropdown, date_picker], justify="start", gap=2)
    return date_picker, portfolio_dropdown, type_dropdown


@app.cell
def _(date_picker, portfolio_dropdown, type_dropdown):
    # The three values every later cell uses.
    portfolio_id = portfolio_dropdown.value
    asset_type = type_dropdown.value
    start_date = date_picker.value
    return asset_type, portfolio_id, start_date


@app.cell
def _(asset_type, mo, portfolio_id, start_date):
    if asset_type == "all":
        type_text = "all asset types"
    else:
        type_text = asset_type + " only"

    mo.md("Showing portfolio " + str(portfolio_id) + ", " + type_text + ", from " + str(start_date))
    return


@app.cell
def _(alt, asset_type, get_holdings, get_value_over_time, mo, portfolio_id, start_date):
    holdings = get_holdings(portfolio_id, asset_type)
    value_over_time = get_value_over_time(portfolio_id, asset_type, start_date)

    if len(holdings) == 0:
        results = mo.md("This portfolio has no holdings for this choice.")
    else:
        # Give the columns names a club member can read.
        table = holdings.rename({
            "asset_name": "Asset",
            "asset_type": "Type",
            "units_held": "Units held",
            "avg_price_paid": "Average price paid",
            "current_price": "Current price",
            "gain_loss": "Gain or loss",
        })

        # zero=False lets the y axis start near the lowest value, so the line is not flat.
        chart = alt.Chart(value_over_time).mark_line().encode(
            x=alt.X("price_date:T", title="Date"),
            y=alt.Y("total_value:Q", title="Total value ($)", scale=alt.Scale(zero=False)),
            tooltip=[
                alt.Tooltip("price_date:T", title="Date"),
                alt.Tooltip("total_value:Q", title="Value ($)", format=",.2f"),
            ],
        ).properties(title="Value of the portfolio over time")

        # Find the assets with negative units held.
        negative_assets = []
        for _row in holdings.iter_rows(named=True):
            if _row["units_held"] < 0:
                negative_assets.append(_row["asset_name"])

        # The table and the chart sit side by side.
        parts = [mo.hstack([mo.ui.table(table, selection=None), chart], widths="equal")]

        if len(negative_assets) > 0:
            warning = ("Warning. This portfolio shows negative units of " + " and ".join(negative_assets)
                       + ". It sold more of them than it owned, which is a mistake in the club's records.")
            parts.append(mo.callout(warning, kind="warn"))

        # vstack puts the warning under the table and chart.
        results = mo.vstack(parts)

    results
    return


@app.cell
def _(con, mo):
    # Take the latest price date from the data so it is never typed by hand.
    latest_date = con.execute("SELECT MAX(price_date) FROM prices").fetchone()[0]

    mo.md("The prices are real daily closing prices from [Yahoo Finance](https://finance.yahoo.com), downloaded with yfinance. "
          "The current price is the close on " + str(latest_date) + ", the latest date in the data.")
    return


if __name__ == "__main__":
    app.run()
