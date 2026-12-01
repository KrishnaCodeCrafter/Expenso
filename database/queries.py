from datetime import datetime

from database.db import get_db


def get_expense_by_id(expense_id, user_id):
    conn = get_db()
    row = conn.execute(
        "SELECT id, amount, category, date, description "
        "FROM expenses WHERE id = ? AND user_id = ?",
        (expense_id, user_id),
    ).fetchone()
    conn.close()
    if row is None:
        return None
    return {
        "id": row["id"],
        "amount": row["amount"],
        "category": row["category"],
        "date": row["date"],
        "description": row["description"] or "",
    }


def update_expense(expense_id, user_id, amount, category, expense_date, description):
    conn = get_db()
    conn.execute(
        "UPDATE expenses SET amount = ?, category = ?, date = ?, description = ? "
        "WHERE id = ? AND user_id = ?",
        (amount, category, expense_date, description or None, expense_id, user_id),
    )
    conn.commit()
    conn.close()


def delete_expense_by_id(expense_id, user_id):
    conn = get_db()
    conn.execute(
        "DELETE FROM expenses WHERE id = ? AND user_id = ?",
        (expense_id, user_id),
    )
    conn.commit()
    conn.close()


def insert_expense(user_id, amount, category, expense_date, description):
    conn = get_db()
    cursor = conn.execute(
        "INSERT INTO expenses (user_id, amount, category, date, description)"
        " VALUES (?, ?, ?, ?, ?)",
        (user_id, amount, category, expense_date, description or None),
    )
    conn.commit()
    expense_id = cursor.lastrowid
    conn.close()
    return expense_id


def _build_date_filter(date_from, date_to):
    if date_from and date_to:
        return "AND date BETWEEN ? AND ?", [date_from, date_to]
    return "", []


def get_user_by_id(user_id):
    conn = get_db()
    row = conn.execute(
        "SELECT id, name, email, created_at FROM users WHERE id = ?",
        (user_id,),
    ).fetchone()
    conn.close()

    if row is None:
        return None

    name = row["name"]
    initials = "".join(w[0].upper() for w in name.split() if w)
    member_since = datetime.strptime(row["created_at"], "%Y-%m-%d %H:%M:%S").strftime(
        "%B %Y"
    )

    return {
        "name": name,
        "email": row["email"],
        "initials": initials,
        "member_since": member_since,
    }


def get_recent_transactions(user_id, limit=10, date_from=None, date_to=None):
    date_clause, date_params = _build_date_filter(date_from, date_to)
    params = [user_id] + date_params + [limit]

    conn = get_db()
    rows = conn.execute(
        "SELECT id, date, description, category, amount "
        "FROM expenses "
        "WHERE user_id = ? " + date_clause + " ORDER BY date DESC, id DESC "
        "LIMIT ?",
        params,
    ).fetchall()
    conn.close()

    return [
        {
            "id": row["id"],
            "date": datetime.strptime(row["date"], "%Y-%m-%d").strftime("%d %b %Y"),
            "description": row["description"],
            "category": row["category"],
            "amount": "{:,.2f}".format(row["amount"]),
        }
        for row in rows
    ]


def get_summary_stats(user_id, date_from=None, date_to=None):
    date_clause, date_params = _build_date_filter(date_from, date_to)
    params = [user_id] + date_params

    conn = get_db()
    row = conn.execute(
        "SELECT COALESCE(SUM(amount), 0) AS total, COUNT(*) AS count "
        "FROM expenses WHERE user_id = ? " + date_clause,
        params,
    ).fetchone()
    total_value = row["total"]
    count = row["count"]

    cat_row = conn.execute(
        "SELECT category FROM expenses WHERE user_id = ? "
        + date_clause
        + " GROUP BY category ORDER BY SUM(amount) DESC LIMIT 1",
        params,
    ).fetchone()
    conn.close()

    return {
        "total": "{:,.2f}".format(total_value),
        "count": count,
        "top_category": cat_row["category"] if cat_row else "—",
    }


def get_category_breakdown(user_id, date_from=None, date_to=None):
    date_clause, date_params = _build_date_filter(date_from, date_to)
    params = [user_id] + date_params

    conn = get_db()
    rows = conn.execute(
        "SELECT category AS name, SUM(amount) AS total "
        "FROM expenses "
        "WHERE user_id = ? " + date_clause + " GROUP BY category "
        "ORDER BY total DESC",
        params,
    ).fetchall()
    conn.close()

    grand_total = sum(r["total"] for r in rows)
    if grand_total == 0:
        return []

    pcts = [int(r["total"] / grand_total * 100) for r in rows]
    pcts[0] += 100 - sum(pcts)

    return [
        {
            "name": r["name"],
            "amount": "{:,.2f}".format(r["total"]),
            "percent": pct,
        }
        for r, pct in zip(rows, pcts)
    ]


