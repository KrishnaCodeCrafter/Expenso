import calendar
import sqlite3
from datetime import date, datetime

from flask import (
    Flask,
    abort,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash

from database.db import create_user, get_db, get_user_by_email, init_db, seed_db
from database.queries import (
    delete_expense_by_id,
    get_analytics_kpis,
    get_category_breakdown,
    get_expense_by_id,
    get_monthly_trend,
    get_period_total,
    get_recent_transactions,
    get_summary_stats,
    get_top_expenses,
    get_user_by_id,
    insert_expense,
    update_expense,
    get_weekday_spend,
)

app = Flask(__name__)
app.secret_key = "dev-secret-key"

CATEGORIES = [
    "Food",
    "Transport",
    "Bills",
    "Health",
    "Entertainment",
    "Shopping",
    "Other",
]

with app.app_context():
    init_db()
    seed_db()


def _parse_date(val):
    try:
        datetime.strptime(val, "%Y-%m-%d")
        return val
    except (ValueError, TypeError):
        return None


def _months_ago(today, n):
    m, y = today.month - n, today.year
    while m <= 0:
        m += 12
        y -= 1
    return date(y, m, 1).isoformat()


def _resolve_date_filter():
    """Read, validate and return (date_from, date_to, presets) for the current request."""
    today = date.today()
    date_from = _parse_date(request.args.get("date_from"))
    date_to = _parse_date(request.args.get("date_to"))

    if date_from and date_to and date_from > date_to:
        flash("Start date must be before end date.", "error")
        date_from = date_to = None

    presets = {
        "this_month": {
            "date_from": today.replace(day=1).isoformat(),
            "date_to": today.replace(
                day=calendar.monthrange(today.year, today.month)[1]
            ).isoformat(),
        },
        "last_3": {
            "date_from": _months_ago(today, 3),
            "date_to": today.isoformat(),
        },
        "last_6": {
            "date_from": _months_ago(today, 6),
            "date_to": today.isoformat(),
        },
    }
    return date_from, date_to, presets


# ------------------------------------------------------------------ #
# Routes                                                              #
# ------------------------------------------------------------------ #


@app.route("/")
def landing():
    if session.get("user_id"):
        return redirect(url_for("profile"))
    return render_template("landing.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if session.get("user_id"):
        return redirect(url_for("profile"))
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        if not all([name, email, password, confirm_password]):
            flash("All fields are required.", "error")
            return render_template("register.html")

        if password != confirm_password:
            flash("Passwords do not match.", "error")
            return render_template("register.html")

        try:
            create_user(name, email, password)
        except sqlite3.IntegrityError:
            flash("Email already registered.", "error")
            return render_template("register.html")

        flash("Account created! Please sign in.", "success")
        return redirect(url_for("login"))

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("user_id"):
        return redirect(url_for("profile"))
    if request.method == "POST":
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")

        user = get_user_by_email(email)
        if not user or not check_password_hash(user["password_hash"], password):
            flash("Invalid email or password.", "error")
            return render_template("login.html")

        session["user_id"] = user["id"]
        session["user_name"] = user["name"]
        return redirect(url_for("profile"))

    return render_template("login.html")


# ------------------------------------------------------------------ #
# Placeholder routes — students will implement these                  #
# ------------------------------------------------------------------ #


@app.route("/terms")
def terms():
    return render_template("terms.html")


@app.route("/privacy")
def privacy():
    return render_template("privacy.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("landing"))


@app.route("/profile")
def profile():
    if not session.get("user_id"):
        return redirect(url_for("login"))

    uid = session["user_id"]
    date_from, date_to, presets = _resolve_date_filter()

    return render_template(
        "profile.html",
        user=get_user_by_id(uid),
        stats=get_summary_stats(uid, date_from, date_to),
        expenses=get_recent_transactions(uid, date_from=date_from, date_to=date_to),
        categories=get_category_breakdown(uid, date_from, date_to),
        date_from=date_from,
        date_to=date_to,
        presets=presets,
    )


@app.route("/analytics")
def analytics():
    if not session.get("user_id"):
        return redirect(url_for("login"))

    uid = session["user_id"]
    date_from_str, date_to_str, presets = _resolve_date_filter()

    # Keep strings for query helpers; convert to date objects only for arithmetic
    if date_from_str and date_to_str:
        from datetime import date as date_type
        date_from = date_type.fromisoformat(date_from_str)
        date_to = date_type.fromisoformat(date_to_str)
    else:
        date_from = None
        date_to = None

    # Pass string versions to query helpers; use date objects for arithmetic
    kpis = get_analytics_kpis(uid, date_from_str, date_to_str)
    monthly = get_monthly_trend(uid, date_from_str, date_to_str)
    categories = get_category_breakdown(uid, date_from_str, date_to_str)
    weekdays = get_weekday_spend(uid, date_from_str, date_to_str)
    top_expenses = get_top_expenses(uid, 5, date_from_str, date_to_str)

    # Previous period comparison
    if date_from and date_to:
        from datetime import timedelta
        days_in_period = (date_to - date_from).days + 1
        prev_date_to = date_from - timedelta(days=1)
        prev_date_from = prev_date_to - timedelta(days=days_in_period - 1)
        # Convert back to iso strings for the query helper
        prev_total = get_period_total(uid, prev_date_from.isoformat(), prev_date_to.isoformat())
        has_prev_period = True
    else:
        prev_total = None
        has_prev_period = False

    return render_template(
        "analytics.html",
        kpis=kpis,
        monthly=monthly,
        categories=categories,
        weekdays=weekdays,
        top_expenses=top_expenses,
        date_from=date_from,
        date_to=date_to,
        presets=presets,
        prev_total=prev_total,
        has_prev_period=has_prev_period,
    )


@app.route("/expenses/add", methods=["GET", "POST"])
def add_expense():
    if not session.get("user_id"):
        return redirect(url_for("login"))

    today = date.today().isoformat()

    if request.method == "POST":
        amount_raw = request.form.get("amount", "").strip()
        category = request.form.get("category", "").strip()
        expense_date = request.form.get("date", "").strip()
        description = request.form.get("description", "").strip()

        try:
            amount = float(amount_raw)
            if amount <= 0:
                raise ValueError
        except ValueError:
            flash("Amount must be a positive number.", "error")
            return render_template(
                "add_expense.html",
                categories=CATEGORIES,
                form=request.form,
                today=today,
            )

        if category not in CATEGORIES:
            flash("Please select a valid category.", "error")
            return render_template(
                "add_expense.html",
                categories=CATEGORIES,
                form=request.form,
                today=today,
            )

        if not _parse_date(expense_date):
            flash("Please enter a valid date.", "error")
            return render_template(
                "add_expense.html",
                categories=CATEGORIES,
                form=request.form,
                today=today,
            )

        insert_expense(session["user_id"], amount, category, expense_date, description)
        flash("Expense added.", "success")
        return redirect(url_for("profile"))

    return render_template(
        "add_expense.html", categories=CATEGORIES, form={}, today=today
    )


@app.route("/expenses/<int:id>/edit", methods=["GET", "POST"])
def edit_expense(id):
    if not session.get("user_id"):
        return redirect(url_for("login"))

    expense = get_expense_by_id(id, session["user_id"])
    if expense is None:
        abort(404)

    if request.method == "GET":
        return render_template(
            "edit_expense.html",
            expense=expense,
            categories=CATEGORIES,
            form={},
        )

    amount_raw = request.form.get("amount", "").strip()
    category = request.form.get("category", "").strip()
    expense_date = request.form.get("date", "").strip()
    description = request.form.get("description", "").strip()

    try:
        amount = float(amount_raw)
        if amount <= 0:
            raise ValueError
    except ValueError:
        flash("Amount must be a positive number.", "error")
        return render_template(
            "edit_expense.html",
            expense=expense,
            categories=CATEGORIES,
            form=request.form,
        )

    if category not in CATEGORIES:
        flash("Please select a valid category.", "error")
        return render_template(
            "edit_expense.html",
            expense=expense,
            categories=CATEGORIES,
            form=request.form,
        )

    if not _parse_date(expense_date):
        flash("Please enter a valid date.", "error")
        return render_template(
            "edit_expense.html",
            expense=expense,
            categories=CATEGORIES,
            form=request.form,
        )

    update_expense(id, session["user_id"], amount, category, expense_date, description)
    flash("Expense updated.", "success")
    return redirect(url_for("profile"))


@app.route("/expenses/<int:id>/delete", methods=["POST"])
def delete_expense(id):
    if not session.get("user_id"):
        return redirect(url_for("login"))

    expense = get_expense_by_id(id, session["user_id"])
    if expense is None:
        abort(404)

    delete_expense_by_id(id, session["user_id"])
    return redirect(url_for("profile"))


if __name__ == "__main__":
    app.run(debug=True, port=5001)
