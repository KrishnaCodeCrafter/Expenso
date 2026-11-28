import sqlite3
import os
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import date, timedelta

# Database file path
DB_PATH = 'expense_tracker.db'

def get_db():
    """Get database connection with row_factory and foreign keys enabled."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys = ON')
    return conn

def init_db():
    """Initialize database tables."""
    conn = get_db()
    try:
        # Create users table
        conn.execute('''
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                created_at TEXT DEFAULT (datetime('now'))
            )
        ''')
        # Create expenses table
        conn.execute('''
            CREATE TABLE IF NOT EXISTS expenses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                amount REAL NOT NULL,
                category TEXT NOT NULL,
                date TEXT NOT NULL,
                description TEXT,
                created_at TEXT DEFAULT (datetime('now')),
                FOREIGN KEY (user_id) REFERENCES users (id)
            )
        ''')
        conn.commit()
    finally:
        conn.close()

def seed_db():
    """Seed database with sample data."""
    conn = get_db()
    try:
        # Check if users exist
        cursor = conn.execute('SELECT id FROM users LIMIT 1')
        if cursor.fetchone():
            return

        # Insert demo user
        password_hash = generate_password_hash('demo123')
        cursor = conn.execute(
            'INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)',
            ('Demo User', 'demo@expenso.com', password_hash)
        )
        user_id = cursor.lastrowid
        conn.commit()

        # Insert 8 sample expenses
        categories = ['Food', 'Transport', 'Bills', 'Health', 'Entertainment', 'Shopping', 'Other', 'Food']
        expenses = []
        today = date.today()

        for i, category in enumerate(categories):
            expense_date = (today - timedelta(days=i)).isoformat()
            expenses.append((user_id, 10.0 * (i + 1), category, expense_date, f'Sample expense {i+1}'))

        conn.executemany('''
            INSERT INTO expenses (user_id, amount, category, date, description)
            VALUES (?, ?, ?, ?, ?)
        ''', expenses)
        conn.commit()
    finally:
        conn.close()

def create_user(name: str, email: str, password: str):
    """Create a new user. Returns (success: bool, error_message: str | None)."""
    password_hash = generate_password_hash(password)
    conn = get_db()
    try:
        conn.execute(
            'INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)',
            (name, email, password_hash)
        )
        conn.commit()
        return True, None
    except sqlite3.IntegrityError as e:
        if 'UNIQUE constraint failed: users.email' in str(e):
            return False, 'An account with this email already exists.'
        return False, 'A database error occurred.'
    finally:
        conn.close()


def verify_user(email: str, password: str):
    """Verify user credentials. Returns user dict (id, name, email) on success, None on failure."""
    conn = get_db()
    try:
        cursor = conn.execute(
            'SELECT id, name, email, password_hash FROM users WHERE email = ?',
            (email.lower(),)
        )
        user = cursor.fetchone()
        if user and check_password_hash(user['password_hash'], password):
            return {'id': user['id'], 'name': user['name'], 'email': user['email']}
        return None
    finally:
        conn.close()


def create_expense(user_id: int, amount: float, category: str, date: str, description: str = ''):
    """Create a new expense. Returns new expense ID on success, None on failure."""
    conn = get_db()
    try:
        cursor = conn.execute(
            'INSERT INTO expenses (user_id, amount, category, date, description) VALUES (?, ?, ?, ?, ?)',
            (user_id, amount, category, date, description)
        )
        conn.commit()
        return cursor.lastrowid
    except sqlite3.Error:
        return None
    finally:
        conn.close()


def get_recent_expenses(user_id: int, limit: int = 5):
    """Get recent expenses for a user. Returns list of expense dicts."""
    conn = get_db()
    try:
        cursor = conn.execute(
            '''SELECT id, amount, category, date, description
               FROM expenses WHERE user_id = ?
               ORDER BY date DESC, id DESC LIMIT ?''',
            (user_id, limit)
        )
        rows = cursor.fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def get_expenses_by_category(user_id: int):
    """Get aggregated expenses by category. Returns list of dicts with category and total."""
    conn = get_db()
    try:
        cursor = conn.execute(
            '''SELECT category, COUNT(*) as count, COALESCE(SUM(amount), 0) as total
               FROM expenses WHERE user_id = ?
               GROUP BY category ORDER BY total DESC''',
            (user_id,)
        )
        rows = cursor.fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def get_monthly_totals(user_id: int, months: int = 6):
    """Get monthly spending totals for the last N months. Returns list of dicts with month and total."""
    conn = get_db()
    try:
        cursor = conn.execute(
            '''SELECT strftime('%Y-%m', date) as month, COALESCE(SUM(amount), 0) as total
               FROM expenses WHERE user_id = ?
               AND date >= date('now', ? || ' months')
               GROUP BY month ORDER BY month''',
            (user_id, f'-{months}')
        )
        rows = cursor.fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def get_dashboard_stats(user_id: int):
    """Get combined stats for dashboard. Returns dict with counts and totals."""
    conn = get_db()
    try:
        # Total expenses and total amount
        cursor = conn.execute(
            '''SELECT COUNT(*) as expense_count, COALESCE(SUM(amount), 0) as total_amount
               FROM expenses WHERE user_id = ?''',
            (user_id,)
        )
        total_row = cursor.fetchone()

        # This month's expenses
        cursor = conn.execute(
            '''SELECT COUNT(*) as month_count, COALESCE(SUM(amount), 0) as month_total
               FROM expenses WHERE user_id = ?
               AND strftime('%Y-%m', date) = strftime('%Y-%m', 'now')''',
            (user_id,)
        )
        month_row = cursor.fetchone()

        expense_count = total_row['expense_count'] if total_row else 0
        total_amount = total_row['total_amount'] if total_row else 0.0
        month_count = month_row['month_count'] if month_row else 0
        month_total = month_row['month_total'] if month_row else 0.0
        avg_expense = total_amount / expense_count if expense_count > 0 else 0.0

        return {
            'expense_count': expense_count,
            'total_amount': total_amount,
            'month_count': month_count,
            'month_total': month_total,
            'avg_expense': avg_expense
        }
    finally:
        conn.close()


def get_user_by_id(user_id: int):
    """Get user details by ID. Returns user dict (id, name, email, created_at) or None."""
    conn = get_db()
    try:
        cursor = conn.execute(
            'SELECT id, name, email, created_at FROM users WHERE id = ?',
            (user_id,)
        )
        user = cursor.fetchone()
        if user:
            return {'id': user['id'], 'name': user['name'], 'email': user['email'], 'created_at': user['created_at']}
        return None
    finally:
        conn.close()


def get_user_stats(user_id: int):
    """Get user expense statistics. Returns dict with expense_count and total_amount."""
    conn = get_db()
    try:
        cursor = conn.execute(
            'SELECT COUNT(*) as expense_count, COALESCE(SUM(amount), 0) as total_amount FROM expenses WHERE user_id = ?',
            (user_id,)
        )
        row = cursor.fetchone()
        if row:
            return {'expense_count': row['expense_count'], 'total_amount': row['total_amount']}
        return {'expense_count': 0, 'total_amount': 0.0}
    finally:
        conn.close()


def delete_expense(user_id: int, expense_id: int):
    """Delete an expense. Returns True on success, False on failure."""
    conn = get_db()
    try:
        cursor = conn.execute(
            'DELETE FROM expenses WHERE id = ? AND user_id = ?',
            (expense_id, user_id)
        )
        conn.commit()
        return cursor.rowcount > 0
    except sqlite3.Error:
        return False
    finally:
        conn.close()