import marimo

__generated_with = "0.24.2"
app = marimo.App(width="medium")


@app.cell
def _():
    import marimo as mo
    import duckdb
    import altair as alt
    import polars as pl
    import json
    import os
    import requests
    from datetime import date
    from dotenv import load_dotenv

    # Read the .env file so my API key is in os.environ. On Render the key comes from the settings.
    load_dotenv()
    return alt, date, duckdb, json, mo, os, pl, requests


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
def _(con):
    def get_money_put_in(portfolio_id, asset_type, start_date):
        # The money put into the portfolio up to each date from start_date on.
        # A buy adds quantity times price and a sell takes it away again.
        # It uses the same dates as get_value_over_time, so the two lines match day by day.
        sql = """
            SELECT d.price_date,
                   ROUND(SUM(CASE WHEN t.side = 'buy' THEN t.quantity * t.price_per_unit
                                  ELSE -t.quantity * t.price_per_unit END), 2) AS money_put_in
            FROM trades t
            JOIN assets a ON a.asset_id = t.asset_id
            JOIN (SELECT price_date FROM prices WHERE asset_id = 11) d
                 ON d.price_date >= t.trade_date
            WHERE t.portfolio_id = ?
              AND (? = 'all' OR a.type = ?)
              AND d.price_date >= ?
            GROUP BY d.price_date
            ORDER BY d.price_date
        """
        return con.execute(sql, [portfolio_id, asset_type, asset_type, start_date]).pl()

    return (get_money_put_in,)


@app.cell
def _(con):
    def get_portfolio_ranking(asset_type):
        # One row for every portfolio that has trades, with the biggest overall gain first.
        # The value uses the close on the latest date. The money put in uses the trade prices.
        sql = """
            SELECT po.portfolio_id,
                   po.name AS portfolio_name,
                   ROUND(SUM(CASE WHEN t.side = 'buy' THEN t.quantity ELSE -t.quantity END * p.close), 2) AS total_value,
                   ROUND(SUM(CASE WHEN t.side = 'buy' THEN t.quantity * t.price_per_unit
                                  ELSE -t.quantity * t.price_per_unit END), 2) AS money_put_in,
                   ROUND(ROUND(SUM(CASE WHEN t.side = 'buy' THEN t.quantity ELSE -t.quantity END * p.close), 2)
                         - ROUND(SUM(CASE WHEN t.side = 'buy' THEN t.quantity * t.price_per_unit
                                          ELSE -t.quantity * t.price_per_unit END), 2), 2) AS overall_gain
            FROM trades t
            JOIN portfolios po ON po.portfolio_id = t.portfolio_id
            JOIN assets a ON a.asset_id = t.asset_id
            JOIN prices p ON p.asset_id = t.asset_id
                         AND p.price_date = (SELECT MAX(price_date) FROM prices)
            WHERE (? = 'all' OR a.type = ?)
            GROUP BY po.portfolio_id, po.name
            ORDER BY overall_gain DESC
        """
        return con.execute(sql, [asset_type, asset_type]).pl()

    return (get_portfolio_ranking,)


