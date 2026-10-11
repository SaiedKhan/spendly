import sqlite3

from flask import Flask, redirect, render_template, request, url_for

from database.db import (
    create_user,
    get_db,
    get_user_by_email,
    init_db,
    seed_db,
)

app = Flask(__name__)


# ------------------------------------------------------------------ #
# Startup                                                             #
# ------------------------------------------------------------------ #

# The schema and demo data must exist before the first request runs.
# Both calls are safe to repeat, so this is fine on every boot.
with app.app_context():
    init_db()
    seed_db()


# ------------------------------------------------------------------ #
# Form validation                                                     #
# ------------------------------------------------------------------ #

MIN_PASSWORD_LENGTH = 8

# Used for both the pre-check and the IntegrityError below, so the two
# paths cannot drift apart.
EMAIL_TAKEN = "An account with that email already exists."


def _email_looks_valid(email):
    """A structural check, not a deliverability one.

    type="email" screens the browser; this screens everything that is not
    a browser. Deliberately not a regex: one @, a non-empty name before
    it, and a dotted domain is the whole rule.
    """
    if not email or any(char.isspace() for char in email):
        return False
    local, _, domain = email.partition("@")
    if not local or "@" in domain or "." not in domain:
        return False
    return all(domain.split("."))


# ------------------------------------------------------------------ #
# Routes                                                              #
# ------------------------------------------------------------------ #

@app.route("/")
def landing():
    return render_template("landing.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "GET":
        return render_template("register.html")

    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")

    # HTML required/minlength are hints a client can skip, so every rule
    # is re-checked here. First failure wins: the template renders one error.
    error = None
    if not name:
        error = "Please enter your name."
    elif not _email_looks_valid(email):
        error = "Please enter a valid email address."
    elif len(password) < MIN_PASSWORD_LENGTH:
        error = f"Password must be at least {MIN_PASSWORD_LENGTH} characters."
    elif get_user_by_email(email):
        error = EMAIL_TAKEN

    if error is None:
        try:
            create_user(name, email, password)
        except sqlite3.IntegrityError:
            # Taken between the check above and this insert.
            error = EMAIL_TAKEN
        else:
            # Redirect rather than render, so a refresh cannot resubmit.
            # No session is created here — logging in is Step 3.
            return redirect(url_for("login"))

    # Hand back what they typed, never the password.
    return render_template("register.html", error=error, name=name, email=email)


@app.route("/login")
def login():
    return render_template("login.html")


@app.route("/terms")
def terms():
    return render_template("terms.html")


@app.route("/privacy")
def privacy():
    return render_template("privacy.html")


# ------------------------------------------------------------------ #
# Placeholder routes — students will implement these                  #
# ------------------------------------------------------------------ #

@app.route("/logout")
def logout():
    return "Logout — coming in Step 3"


@app.route("/profile")
def profile():
    return "Profile page — coming in Step 4"


@app.route("/expenses/add")
def add_expense():
    return "Add expense — coming in Step 7"


@app.route("/expenses/<int:id>/edit")
def edit_expense(id):
    return "Edit expense — coming in Step 8"


@app.route("/expenses/<int:id>/delete")
def delete_expense(id):
    return "Delete expense — coming in Step 9"


if __name__ == "__main__":
    app.run(debug=True, port=5001)