def get_analytics_kpis(user_id, date_from=None, date_to=None):
    """Return KPI dict: total, count, avg_txn, avg_per_day, highest (or None)."""
    date_clause, date_params = _build_date_filter(date_from, date_to)
    params = [user_id] + date_params

    conn = get_db()

    # Main aggregates
    row = conn.execute(
        "SELECT COALESCE(SUM(amount), 0) AS total, COUNT(*) AS count "
        "FROM expenses WHERE user_id = ? " + date_clause,
        params,
    ).fetchone()

    # Highest single expense
    high_row = conn.execute(
        "SELECT amount, description, category, date "
        "FROM expenses WHERE user_id = ? " + date_clause + " ORDER BY amount DESC LIMIT 1",
        params,
    ).fetchone()

    total_value = row["total"]
    count = row["count"]

    # Compute days/avg_per_day early, before closing connection
    # (needed for All Time case which queries earliest expense date)
    if date_from and date_to:
        from datetime import date as date_type
        days = (date_type.fromisoformat(date_to) - date_type.fromisoformat(date_from)).days + 1
    else:
        # All Time: days from earliest expense to today
        earliest = conn.execute(
            "SELECT MIN(date) FROM expenses WHERE user_id = ?",
            [user_id],
        ).fetchone()[0]
        if earliest:
            from datetime import date as date_type
            today = date_type.today()
            days = (today - date_type.fromisoformat(earliest)).days + 1
        else:
            days = 1

    # Highest expense details
    highest = {
        "amount": high_row["amount"],
        "description": high_row["description"] or "",
        "category": high_row["category"],
        "date": high_row["date"],
    } if high_row else None

    conn.close()

    if count == 0:
        return {
            "total": 0.0,
            "count": 0,
            "avg_txn": 0.0,
            "avg_per_day": 0.0,
            "highest": None,
        }

    avg_txn = total_value / count if count > 0 else 0.0
    avg_per_day = total_value / days if days > 0 else 0.0

    return {
        "total": float(total_value),
        "count": count,
        "avg_txn": round(avg_txn, 2),
        "avg_per_day": round(avg_per_day, 2),
        "highest": highest,
    }


def get_monthly_trend(user_id, date_from=None, date_to=None):
    """Return list of {month, label, amount, amount_display} sorted by month.

    Fills missing months with 0 so the chart has no gaps.
    For All Time, spans from the first to the last expense month.
    """
    date_clause, date_params = _build_date_filter(date_from, date_to)
    params = [user_id] + date_params

    conn = get_db()

    query = (
        "SELECT strftime('%Y-%m', date) AS month, SUM(amount) AS amount "
        "FROM expenses WHERE user_id = ? " + date_clause + " GROUP BY month ORDER BY month"
    )
    rows = conn.execute(query, params).fetchall()
    conn.close()

    if not rows:
        return []

    # Determine the month span
    from datetime import date as date_type

    if date_from and date_to:
        # Bounded range: start of the range to end of the range
        start_month = date_type.fromisoformat(date_from).replace(day=1)
        end_month = date_type.fromisoformat(date_to).replace(day=1)
        # Generate all months in range
        all_months = []
        ym = start_month
        while ym <= end_month:
            all_months.append(ym)
            # Advance to next month
            if ym.month == 12:
                ym = date_type(ym.year + 1, 1, 1)
            else:
                ym = date_type(ym.year, ym.month + 1, 1)
    else:
        # All Time: from earliest expense month to latest expense month
        all_months = []
        # Get unique months from the query result
        months_set = set()
        for r in rows:
            # strftime('%Y-%m') produces '2026-11'; add '-01' for fromisoformat compatibility (Python 3.10)
            m = date_type.fromisoformat(r["month"] + '-01')
            # Replace day with 1 for comparison
            months_set.add(m.replace(day=1))
        if not months_set:
            return []
        sorted_months = sorted(months_set)
        start_month = sorted_months[0]
        end_month = sorted_months[-1]
        # Generate all months in range
        all_months = []
        ym = start_month
        while ym <= end_month:
            all_months.append(ym)
            if ym.month == 12:
                ym = date_type(ym.year + 1, 1, 1)
            else:
                ym = date_type(ym.year, ym.month + 1, 1)

    # Build a dict from the query results
    amounts_by_month = {}
    for r in rows:
        amounts_by_month[r["month"]] = r["amount"]

    # Compute total across all months in the range for percentage
    total_amount = sum(amounts_by_month.values())

    # Build the full list with zeros for missing months
    result = []
    for m in all_months:
        label = m.strftime("%b %Y")
        amount = amounts_by_month.get(m.isoformat()[:7], 0)
        percent = (amount / total_amount * 100) if total_amount > 0 else 0
        result.append(
            {
                "month": m.isoformat()[:7],
                "label": label,
                "amount": amount,
                "amount_display": "{:,.2f}".format(amount),
                "percent": round(percent, 1),
            }
        )

    return result