@app.cell
def _(con, json, os, requests):
    def build_instructions():
        # The instructions for the model. They include the list of portfolios from the database.
        portfolio_lines = ""
        for portfolio in con.execute("SELECT portfolio_id, name FROM portfolios ORDER BY portfolio_id").fetchall():
            portfolio_lines = portfolio_lines + str(portfolio[0]) + " " + portfolio[1] + "\n"

        return (
            "You read a question about a portfolio of the Babson Investment Club.\n"
            "Pull out the portfolio, the asset type and the start date from the sentence.\n"
            "Answer with JSON only, with the three keys portfolio_id, asset_type and start_date.\n"
            'An example answer is {"portfolio_id": 13, "asset_type": "crypto", "start_date": "2026-09-01"}\n'
            "\n"
            "These are the portfolios, with the id first and then the name.\n"
            + portfolio_lines
            + "\n"
            "portfolio_id is the id number of the portfolio the sentence names, by number or by name. "
            "Use null when the sentence does not name a portfolio.\n"
            "asset_type must be stock, etf, crypto or all. Use all when the sentence does not say.\n"
            "start_date is a date written as YYYY-MM-DD. The data runs from 2025-10-31 to 2026-10-30. "
            "A month with no year means the one inside that range, so September means 2026-09-01. "
            "Use 2025-10-31 when the sentence gives no date."
        )

    def read_question(question):
        # Sends the question to the model and returns a dict with portfolio_id, asset_type and start_date.
        # Returns None if the request fails or the answer is not valid JSON.
        key = os.environ.get("OPENROUTER_API_KEY", "")
        if key == "":
            return None

        try:
            response = requests.post(
                "https://openrouter.ai/api/v1/chat/completions",
                headers={"Authorization": "Bearer " + key},
                json={
                    "model": "deepseek/deepseek-v4.1-flash-1017",
                    "messages": [
                        {"role": "system", "content": build_instructions()},
                        {"role": "user", "content": question},
                    ],
                    "temperature": 0,
                    # The model thinks before it answers and the thinking counts as tokens.
                    # With 100 and later with 500 the answer was sometimes cut off, so I use 1000.
                    "max_tokens": 1000,
                },
                timeout=20,
            )
            if response.status_code != 200:
                return None
            reply = response.json()["choices"][0]["message"]["content"]
            # Keep only the part from the first { to the last }, in case the model adds words around the JSON.
            answer = json.loads(reply[reply.find("{"):reply.rfind("}") + 1])
        except Exception:
            return None

        # The JSON must be a dict. A list or a number is not a usable answer.
        if not isinstance(answer, dict):
            return None

        return {
            "portfolio_id": answer.get("portfolio_id"),
            "asset_type": answer.get("asset_type"),
            "start_date": answer.get("start_date"),
        }

    return (read_question,)


@app.cell
def _(con, date):
    def check_values(values):
        # Makes the model's answer safe before it reaches the SQL.

        # The portfolio id must be a whole number that exists in the portfolios table. If not it becomes None.
        try:
            portfolio_id = int(values["portfolio_id"])
        except Exception:
            portfolio_id = None
        if portfolio_id is not None:
            found = con.execute("SELECT COUNT(*) FROM portfolios WHERE portfolio_id = ?", [portfolio_id]).fetchone()[0]
            if found == 0:
                portfolio_id = None

        # The asset type must be one of the four allowed words. If not it becomes all.
        asset_type = values["asset_type"]
        if asset_type not in ["stock", "etf", "crypto", "all"]:
            asset_type = "all"

        # The start date must be a real date inside the data. If not it becomes the first day.
        first_day = date(2025, 10, 31)
        last_day = date(2026, 10, 30)
        try:
            start_date = date.fromisoformat(str(values["start_date"]))
        except Exception:
            start_date = first_day
        if start_date < first_day or start_date > last_day:
            start_date = first_day

        return {"portfolio_id": portfolio_id, "asset_type": asset_type, "start_date": start_date}

    return (check_values,)


@app.cell
def _(con):
    def check_total_value(portfolio_id, asset_type):
        # Computes the total value of the portfolio on the latest date a second time.
        # The queries only read plain rows. Python does all the math.
        trade_rows = con.execute("SELECT asset_id, side, quantity FROM trades WHERE portfolio_id = ?",
                                 [portfolio_id]).fetchall()
        asset_rows = con.execute("SELECT asset_id, type FROM assets").fetchall()
        # The newest date comes first, so the first row is the latest date.
        last_date = con.execute("SELECT price_date FROM prices ORDER BY price_date DESC LIMIT 1").fetchone()[0]
        price_rows = con.execute("SELECT asset_id, close FROM prices WHERE price_date = ?", [last_date]).fetchall()

        # The type of each asset, by asset id.
        type_of = {}
        for asset_id, kind in asset_rows:
            type_of[asset_id] = kind

        # The close of each asset on the latest date, by asset id.
        close_of = {}
        for asset_id, close in price_rows:
            close_of[asset_id] = close

        # Add up the units held of each asset. A buy adds and a sell subtracts.
        units = {}
        for asset_id, side, quantity in trade_rows:
            if asset_id not in units:
                units[asset_id] = 0
            if side == "buy":
                units[asset_id] = units[asset_id] + quantity
            else:
                units[asset_id] = units[asset_id] - quantity

        # Multiply the units of each asset by its close and add them up.
        total = 0
        for asset_id in units:
            # Skip assets that do not match the chosen asset type.
            if asset_type != "all" and type_of[asset_id] != asset_type:
                continue
            total = total + units[asset_id] * close_of[asset_id]

        return round(total, 2)

    return (check_total_value,)


