import csv
import io
from datetime import datetime, date
from calendar import month_abbr

from flask import (
    Flask, render_template, redirect, url_for, flash,
    request, Response, jsonify
)
from flask_login import (
    LoginManager, login_user, login_required,
    logout_user, current_user
)
from sqlalchemy import extract, func

from models import db, User, Expense, Budget, CATEGORIES

app = Flask(__name__)
app.config["SECRET_KEY"] = "change-this-secret-key-in-production"
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///expenses.db"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db.init_app(app)

login_manager = LoginManager(app)
login_manager.login_view = "login"
login_manager.login_message_category = "info"


@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))


# ---------- Auth routes ----------

@app.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        if not username or not password:
            flash("Username and password are required.", "danger")
        elif User.query.filter_by(username=username).first():
            flash("That username is already taken.", "danger")
        else:
            user = User(username=username)
            user.set_password(password)
            db.session.add(user)
            db.session.commit()
            flash("Account created. Please log in.", "success")
            return redirect(url_for("login"))

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = User.query.filter_by(username=username).first()

        if user and user.check_password(password):
            login_user(user)
            return redirect(url_for("dashboard"))
        flash("Invalid username or password.", "danger")

    return render_template("login.html")


@app.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("login"))


# ---------- Dashboard ----------

@app.route("/")
@login_required
def dashboard():
    today = date.today()

    total_this_month = db.session.query(func.sum(Expense.amount)).filter(
        Expense.user_id == current_user.id,
        extract("year", Expense.date) == today.year,
        extract("month", Expense.date) == today.month,
    ).scalar() or 0

    total_all_time = db.session.query(func.sum(Expense.amount)).filter(
        Expense.user_id == current_user.id
    ).scalar() or 0

    # Spending by category (this month) for the pie chart
    category_rows = db.session.query(
        Expense.category, func.sum(Expense.amount)
    ).filter(
        Expense.user_id == current_user.id,
        extract("year", Expense.date) == today.year,
        extract("month", Expense.date) == today.month,
    ).group_by(Expense.category).all()
    category_labels = [row[0] for row in category_rows]
    category_values = [round(row[1], 2) for row in category_rows]

    # Spending by month (last 6 months) for the bar chart
    monthly_labels, monthly_values = [], []
    year, month = today.year, today.month
    months_sequence = []
    for i in range(5, -1, -1):
        m = month - i
        y = year
        while m <= 0:
            m += 12
            y -= 1
        months_sequence.append((y, m))

    for y, m in months_sequence:
        total = db.session.query(func.sum(Expense.amount)).filter(
            Expense.user_id == current_user.id,
            extract("year", Expense.date) == y,
            extract("month", Expense.date) == m,
        ).scalar() or 0
        monthly_labels.append(f"{month_abbr[m]} {y}")
        monthly_values.append(round(total, 2))

    recent_expenses = Expense.query.filter_by(user_id=current_user.id) \
        .order_by(Expense.date.desc()).limit(5).all()

    # Budget vs actual for this month
    budgets = Budget.query.filter_by(user_id=current_user.id).all()
    budget_status = []
    for b in budgets:
        spent = db.session.query(func.sum(Expense.amount)).filter(
            Expense.user_id == current_user.id,
            Expense.category == b.category,
            extract("year", Expense.date) == today.year,
            extract("month", Expense.date) == today.month,
        ).scalar() or 0
        budget_status.append({
            "category": b.category,
            "limit": b.monthly_limit,
            "spent": round(spent, 2),
            "over": spent > b.monthly_limit,
        })

    return render_template(
        "dashboard.html",
        total_this_month=round(total_this_month, 2),
        total_all_time=round(total_all_time, 2),
        category_labels=category_labels,
        category_values=category_values,
        monthly_labels=monthly_labels,
        monthly_values=monthly_values,
        recent_expenses=recent_expenses,
        budget_status=budget_status,
    )


# ---------- Expense CRUD ----------

