from flask import Flask, render_template, request, redirect, url_for, session, flash
import os
from datetime import date
from database.db import (
    init_db, seed_db, create_user, verify_user, get_db,
    get_user_by_id, get_user_stats, create_expense,
    get_recent_expenses, get_expenses_by_category,
    get_monthly_totals, get_dashboard_stats, delete_expense
)

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'dev-key-for-expenso')

# Initialize database on startup
with app.app_context():
    init_db()
    seed_db()


# ------------------------------------------------------------------ #
# Routes                                                              #
# ------------------------------------------------------------------ #

@app.route("/")
def landing():
    if 'user_id' in session:
        # Show dashboard for authenticated users
        stats = get_dashboard_stats(session['user_id'])
        recent = get_recent_expenses(session['user_id'], 5)
        return render_template("dashboard.html", stats=stats, recent=recent, user_name=session.get('user_name'))
    return render_template("landing.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if 'user_id' in session:
        return redirect(url_for("profile"))

    if request.method == "GET":
        return render_template("register.html")

    # POST request
    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")
    confirm_password = request.form.get("confirm_password", "")

    # Basic validation
    if not name:
        return render_template("register.html", error="Full name is required.")
    if not email or "@" not in email:
        return render_template("register.html", error="Please enter a valid email address.")
    if not password:
        return render_template("register.html", error="Password is required.")
    if len(password) < 8:
        return render_template("register.html", error="Password must be at least 8 characters.")

    success, error = create_user(name, email, password)
    if success:
        return redirect(url_for("login", registered=1))
    return render_template("register.html", error=error)


@app.route("/login", methods=["GET", "POST"])
def login():
    if 'user_id' in session:
        return redirect(url_for("profile"))

    registered = request.args.get("registered") == "1"
    if request.method == "GET":
        return render_template("login.html", registered=registered)

    # POST request - process login
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")

    # Validation
    if not email:
        flash("Email is required.", "error")
        return render_template("login.html")
    if not password:
        flash("Password is required.", "error")
        return render_template("login.html")

    # Verify credentials
    user = verify_user(email, password)
    if user:
        session['user_id'] = user['id']
        session['user_name'] = user['name']
        session['user_email'] = user['email']
        flash("Welcome back!", "success")
        return redirect(url_for("profile"))

    # Check if email exists
    conn = get_db()
    try:
        cursor = conn.execute('SELECT id FROM users WHERE email = ?', (email,))
        if cursor.fetchone():
            flash("Invalid password.", "error")
        else:
            flash("No account found with this email.", "error")
    finally:
        conn.close()

    return render_template("login.html")


@app.route("/terms")
def terms():
    return render_template("terms.html")


@app.route("/privacy")
def privacy():
    return render_template("privacy.html")


# ------------------------------------------------------------------ #
# Authenticated routes                                               #
# ------------------------------------------------------------------ #

@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("Logged out successfully.", "success")
    return redirect(url_for("landing"))


@app.route("/profile")
def profile():
    if 'user_id' not in session:
        flash("Please sign in to access your profile.", "error")
        return redirect(url_for("login"))

    user = get_user_by_id(session['user_id'])
    stats = get_user_stats(session['user_id'])

    if not user:
        flash("User not found.", "error")
        return redirect(url_for("login"))

    return render_template("profile.html", user=user, stats=stats)


@app.route("/expenses/add", methods=["GET", "POST"])
def add_expense():
    if 'user_id' not in session:
        flash("Please sign in to add expenses.", "error")
        return redirect(url_for("login"))

    # Fixed categories from Step 1
    categories = ['Food', 'Transport', 'Bills', 'Health', 'Entertainment', 'Shopping', 'Other']

    if request.method == "GET":
        today = date.today().isoformat()
        return render_template("add_expense.html", categories=categories, today=today)

    # POST request - process expense creation
    amount = request.form.get("amount", "").strip()
    category = request.form.get("category", "").strip()
    expense_date = request.form.get("date", "").strip()
    description = request.form.get("description", "").strip()

    # Validation
    errors = []
    if not amount:
        errors.append("Amount is required.")
    else:
        try:
            amount_val = float(amount)
            if amount_val <= 0:
                errors.append("Amount must be greater than 0.")
        except ValueError:
            errors.append("Amount must be a valid number.")

    if not category:
        errors.append("Category is required.")
    elif category not in categories:
        errors.append("Invalid category selected.")

    if not expense_date:
        errors.append("Date is required.")
    else:
        try:
            # Check if date is not in the future
            from datetime import datetime
            expense_dt = datetime.strptime(expense_date, '%Y-%m-%d').date()
            if expense_dt > date.today():
                errors.append("Date cannot be in the future.")
        except ValueError:
            errors.append("Invalid date format.")

    if errors:
        return render_template("add_expense.html",
                               categories=categories,
                               today=date.today().isoformat(),
                               errors=errors,
                               form_data=request.form)

    # Create expense
    expense_id = create_expense(
        session['user_id'],
        float(amount),
        category,
        expense_date,
        description
    )

    if expense_id:
        flash("Expense added successfully!", "success")
        return redirect(url_for("landing"))
    else:
        flash("Failed to add expense. Please try again.", "error")
        return render_template("add_expense.html",
                               categories=categories,
                               today=date.today().isoformat(),
                               errors=["Database error occurred."],
                               form_data=request.form)


@app.route("/dashboard")
def dashboard():
    if 'user_id' not in session:
        flash("Please sign in to view analytics.", "error")
        return redirect(url_for("login"))

    # Get all data for analytics
    stats = get_dashboard_stats(session['user_id'])
    by_category = get_expenses_by_category(session['user_id'])
    monthly = get_monthly_totals(session['user_id'], 6)
    recent = get_recent_expenses(session['user_id'], 10)

    return render_template("analytics.html",
                           stats=stats,
                           by_category=by_category,
                           monthly=monthly,
                           recent=recent,
                           user_name=session.get('user_name'))


@app.route("/expenses/<int:id>/edit", methods=["GET", "POST"])
def edit_expense(id):
    if 'user_id' not in session:
        flash("Please sign in to edit expenses.", "error")
        return redirect(url_for("login"))

    # Get the expense to verify ownership
    conn = get_db()
    try:
        cursor = conn.execute(
            'SELECT id, amount, category, date, description FROM expenses WHERE id = ? AND user_id = ?',
            (id, session['user_id'])
        )
        expense = cursor.fetchone()
    finally:
        conn.close()

    if not expense:
        flash("Expense not found.", "error")
        return redirect(url_for("landing"))

    categories = ['Food', 'Transport', 'Bills', 'Health', 'Entertainment', 'Shopping', 'Other']

    if request.method == "GET":
        return render_template("edit_expense.html", expense=expense, categories=categories)

    # POST request - update expense
    from datetime import datetime

    amount = request.form.get("amount", "").strip()
    category = request.form.get("category", "").strip()
    expense_date = request.form.get("date", "").strip()
    description = request.form.get("description", "").strip()

    # Validation
    errors = []
    if not amount:
        errors.append("Amount is required.")
    else:
        try:
            amount_val = float(amount)
            if amount_val <= 0:
                errors.append("Amount must be greater than 0.")
        except ValueError:
            errors.append("Amount must be a valid number.")

    if not category:
        errors.append("Category is required.")

    if not expense_date:
        errors.append("Date is required.")
    else:
        try:
            expense_dt = datetime.strptime(expense_date, '%Y-%m-%d').date()
            if expense_dt > date.today():
                errors.append("Date cannot be in the future.")
        except ValueError:
            errors.append("Invalid date format.")

    if errors:
        return render_template("edit_expense.html",
                               expense=dict(expense),
                               categories=categories,
                               errors=errors,
                               form_data=request.form)

    # Update expense
    conn = get_db()
    try:
        conn.execute(
            'UPDATE expenses SET amount = ?, category = ?, date = ?, description = ? WHERE id = ? AND user_id = ?',
            (float(amount), category, expense_date, description, id, session['user_id'])
        )
        conn.commit()
        flash("Expense updated successfully!", "success")
        return redirect(url_for("landing"))
    except sqlite3.Error:
        flash("Failed to update expense. Please try again.", "error")
        return render_template("edit_expense.html",
                               expense=dict(expense),
                               categories=categories,
                               errors=["Database error occurred."],
                               form_data=request.form)
    finally:
        conn.close()


@app.route("/expenses/<int:id>/delete", methods=["POST"])
def delete_expense_route(id):
    if 'user_id' not in session:
        flash("Please sign in to delete expenses.", "error")
        return redirect(url_for("login"))

    if delete_expense(session['user_id'], id):
        flash("Expense deleted successfully!", "success")
    else:
        flash("Expense not found or could not be deleted.", "error")

    return redirect(url_for("landing"))


if __name__ == "__main__":
    app.run(debug=True, port=5001)