def get_weekday_spend(user_id, date_from=None, date_to=None):
    """Return 7 items with spend per weekday, ending on the current day.

    The order rotates daily: the last item is always today's weekday, and the
    six days before it come first (e.g. on a Tuesday: Wed, Thu, Fri, Sat,
    Sun, Mon, Tue).

    Always returns all 7 days, even if zero spend.

    Each item has:
      label          full day name (e.g. "Monday"), used for tooltips
      short          3-letter name (e.g. "Mon"), used on the chart axis
      amount         total spend on that weekday
      amount_display formatted amount
      percent        share of total spend (0-100), for tooltips / text
      height         bar height (0-100) scaled to the busiest day, so the
                     tallest bar always fills the chart
      is_today       True for the last item (the current weekday)
    """
    from datetime import date as date_type

    date_clause, date_params = _build_date_filter(date_from, date_to)
    params = [user_id] + date_params

    conn = get_db()

    # SQLite strftime('%w'): 0 = Sunday, 1 = Monday, ..., 6 = Saturday
    rows = conn.execute(
        "SELECT strftime('%w', date) AS wday, SUM(amount) AS amount "
        "FROM expenses WHERE user_id = ? " + date_clause + " GROUP BY wday",
        params,
    ).fetchall()
    conn.close()

    # Initialize all 7 days to 0 (keys are SQLite's '0'..'6')
    spend_by_wday = {str(i): 0.0 for i in range(7)}

    # Overwrite with actual values
    for r in rows:
        spend_by_wday[r["wday"]] = r["amount"]

    total_amount = sum(spend_by_wday.values())
    max_amount = max(spend_by_wday.values())

    # Names indexed in SQLite's order (index 0 = Sunday) so that the label
    # always matches the '%w' value it is looked up with.
    sqlite_day_names = [
        "Sunday", "Monday", "Tuesday", "Wednesday",
        "Thursday", "Friday", "Saturday",
    ]

    # Rotate so today is last. Python's weekday() is Mon=0..Sun=6, SQLite's
    # '%w' is Sun=0..Sat=6, so convert before walking back six days.
    today_wday = (date_type.today().weekday() + 1) % 7
    order = [(today_wday - offset) % 7 for offset in range(6, -1, -1)]

    result = []
    for wday in order:
        amount = spend_by_wday[str(wday)]
        percent = (amount / total_amount * 100) if total_amount > 0 else 0
        height = (amount / max_amount * 100) if max_amount > 0 else 0
        name = sqlite_day_names[wday]
        result.append(
            {
                "label": name,
                "short": name[:3],
                "amount": amount,
                "amount_display": "{:,.2f}".format(amount),
                "percent": round(percent, 1),
                "height": round(height, 1),
                "is_today": wday == today_wday,
            }
        )

    return result


def get_top_expenses(user_id, limit=5, date_from=None, date_to=None):
    """Return list of {id, date, description, category, amount} sorted by amount DESC."""
    date_clause, date_params = _build_date_filter(date_from, date_to)
    params = [user_id] + date_params + [limit]

    conn = get_db()
    rows = conn.execute(
        "SELECT id, date, description, category, amount "
        "FROM expenses WHERE user_id = ? " + date_clause + " ORDER BY amount DESC, date DESC LIMIT ?",
        params,
    ).fetchall()
    conn.close()

    return [
        {
            "id": row["id"],
            "date": row["date"],
            "description": row["description"] or "",
            "category": row["category"],
            "amount": "{:,.2f}".format(row["amount"]),
        }
        for row in rows
    ]


def get_period_total(user_id, date_from, date_to):
    """Return float total for the period."""
    from datetime import date as date_type

    date_from = date_type.fromisoformat(date_from)
    date_to = date_type.fromisoformat(date_to)

    # Get previous period: the same number of days before date_from
    days_in_period = (date_to - date_from).days + 1

    # Previous period starts days_in_period days before date_from and ends on date_from - 1
    prev_date_to = date_from - __import__("datetime").timedelta(days=1)
    prev_date_from = prev_date_to - __import__("datetime").timedelta(days=days_in_period - 1)

    date_clause, date_params = _build_date_filter(
        prev_date_from.isoformat(), prev_date_to.isoformat()
    )
    params = [user_id] + date_params

    conn = get_db()
    row = conn.execute(
        "SELECT COALESCE(SUM(amount), 0) AS total "
        "FROM expenses WHERE user_id = ? " + date_clause,
        params,
    ).fetchone()
    conn.close()

    return float(row["total"])