@app.route("/expenses")
@login_required
def expenses():
    query = Expense.query.filter_by(user_id=current_user.id)

    category = request.args.get("category")
    start = request.args.get("start")
    end = request.args.get("end")

    if category:
        query = query.filter(Expense.category == category)
    if start:
        query = query.filter(Expense.date >= datetime.strptime(start, "%Y-%m-%d").date())
    if end:
        query = query.filter(Expense.date <= datetime.strptime(end, "%Y-%m-%d").date())

    all_expenses = query.order_by(Expense.date.desc()).all()
    total = sum(e.amount for e in all_expenses)

    return render_template(
        "expenses.html",
        expenses=all_expenses,
        categories=CATEGORIES,
        total=round(total, 2),
        selected_category=category or "",
        start=start or "",
        end=end or "",
    )


@app.route("/expenses/add", methods=["GET", "POST"])
@login_required
def add_expense():
    if request.method == "POST":
        try:
            amount = float(request.form["amount"])
        except (ValueError, KeyError):
            flash("Enter a valid amount.", "danger")
            return render_template("expense_form.html", categories=CATEGORIES, expense=None)

        category = request.form.get("category", "Other")
        expense_date = request.form.get("date") or date.today().isoformat()
        notes = request.form.get("notes", "")

        expense = Expense(
            amount=amount,
            category=category,
            date=datetime.strptime(expense_date, "%Y-%m-%d").date(),
            notes=notes,
            user_id=current_user.id,
        )
        db.session.add(expense)
        db.session.commit()
        flash("Expense added.", "success")
        return redirect(url_for("expenses"))

    return render_template("expense_form.html", categories=CATEGORIES, expense=None)


@app.route("/expenses/<int:expense_id>/edit", methods=["GET", "POST"])
@login_required
def edit_expense(expense_id):
    expense = Expense.query.filter_by(id=expense_id, user_id=current_user.id).first_or_404()

    if request.method == "POST":
        try:
            expense.amount = float(request.form["amount"])
        except (ValueError, KeyError):
            flash("Enter a valid amount.", "danger")
            return render_template("expense_form.html", categories=CATEGORIES, expense=expense)

        expense.category = request.form.get("category", expense.category)
        expense.date = datetime.strptime(request.form["date"], "%Y-%m-%d").date()
        expense.notes = request.form.get("notes", "")
        db.session.commit()
        flash("Expense updated.", "success")
        return redirect(url_for("expenses"))

    return render_template("expense_form.html", categories=CATEGORIES, expense=expense)


@app.route("/expenses/<int:expense_id>/delete", methods=["POST"])
@login_required
def delete_expense(expense_id):
    expense = Expense.query.filter_by(id=expense_id, user_id=current_user.id).first_or_404()
    db.session.delete(expense)
    db.session.commit()
    flash("Expense deleted.", "success")
    return redirect(url_for("expenses"))


# ---------- Budgets ----------

@app.route("/budgets", methods=["GET", "POST"])
@login_required
def budgets():
    if request.method == "POST":
        category = request.form.get("category")
        try:
            limit = float(request.form.get("monthly_limit"))
        except (ValueError, TypeError):
            flash("Enter a valid budget amount.", "danger")
            return redirect(url_for("budgets"))

        existing = Budget.query.filter_by(user_id=current_user.id, category=category).first()
        if existing:
            existing.monthly_limit = limit
        else:
            db.session.add(Budget(category=category, monthly_limit=limit, user_id=current_user.id))
        db.session.commit()
        flash("Budget saved.", "success")
        return redirect(url_for("budgets"))

    user_budgets = Budget.query.filter_by(user_id=current_user.id).all()
    return render_template("budgets.html", categories=CATEGORIES, budgets=user_budgets)


# ---------- CSV export ----------

@app.route("/expenses/export")
@login_required
def export_csv():
    all_expenses = Expense.query.filter_by(user_id=current_user.id) \
        .order_by(Expense.date.desc()).all()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Date", "Category", "Amount", "Notes"])
    for e in all_expenses:
        writer.writerow([e.date.isoformat(), e.category, e.amount, e.notes or ""])

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=expenses.csv"},
    )


# ---------- JSON API (optional, for future mobile/front-end use) ----------

@app.route("/api/expenses")
@login_required
def api_expenses():
    all_expenses = Expense.query.filter_by(user_id=current_user.id).all()
    return jsonify([
        {
            "id": e.id,
            "amount": e.amount,
            "category": e.category,
            "date": e.date.isoformat(),
            "notes": e.notes,
        }
        for e in all_expenses
    ])


if __name__ == "__main__":
    with app.app_context():
        db.create_all()
    app.run(debug=True)