@app.cell
def _(mo):
    def make_table(column_names, rows):
        # Builds a plain table for the page. Every row is a list of texts.
        # In markdown a table is lines of cells with | between them, and a line of --- under the names.
        lines = ["| " + " | ".join(column_names) + " |"]
        lines.append("|" + " --- |" * len(column_names))
        for row in rows:
            lines.append("| " + " | ".join(row) + " |")
        return mo.md("\n".join(lines))

    return (make_table,)


@app.cell
def _(mo):
    mo.md("""
    # Club Portfolio Tracker

    Ask a question in plain words or choose by hand to see what a portfolio holds and how its value changed over time.
    """)
    return


@app.cell
def _(con, date, mo):
    # Fill the portfolio dropdown from the portfolios table.
    # The dict maps the label the user sees to the portfolio id.
    # The first option stands for all portfolios. It gets 0 because no portfolio has the id 0.
    portfolio_options = {"All portfolios": 0}
    for _id, _name in con.execute("SELECT portfolio_id, name FROM portfolios ORDER BY portfolio_id").fetchall():
        portfolio_options[str(_id) + ". " + _name] = _id

    # The dropdown starts on the second label, which is portfolio 1.
    first_label = list(portfolio_options.keys())[1]
    portfolio_dropdown = mo.ui.dropdown(options=portfolio_options, value=first_label, label="Portfolio")

    type_dropdown = mo.ui.dropdown(options=["all", "stock", "etf", "crypto"], value="all", label="Asset type")

    date_picker = mo.ui.date(start=date(2025, 10, 31), stop=date(2026, 10, 30),
                             value=date(2025, 10, 31), label="Start date")

    # The text box for the question. A form only passes the text on when the Ask button is clicked.
    question_form = mo.ui.text(
        placeholder="how did portfolio 7 do in stocks since January?",
        label="Your question",
        full_width=True,
    ).form(submit_button_label="Ask")

    # The choice between the two ways to use the page.
    mode = mo.ui.radio(options=["Ask a question", "Choose by hand"], value="Ask a question", inline=True)
    mode
    return date_picker, mode, portfolio_dropdown, question_form, type_dropdown


@app.cell
def _(date_picker, mo, mode, portfolio_dropdown, question_form, type_dropdown):
    # Show the question box or the three inputs, depending on the choice above.
    if mode.value == "Ask a question":
        inputs = question_form
    else:
        # hstack puts the three inputs in one row.
        inputs = mo.hstack([portfolio_dropdown, type_dropdown, date_picker], justify="start", gap=2)

    inputs
    return


@app.cell
def _(question_form, read_question):
    # Call the model only when a question was sent with the Ask button and the box was not empty.
    # This cell runs again only when the button is clicked, so typing never calls the model.
    question = question_form.value
    asked = question is not None and question.strip() != ""

    model_answer = None
    if asked:
        # Cut the question to 200 characters before sending it.
        model_answer = read_question(question[:200])
    return asked, model_answer


@app.cell
def _(asked, check_values, date_picker, mode, model_answer, portfolio_dropdown, type_dropdown):
    # The three values every later cell uses. They come from the inputs or from the model.
    # If message is not empty, the page shows the message and no results.
    # If show_ranking is True, the page shows all portfolios ranked and not one portfolio.
    portfolio_id = None
    asset_type = "all"
    start_date = None
    message = ""
    show_ranking = False

    if mode.value == "Choose by hand":
        asset_type = type_dropdown.value
        start_date = date_picker.value
        if portfolio_dropdown.value == 0:
            show_ranking = True
        else:
            portfolio_id = portfolio_dropdown.value
    elif not asked:
        message = "Type a question and click Ask."
    elif model_answer is None:
        message = "The AI step is not working right now. You can switch to Choose by hand."
    else:
        checked = check_values(model_answer)
        asset_type = checked["asset_type"]
        start_date = checked["start_date"]
        if checked["portfolio_id"] is None:
            # The question named no portfolio, so the page shows the ranking.
            show_ranking = True
        else:
            portfolio_id = checked["portfolio_id"]
    return asset_type, message, portfolio_id, show_ranking, start_date


