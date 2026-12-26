import csv
import io
import os
import sqlite3
from datetime import date
from functools import wraps
from flask import (
    Flask,
    Response,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "spendwise-dev-secret-change-in-prod")
DB_PATH = "database.db"


# ---------------------------------------------------------
# 1. Database Setup (2 Tables: users + expenses)
# ---------------------------------------------------------
def get_db():
    """Opens a connection to SQLite and lets us access columns by name."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    """Creates 'users' and 'expenses' tables if they don't already exist."""
    with get_db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS expenses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                amount REAL NOT NULL,
                category TEXT NOT NULL,
                expense_date TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
            )
        """)


# ---------------------------------------------------------
# 2. Auth Helper Decorator
# ---------------------------------------------------------
def login_required(fn):
    """Blocks access to API routes unless the user is logged in."""
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            return jsonify({"error": "Please log in first."}), 401
        return fn(*args, **kwargs)
    return wrapper


# ---------------------------------------------------------
# 3. Page Routes
# ---------------------------------------------------------
@app.route("/")
def home():
    """Shows dashboard if logged in, otherwise the login/register page."""
    if "user_id" not in session:
        return render_template("auth.html")
    return render_template("index.html", username=session.get("username", "User"))


# ---------------------------------------------------------
# 4. Authentication API Routes
# ---------------------------------------------------------
@app.route("/api/register", methods=["POST"])
def register():
    """Creates a new user account with a hashed password."""
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip().lower()
    password = data.get("password") or ""

    if len(username) < 3:
        return jsonify({"error": "Username must be at least 3 characters."}), 400
    if len(password) < 4:
        return jsonify({"error": "Password must be at least 4 characters."}), 400

    password_hash = generate_password_hash(password)

    try:
        with get_db() as conn:
            cursor = conn.execute(
                "INSERT INTO users (username, password_hash) VALUES (?, ?)",
                (username, password_hash),
            )
            user_id = cursor.lastrowid
    except sqlite3.IntegrityError:
        return jsonify({"error": "That username is already taken."}), 409

    session["user_id"] = user_id
    session["username"] = username
    return jsonify({"message": "Account created!", "username": username}), 201


@app.route("/api/login", methods=["POST"])
def login():
    """Checks username + hashed password and starts a session."""
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip().lower()
    password = data.get("password") or ""

    with get_db() as conn:
        user = conn.execute(
            "SELECT id, username, password_hash FROM users WHERE username = ?",
            (username,),
        ).fetchone()

    if not user or not check_password_hash(user["password_hash"], password):
        return jsonify({"error": "Invalid username or password."}), 401

    session["user_id"] = user["id"]
    session["username"] = user["username"]
    return jsonify({"message": "Logged in!", "username": user["username"]}), 200


@app.route("/logout")
def logout():
    """Clears the user's session and sends them back to login."""
    session.clear()
    return redirect(url_for("home"))


# ---------------------------------------------------------
# 5. Expenses API Routes (Filtering, Totals & CSV Export)
# ---------------------------------------------------------
@app.route("/api/expenses", methods=["GET"])
@login_required
def get_expenses():
    """Returns the logged-in user's expenses (optionally filtered by category) + total."""
    user_id = session["user_id"]
    category = (request.args.get("category") or "").strip()

    with get_db() as conn:
        if category and category != "All":
            rows = conn.execute(
                """SELECT id, title, amount, category, expense_date
                   FROM expenses
                   WHERE user_id = ? AND category = ?
                   ORDER BY expense_date DESC, id DESC""",
                (user_id, category),
            ).fetchall()
            total_row = conn.execute(
                "SELECT COALESCE(SUM(amount), 0) AS total FROM expenses WHERE user_id = ? AND category = ?",
                (user_id, category),
            ).fetchone()
        else:
            rows = conn.execute(
                """SELECT id, title, amount, category, expense_date
                   FROM expenses
                   WHERE user_id = ?
                   ORDER BY expense_date DESC, id DESC""",
                (user_id,),
            ).fetchall()
            total_row = conn.execute(
                "SELECT COALESCE(SUM(amount), 0) AS total FROM expenses WHERE user_id = ?",
                (user_id,),
            ).fetchone()

        by_category_rows = conn.execute(
            """SELECT category, ROUND(SUM(amount), 2) AS total
               FROM expenses
               WHERE user_id = ?
               GROUP BY category
               ORDER BY total DESC""",
            (user_id,),
        ).fetchall()

    return jsonify({
        "expenses": [dict(row) for row in rows],
        "total": round(float(total_row["total"]), 2),
        "by_category": [dict(row) for row in by_category_rows],
    }), 200


@app.route("/api/expenses", methods=["POST"])
@login_required
def add_expense():
    """Validates and saves a new expense for the logged-in user."""
    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip()
    category = (data.get("category") or "Other").strip()
    expense_date = (data.get("expense_date") or date.today().isoformat()).strip()

    try:
        amount = float(data.get("amount", 0))
    except (TypeError, ValueError):
        return jsonify({"error": "Amount must be a valid number."}), 400

    if not title:
        return jsonify({"error": "Please enter a description for the expense."}), 400
    if amount <= 0:
        return jsonify({"error": "Amount must be greater than 0."}), 400

    with get_db() as conn:
        cursor = conn.execute(
            """INSERT INTO expenses (user_id, title, amount, category, expense_date)
               VALUES (?, ?, ?, ?, ?)""",
            (session["user_id"], title, round(amount, 2), category, expense_date),
        )
        new_id = cursor.lastrowid

    return jsonify({
        "id": new_id,
        "title": title,
        "amount": round(amount, 2),
        "category": category,
        "expense_date": expense_date,
    }), 201


@app.route("/api/expenses/<int:expense_id>", methods=["DELETE"])
@login_required
def delete_expense(expense_id):
    """Deletes an expense only if it belongs to the logged-in user."""
    with get_db() as conn:
        cursor = conn.execute(
            "DELETE FROM expenses WHERE id = ? AND user_id = ?",
            (expense_id, session["user_id"]),
        )
    if cursor.rowcount == 0:
        return jsonify({"error": "Expense not found."}), 404
    return jsonify({"message": "Deleted."}), 200


@app.route("/api/expenses/export", methods=["GET"])
@login_required
def export_csv():
    """Downloads the logged-in user's expenses as a CSV file."""
    with get_db() as conn:
        rows = conn.execute(
            """SELECT expense_date, title, category, amount
               FROM expenses
               WHERE user_id = ?
               ORDER BY expense_date DESC, id DESC""",
            (session["user_id"],),
        ).fetchall()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Date", "Description", "Category", "Amount"])
    for row in rows:
        writer.writerow([row["expense_date"], row["title"], row["category"], f"{row['amount']:.2f}"])

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=spendwise_expenses.csv"},
    )


if __name__ == "__main__":
    init_db()
    app.run(debug=True, port=5000)
