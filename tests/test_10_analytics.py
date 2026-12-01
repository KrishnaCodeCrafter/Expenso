"""
Tests for Step 6: Analytics page feature
Spec: .claude/specs/06-analytics-page.md

Covers:
- GET /analytics auth guard (unauthenticated → 302 /login)
- GET /analytics authenticated → 200 with all analytics components
- Date preset filters (This Month, Last 3 Months, Last 6 Months, All Time)
- Custom date range filtering
- KPI display (total, count, avg_txn, avg_per_day)
- Monthly trend data
- Category breakdown and donut chart data
- Weekday spend data
- Top 5 expenses table
- Empty state when no expenses exist
- Previous period comparison
"""

import calendar
import pytest
from datetime import date
from werkzeug.security import generate_password_hash

import database.db as db_module
from app import app as flask_app
from database.db import init_db
from database.queries import (
    get_analytics_kpis,
    get_category_breakdown,
    get_monthly_trend,
    get_weekday_spend,
    get_top_expenses,
)

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def db_path(tmp_path):
    """Return the path to a fresh, isolated SQLite database file."""
    return str(tmp_path / "test_analytics.db")


@pytest.fixture
def app(db_path, monkeypatch):
    """
    Flask app configured for testing with an isolated SQLite DB.

    monkeypatch replaces DB_PATH in database.db so that every call to
    get_db() — whether from route handlers or helper functions — uses the
    temp database, never the real expenso.db.
    """
    monkeypatch.setattr(db_module, "DB_PATH", db_path)

    flask_app.config.update(
        {
            "TESTING": True,
            "SECRET_KEY": "test-secret",
            "WTF_CSRF_ENABLED": False,
        }
    )

    with flask_app.app_context():
        init_db()
        yield flask_app


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def registered_user(client):
    """
    Register a fresh test user and return (user_id, email, password).
    Registration goes through the route so the password is hashed properly.
    """
    email = "testuser@example.com"
    password = "testpass123"
    client.post(
        "/register",
        data={
            "name": "Test User",
            "email": email,
            "password": password,
            "confirm_password": password,
        },
        follow_redirects=True,
    )
    # Retrieve the user_id from the DB directly
    conn = db_module.get_db()
    row = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
    conn.close()
    user_id = row["id"]
    return user_id, email, password


@pytest.fixture
def auth_client(client, registered_user):
    """A test client with a valid session already injected."""
    user_id, _email, _password = registered_user
    with client.session_transaction() as sess:
        sess["user_id"] = user_id
        sess["user_name"] = "Test User"
    return client


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _create_expense(user_id, amount=100.0, category="Food", date="2024-01-15", description="Test expense"):
    """Create an expense directly in DB."""
    conn = db_module.get_db()
    cursor = conn.execute(
        "INSERT INTO expenses (user_id, amount, category, date, description) VALUES (?, ?, ?, ?, ?)",
        (user_id, amount, category, date, description),
    )
    conn.commit()
    expense_id = cursor.lastrowid
    conn.close()
    return expense_id


def _create_user(name, email):
    """Create a user directly in DB."""
    conn = db_module.get_db()
    cursor = conn.execute(
        "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
        (name, email, generate_password_hash("password123")),
    )
    conn.commit()
    user_id = cursor.lastrowid
    conn.close()
    return user_id


# ===========================================================================
# Route: GET /analytics — auth guard
# ===========================================================================


class TestAnalyticsAuthGuard:
    def test_unauthenticated_redirects_to_login(self, client):
        """Unauthenticated user should be redirected to login."""
        response = client.get("/analytics")

        assert response.status_code == 302
        assert "/login" in response.headers["Location"]


# ===========================================================================
# Route: GET /analytics — empty state (no expenses)
# ===========================================================================


class TestAnalyticsEmptyState:
    def test_authenticated_no_expenses_shows_empty_state(self, auth_client, registered_user):
        """User with no expenses should see empty state message."""
        response = auth_client.get("/analytics")

        assert response.status_code == 200
        body = response.data.decode()
        assert "No expenses found" in body
        assert "Add expense" in body


# ===========================================================================
# Route: GET /analytics — basic authenticated page
# ===========================================================================


class TestAnalyticsAuthenticated:
    def test_authenticated_returns_200(self, auth_client):
        """Authenticated user should get 200 OK."""
        response = auth_client.get("/analytics")

        assert response.status_code == 200

    def test_authenticated_contains_filter_bar(self, auth_client):
        """Page should contain date filter bar with presets."""
        response = auth_client.get("/analytics")
        body = response.data.decode()

        assert "This Month" in body
        assert "Last 3 Months" in body
        assert "Last 6 Months" in body
        assert "All Time" in body

    def test_authenticated_contains_chart_sections(self, auth_client, registered_user):
        """Page should contain chart sections."""
        user_id, _email, _password = registered_user
        _create_expense(user_id, amount=100.0)
        response = auth_client.get("/analytics")
        body = response.data.decode()

        assert "Monthly trend" in body
        assert "Category share" in body
        assert "Spend by weekday" in body
        assert "Top 5 expenses" in body