@app.cell
def _(asset_type, con, message, mo, mode, portfolio_id, show_ranking, start_date):
    if asset_type == "all":
        type_text = "all asset types"
    else:
        type_text = asset_type + " only"

    if message != "":
        status_line = mo.md(message)
    elif show_ranking:
        # Take the period of the ranking from the data.
        first_trade_date = con.execute("SELECT MIN(trade_date) FROM trades").fetchone()[0]
        last_price_date = con.execute("SELECT MAX(price_date) FROM prices").fetchone()[0]
        period_text = ("The ranking covers the whole period of the data, from the first trade on " + str(first_trade_date)
                       + " to the latest price on " + str(last_price_date) + ". The start date does not change it.")

        if mode.value == "Ask a question":
            status_line = mo.md("I could not find one portfolio in your question, so this is every portfolio ranked by "
                                "its overall gain or loss, " + type_text + ". Name a portfolio by number or by name "
                                "to see its holdings. " + period_text)
        else:
            status_line = mo.md("Showing every portfolio ranked by its overall gain or loss, " + type_text + ". "
                                + period_text)
    else:
        status_line = mo.md("Showing portfolio " + str(portfolio_id) + ", " + type_text + ", from " + str(start_date))

    status_line
    return


@app.cell
def _(asset_type, get_portfolio_ranking, make_table, mo, show_ranking):
    # Show the ranking only when no single portfolio was chosen.
    mo.stop(not show_ranking)

    ranking = get_portfolio_ranking(asset_type)

    # Write every row as texts for the table. The format ,.2f writes a number with commas and two decimals.
    ranking_rows = []
    for _row in ranking.iter_rows(named=True):
        ranking_rows.append([
            str(_row["portfolio_id"]),
            _row["portfolio_name"],
            format(_row["total_value"], ",.2f"),
            format(_row["money_put_in"], ",.2f"),
            format(_row["overall_gain"], ",.2f"),
        ])

    make_table(["Portfolio", "Name", "Value", "Money put in", "Overall gain or loss"], ranking_rows)
    return


