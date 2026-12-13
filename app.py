import marimo

__generated_with = "0.24.2"
app = marimo.App(width="medium")


@app.cell
def _():
    import marimo as mo
    import duckdb
    from datetime import date

    return date, duckdb, mo


@app.cell
def _(duckdb, mo):
    # Open the database read-only, so the product can never change the data.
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
def _(date, get_holdings, get_value_over_time, mo):
    holdings = get_holdings(13, "all")
    value_over_time = get_value_over_time(13, "all", date(2026, 9, 1))

    # vstack puts the two tables one under the other.
    mo.vstack([holdings, value_over_time])
    return


if __name__ == "__main__":
    app.run()