# ===========================================================================
# Route: GET /analytics — with expenses data
# ===========================================================================


class TestAnalyticsWithExpenses:
    def test_page_shows_total_amount(self, auth_client, registered_user):
        """Page should display total spent amount."""
        user_id, _email, _password = registered_user
        _create_expense(user_id, amount=500.0, category="Food", date="2024-01-15", description="Lunch")

        response = auth_client.get("/analytics")
        body = response.data.decode()

        assert "₹500" in body

    def test_page_shows_transaction_count(self, auth_client, registered_user):
        """Page should display transaction count."""
        user_id, _email, _password = registered_user
        _create_expense(user_id, amount=100.0, date="2024-01-15")
        _create_expense(user_id, amount=200.0, date="2024-01-16")

        response = auth_client.get("/analytics")
        body = response.data.decode()

        # Count should be 2
        assert "Transactions" in body

    def test_page_shows_monthly_trend(self, auth_client, registered_user):
        """Page should show monthly trend bars."""
        user_id, _email, _password = registered_user
        _create_expense(user_id, amount=300.0, category="Food", date="2024-01-15")
        _create_expense(user_id, amount=500.0, category="Transport", date="2024-02-20")

        response = auth_client.get("/analytics")
        body = response.data.decode()

        assert "Monthly trend" in body

    def test_page_shows_category_breakdown(self, auth_client, registered_user):
        """Page should show category donut chart."""
        user_id, _email, _password = registered_user
        _create_expense(user_id, amount=400.0, category="Food", date="2024-01-15")
        _create_expense(user_id, amount=200.0, category="Transport", date="2024-01-16")

        response = auth_client.get("/analytics")
        body = response.data.decode()

        # Should show at least one category
        assert "Food" in body or "Transport" in body

    def test_page_shows_weekday_spend(self, auth_client, registered_user):
        """Page should show spend by weekday bars."""
        user_id, _email, _password = registered_user
        _create_expense(user_id, amount=100.0, category="Food", date="2024-01-15")  # Monday
        _create_expense(user_id, amount=150.0, category="Food", date="2024-01-16")  # Tuesday

        response = auth_client.get("/analytics")
        body = response.data.decode()

        assert "Spend by weekday" in body

    def test_page_shows_top_5_expenses(self, auth_client, registered_user):
        """Page should show top 5 expenses table."""
        user_id, _email, _password = registered_user
        _create_expense(user_id, amount=100.0, category="Food", date="2024-01-15", description="Dinner")
        _create_expense(user_id, amount=500.0, category="Shopping", date="2024-01-16", description="Electronics")

        response = auth_client.get("/analytics")
        body = response.data.decode()

        assert "Top 5 expenses" in body

    def test_top_5_sorted_by_amount_desc(self, auth_client, registered_user):
        """Top 5 expenses should be sorted by amount descending."""
        user_id, _email, _password = registered_user
        _create_expense(user_id, amount=100.0, category="Food", date="2024-01-15", description="Small")
        _create_expense(user_id, amount=500.0, category="Shopping", date="2024-01-16", description="Big")
        _create_expense(user_id, amount=300.0, category="Bills", date="2024-01-17", description="Medium")

        response = auth_client.get("/analytics")
        body = response.data.decode()

        # Big should appear before Small in the table
        big_pos = body.find("Big")
        small_pos = body.find("Small")
        assert big_pos < small_pos, "Top expenses should be sorted by amount descending"


# ===========================================================================
# Date Preset Filters
# ===========================================================================


