# Ledger — Personal Expense Tracker

A Flask web app for logging expenses, setting category budgets, and viewing
spending analytics (charts, monthly trends, CSV export).

## Setup

```bash
python -m venv venv
source venv/bin/activate      # Windows: venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

Visit http://127.0.0.1:5000, create an account, and start logging expenses.
The SQLite database (`expenses.db`) is created automatically on first run.

## Project structure

```
expense_tracker/
├── app.py                 # Routes and app logic
├── models.py               # User, Expense, Budget models
├── requirements.txt
├── static/css/style.css
└── templates/
    ├── base.html
    ├── login.html / register.html
    ├── dashboard.html       # Charts + stats
    ├── expenses.html        # List, filter, export
    ├── expense_form.html    # Add/edit
    └── budgets.html
```

## Notes

- Change `app.config["SECRET_KEY"]` before deploying anywhere real.
- Passwords are hashed with Werkzeug's `generate_password_hash`.
- All routes are scoped to `current_user`, so users only ever see their own data.
