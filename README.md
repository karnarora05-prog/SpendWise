# SpendWise — Full-Stack Expense Tracker

A lightweight personal expense tracker built with **Python, Flask, and SQLite**. Extends core REST API and database concepts with user authentication, password hashing, category filtering, SQL aggregation, and CSV export.

## Features
- **User Authentication** (`POST /api/register`, `POST /api/login`, `GET /logout`) using Flask sessions and `werkzeug.security` password hashing.
- **Relational SQLite Schema** with two linked tables (`users` and `expenses` connected via `FOREIGN KEY (user_id)`).
- **Filtering & Totals** (`GET /api/expenses?category=<name>`) using SQL `WHERE`, `SUM()`, and `GROUP BY`.
- **CSV Export** (`GET /api/expenses/export`) to download personal expenses as a spreadsheet.

## Run Locally
```bash
python -m pip install -r requirements.txt
python app.py
```
Then open `http://127.0.0.1:5000` in your browser.