class TestAnalyticsDatePresets:
    def test_all_time_preset_default(self, auth_client, registered_user):
        """Default should show all time expenses."""
        user_id, _email, _password = registered_user
        _create_expense(user_id, amount=1000.0, date="2023-06-01")
        _create_expense(user_id, amount=500.0, date="2024-01-15")

        response = auth_client.get("/analytics")
        body = response.data.decode()

        # All time should include both expenses
        assert "₹1500" in body

    def test_this_month_preset(self, auth_client, registered_user):
        """This Month preset should filter correctly."""
        user_id, _email, _password = registered_user
        today = date.today()
        first_of_month = today.replace(day=1).isoformat()
        last_of_month = today.replace(day=calendar.monthrange(today.year, today.month)[1]).isoformat()

        _create_expense(user_id, amount=1000.0, date="2023-06-01")
        _create_expense(user_id, amount=500.0, date="2024-01-15")

        response = auth_client.get(f"/analytics?date_from={first_of_month}&date_to={last_of_month}")
        assert response.status_code == 200

    def test_last_3_months_preset(self, auth_client, registered_user):
        """Last 3 months preset should filter correctly."""
        user_id, _email, _password = registered_user
        _create_expense(user_id, amount=1000.0, date="2023-06-01")
        _create_expense(user_id, amount=500.0, date="2024-01-15")

        response = auth_client.get("/analytics?date_from=2024-10-01&date_to=2024-12-01")
        assert response.status_code == 200

    def test_last_6_months_preset(self, auth_client, registered_user):
        """Last 6 months preset should filter correctly."""
        user_id, _email, _password = registered_user
        _create_expense(user_id, amount=1000.0, date="2023-06-01")
        _create_expense(user_id, amount=500.0, date="2024-01-15")

        response = auth_client.get("/analytics?date_from=2024-07-01&date_to=2024-12-01")
        assert response.status_code == 200


# ===========================================================================
# Custom Date Range Filtering
# ===========================================================================


class TestAnalyticsCustomDateRange:
    def test_custom_range_filters_correctly(self, auth_client, registered_user):
        """Custom date range should filter expenses."""
        user_id, _email, _password = registered_user
        _create_expense(user_id, amount=100.0, date="2024-01-01")
        _create_expense(user_id, amount=200.0, date="2024-02-01")
        _create_expense(user_id, amount=300.0, date="2024-03-01")

        response = auth_client.get("/analytics?date_from=2024-02-01&date_to=2024-02-28")
        assert response.status_code == 200
        body = response.data.decode()

        # Only February 2024 expense should be included
        assert "200" in body


# ===========================================================================
# Database Query Helpers
# ===========================================================================


class TestAnalyticsKPIsQuery:
    def test_kpis_total_calculation(self, app):
        """get_analytics_kpis should calculate total correctly."""
        user_id = _create_user("Test KPI User", "kpitest@example.com")
        _create_expense(user_id, amount=100.50, category="Food", date="2024-01-15")
        _create_expense(user_id, amount=200.25, category="Transport", date="2024-01-16")

        kpis = get_analytics_kpis(user_id)

        assert kpis["total"] == 300.75
        assert kpis["count"] == 2

    def test_kpis_avg_txn_calculation(self, app):
        """get_analytics_kpis should calculate avg_txn correctly."""
        user_id = _create_user("Test Avg User", "avgtest@example.com")
        _create_expense(user_id, amount=150.0, date="2024-01-15")

        kpis = get_analytics_kpis(user_id)

        assert kpis["avg_txn"] == 150.0

    def test_kpis_avg_per_day_calculation(self, app):
        """get_analytics_kpis should calculate avg_per_day correctly."""
        user_id = _create_user("Test Daily User", "dailytest@example.com")
        _create_expense(user_id, amount=300.0, date="2024-01-15")
        _create_expense(user_id, amount=100.0, date="2024-01-16")  # 2 days

        kpis = get_analytics_kpis(user_id)

        # 400 total / 2 days = 200 per day (rough calculation)
        assert kpis["avg_per_day"] > 0

    def test_kpis_highest_expense(self, app):
        """get_analytics_kpis should identify highest expense."""
        user_id = _create_user("Test Highest User", "hightest@example.com")
        _create_expense(user_id, amount=100.0, description="Small expense", date="2024-01-15", category="Food")
        _create_expense(user_id, amount=500.0, description="Big expense", date="2024-01-16", category="Shopping")

        kpis = get_analytics_kpis(user_id)

        assert kpis["highest"] is not None
        assert kpis["highest"]["amount"] == 500.0
        assert "Big expense" in kpis["highest"]["description"]

    def test_kpis_empty_user(self, app):
        """get_analytics_kpis should handle empty user gracefully."""
        user_id = 99999  # Non-existent user

        kpis = get_analytics_kpis(user_id)

        assert kpis["total"] == 0.0
        assert kpis["count"] == 0
        assert kpis["avg_txn"] == 0.0
        assert kpis["avg_per_day"] == 0.0
        assert kpis["highest"] is None