@app.cell
def _(alt, asset_type, get_holdings, get_money_put_in, get_value_over_time, make_table, mo, pl, portfolio_id, start_date):
    # Stop this cell and show nothing when there is no portfolio. The message above says why.
    mo.stop(portfolio_id is None)

    holdings = get_holdings(portfolio_id, asset_type)
    value_over_time = get_value_over_time(portfolio_id, asset_type, start_date)
    money_put_in = get_money_put_in(portfolio_id, asset_type, start_date)

    def show_units(units):
        # Writes units with up to 4 decimals and drops the zeros at the end, so 13.0000 shows as 13.
        return format(units, ",.4f").rstrip("0").rstrip(".")

    if len(holdings) == 0:
        results = mo.md("This portfolio has no holdings for this choice.")
    else:
        # Find the assets with negative units held.
        negative_assets = []
        for _row in holdings.iter_rows(named=True):
            if _row["units_held"] < 0:
                negative_assets.append(_row["asset_name"])

        # The totals come from the last row of the two chart lines, so they match the chart.
        last_date = value_over_time["price_date"][-1]
        total_value = value_over_time["total_value"][-1]
        total_money = money_put_in["money_put_in"][-1]
        overall_gain = total_value - total_money

        # The format ,.2f writes a number with commas and two decimals.
        totals_line = mo.md("On " + str(last_date) + " the portfolio is worth " + format(total_value, ",.2f") + " dollars. "
                            "The money put in is " + format(total_money, ",.2f") + " dollars. "
                            "The overall gain or loss is " + format(overall_gain, ",.2f") + " dollars.")

        table_note = mo.md("The Gain or loss column only looks at what the portfolio still holds. "
                           "Its total can differ from the overall gain or loss, which also counts what was sold.")

        # Write every row of the holdings as texts for the table.
        holding_rows = []
        for _row in holdings.iter_rows(named=True):
            holding_rows.append([
                _row["asset_name"],
                _row["asset_type"],
                show_units(_row["units_held"]),
                format(_row["avg_price_paid"], ",.2f"),
                format(_row["current_price"], ",.2f"),
                format(_row["gain_loss"], ",.2f"),
            ])

        # The table gets column names a club member can read.
        # It is a plain table, so nothing in it can be selected.
        table_view = make_table(["Asset", "Type", "Units held", "Average price paid", "Current price", "Gain or loss"],
                                holding_rows)

        # Put the two lines into one table with a column that names the line.
        # altair draws one line for each name in that column.
        line_rows = []
        for _row in value_over_time.iter_rows(named=True):
            line_rows.append({"price_date": _row["price_date"], "line": "Value", "amount": _row["total_value"]})
        for _row in money_put_in.iter_rows(named=True):
            line_rows.append({"price_date": _row["price_date"], "line": "Money put in", "amount": _row["money_put_in"]})
        lines = pl.DataFrame(line_rows)

        # zero=False lets the y axis start near the lowest value, so the lines are not flat.
        # width="container" makes the chart as wide as the page.
        chart = alt.Chart(lines).mark_line().encode(
            x=alt.X("price_date:T", title="Date"),
            y=alt.Y("amount:Q", title="Dollars", scale=alt.Scale(zero=False)),
            color=alt.Color("line:N", title="Line", sort=["Value", "Money put in"]),
            tooltip=[
                alt.Tooltip("price_date:T", title="Date"),
                alt.Tooltip("line:N", title="Line"),
                alt.Tooltip("amount:Q", title="Dollars", format=",.2f"),
            ],
        ).properties(title="Value of the portfolio and money put in", width="container", height=300)

        chart_note = mo.md("How to read the chart. A jump in both lines at the same time is a new purchase. "
                           "The gap between the two lines is what the portfolio gained or lost.")

        parts = [totals_line, table_view, table_note]

        if len(negative_assets) > 0:
            # Say "it" for one asset and "them" for more than one.
            if len(negative_assets) == 1:
                more_text = "more of it"
            else:
                more_text = "more of them"
            warning = ("Warning. This portfolio shows negative units of " + " and ".join(negative_assets)
                       + ". It sold " + more_text + " than it owned, which is a mistake in the club's records.")
            parts.append(mo.callout(warning, kind="warn"))

        parts.append(chart)
        parts.append(chart_note)

        # vstack puts the parts one under the other. The chart sits under the table at full width.
        results = mo.vstack(parts)

    results
    return holdings, value_over_time


@app.cell
def _(con, mo):
    # Take the latest price date from the data so it is never typed by hand.
    latest_date = con.execute("SELECT MAX(price_date) FROM prices").fetchone()[0]

    mo.md("The prices are real daily closing prices from [Yahoo Finance](https://finance.yahoo.com), downloaded with yfinance. "
          "The current price is the close on " + str(latest_date) + ", the latest date in the data.")
    return


@app.cell
def _(asset_type, check_total_value, holdings, mo, portfolio_id, value_over_time):
    # Show the check only when there are results on the page.
    mo.stop(len(holdings) == 0)

    # The SQL number is the last row of the value over time query.
    check_date = value_over_time["price_date"][-1]
    sql_total = value_over_time["total_value"][-1]
    python_total = check_total_value(portfolio_id, asset_type)

    # I count the numbers as equal when they are less than one cent apart,
    # because SQL and Python can add the same decimals in a different order.
    if abs(sql_total - python_total) < 0.01:
        verdict = mo.md("The two numbers agree.")
    else:
        verdict = mo.callout("The two numbers do NOT agree. Something is wrong, so do not trust the numbers on this page.",
                             kind="danger")

    # The format ,.2f writes a number with commas and two decimals.
    mo.vstack([
        mo.md("### Checking the numbers\n\n"
              "I computed the total value of the portfolio on " + str(check_date) + " a second time. "
              "A Python loop did the math instead of SQL.\n\n"
              "The SQL query gives " + format(sql_total, ",.2f") + " dollars.\n\n"
              "The Python loop gives " + format(python_total, ",.2f") + " dollars."),
        verdict,
    ])
    return


if __name__ == "__main__":
    app.run()