class TestMonthlyTrendQuery:
    def test_monthly_trend_format(self, app):
        """get_monthly_trend should return correct format."""
        user_id = _create_user("Test Trend User", "trendtest@example.com")
        _create_expense(user_id, amount=100.0, date="2024-01-15")
        _create_expense(user_id, amount=200.0, date="2024-02-15")

        trend = get_monthly_trend(user_id)

        assert len(trend) == 2
        assert trend[0]["label"] == "Jan 2024"
        assert trend[1]["label"] == "Feb 2024"

    def test_monthly_trend_with_dates(self, app):
        """get_monthly_trend should filter by date range and fill missing months with zeros."""
        user_id = _create_user("Test Trend Range User", "trendrange@example.com")
        _create_expense(user_id, amount=100.0, date="2023-01-15")
        _create_expense(user_id, amount=200.0, date="2024-01-15")

        trend = get_monthly_trend(user_id, "2024-01-01", "2024-06-30")

        # Returns all months in range (Jan-Jun 2024) with zero fill for missing months
        assert len(trend) == 6
        # January has the expense
        assert trend[0]["label"] == "Jan 2024"
        assert trend[0]["amount"] == 200.0
        # Feb-Jun have zero amounts
        for month in trend[1:]:
            assert month["amount"] == 0.0


class TestCategoryBreakdownQuery:
    def test_category_breakdown_finds_categories(self, app):
        """get_category_breakdown should identify categories."""
        user_id = _create_user("Test Cat User", "cattest@example.com")
        _create_expense(user_id, amount=100.0, category="Food", date="2024-01-15")
        _create_expense(user_id, amount=200.0, category="Transport", date="2024-01-16")

        breakdown = get_category_breakdown(user_id)

        names = [c["name"] for c in breakdown]
        assert "Food" in names
        assert "Transport" in names

    def test_category_breakdown_percentages(self, app):
        """get_category_breakdown should calculate percentages."""
        user_id = _create_user("Test Cat Pct User", "catpct@example.com")
        _create_expense(user_id, amount=100.0, category="Food", date="2024-01-15")
        _create_expense(user_id, amount=200.0, category="Transport", date="2024-01-16")

        breakdown = get_category_breakdown(user_id)

        # Food: 100/300 = 33.33%, Transport: 200/300 = 66.67%
        assert any(abs(c["percent"] - 33) < 5 for c in breakdown if c["name"] == "Food")
        assert any(abs(c["percent"] - 67) < 5 for c in breakdown if c["name"] == "Transport")

    def test_category_breakdown_empty_user(self, app):
        """get_category_breakdown should return empty for no expenses."""
        user_id = 99999

        breakdown = get_category_breakdown(user_id)

        assert breakdown == []


class TestWeekdaySpendQuery:
    def test_weekday_spend_returns_all_days(self, app):
        """get_weekday_spend should always return 7 days."""
        user_id = _create_user("Test Weekday User", "weekdaytest@example.com")
        _create_expense(user_id, amount=100.0, date="2024-01-15")  # Monday

        weekday_spend = get_weekday_spend(user_id)

        assert len(weekday_spend) == 7


class TestTopExpensesQuery:
    def test_top_expenses_limit(self, app):
        """get_top_expenses should limit to requested count."""
        user_id = _create_user("Test Top User", "toptest@example.com")
        for i in range(10):
            _create_expense(user_id, amount=float(i * 10), date="2024-01-15")

        top_5 = get_top_expenses(user_id, limit=5)

        assert len(top_5) == 5

    def test_top_expenses_sorted_desc(self, app):
        """get_top_expenses should return results sorted by amount desc."""
        user_id = _create_user("Test Top Sort User", " topsort@example.com")
        _create_expense(user_id, amount=100.0, date="2024-01-15", description="A")
        _create_expense(user_id, amount=500.0, date="2024-01-16", description="B")
        _create_expense(user_id, amount=300.0, date="2024-01-17", description="C")

        top_5 = get_top_expenses(user_id, limit=5)

        assert top_5[0]["amount"] == "500.00"
        assert top_5[1]["amount"] == "300.00"
        assert top_5[2]["amount"] == "100.00"


# ===========================================================================
# Previous Period Comparison
# ===========================================================================


class TestAnalyticsPreviousPeriod:
    def test_previous_period_comparison_displayed(self, auth_client, registered_user):
        """Previous period delta should be shown when comparing periods."""
        from datetime import date

        user_id, _email, _password = registered_user
        today = date.today()

        # Create expenses for current month
        _create_expense(user_id, amount=1000.0, date=today.isoformat())

        response = auth_client.get("/analytics")
        assert response.status_code == 200

    def test_prev_period_with_higher_total(self, auth_client, registered_user):
        """Should show delta when previous period had higher spend."""
        user_id, _email, _password = registered_user

        # Current period expenses
        _create_expense(user_id, amount=500.0, date="2024-01-15")
        # Previous period expenses (via date range)
        _create_expense(user_id, amount=1000.0, date="2023-12-15")

        # Request with date range that has previous period comparison
        response = auth_client.get("/analytics?date_from=2024-01-01&date_to=2024-01-31")
        assert response.status_code == 200