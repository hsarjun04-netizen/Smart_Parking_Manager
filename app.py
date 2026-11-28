"""Smart Parking Manager - a simple Flask web application for a mall parking area."""
import math
from datetime import datetime
from functools import wraps

from flask import Flask, flash, redirect, render_template, request, session, url_for

app = Flask(__name__)
app.secret_key = "change-this-secret-key"

# ---------------------------------------------------------------- data (in memory)
USERS = {
    "attendant": {"password": "attendant123", "role": "attendant"},
    "manager": {"password": "manager123", "role": "manager"},
}
MAX_FAILED_ATTEMPTS = 3
failed_attempts = {}  # username -> number of wrong logins

# 5 car slots (C1..C5) and 5 bike slots (B1..B5)
slots = [{"number": f"C{i}", "type": "Car", "vehicle": None, "entry_time": None} for i in range(1, 6)]
slots += [{"number": f"B{i}", "type": "Bike", "vehicle": None, "entry_time": None} for i in range(1, 6)]

TIME_FORMAT = "%Y-%m-%dT%H:%M"  # format used by the HTML datetime-local field


# ---------------------------------------------------------------- helper functions
def calculate_charge(entry_time, exit_time):
    """Rs.20 first hour + Rs.10 per extra hour (part hour = full hour), max Rs.100."""
    minutes = (exit_time - entry_time).total_seconds() / 60
    hours = max(1, math.ceil(minutes / 60))
    return min(20 + 10 * (hours - 1), 100), hours


def find_slot_by_vehicle(vehicle_number):
    """Return the slot holding this vehicle, or None."""
    for slot in slots:
        if slot["vehicle"] == vehicle_number:
            return slot
    return None


def find_first_free_slot(vehicle_type):
    """Return the first free slot of the given type, or None if all are full."""
    for slot in slots:
        if slot["type"] == vehicle_type and slot["vehicle"] is None:
            return slot
    return None


def count_slots():
    """Return (free, occupied) counts, overall and per type."""
    summary = {}
    for vtype in ("Car", "Bike"):
        of_type = [s for s in slots if s["type"] == vtype]
        occupied = sum(1 for s in of_type if s["vehicle"])
        summary[vtype] = {"free": len(of_type) - occupied, "occupied": occupied}
    summary["free"] = summary["Car"]["free"] + summary["Bike"]["free"]
    summary["occupied"] = summary["Car"]["occupied"] + summary["Bike"]["occupied"]
    return summary


# ---------------------------------------------------------------- access control
def login_required(view):
    """Allow only logged-in users."""
    @wraps(view)
    def wrapper(*args, **kwargs):
        if "user" not in session:
            flash("Please log in first.", "error")
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapper


def role_required(role):
    """Allow only users having the given role (e.g. attendant)."""
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapper(*args, **kwargs):
            if session.get("role") != role:
                flash(f"Only the {role} can open that page.", "error")
                return redirect(url_for("slots_page"))
            return view(*args, **kwargs)
        return wrapper
    return decorator


# ---------------------------------------------------------------- routes
@app.route("/", methods=["GET", "POST"])
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        if failed_attempts.get(username, 0) >= MAX_FAILED_ATTEMPTS:
            flash("Account blocked after 3 failed attempts.", "error")
        elif username in USERS and USERS[username]["password"] == password:
            failed_attempts[username] = 0
            session["user"] = username
            session["role"] = USERS[username]["role"]
            return redirect(url_for("slots_page"))
        else:
            if username in USERS:
                failed_attempts[username] = failed_attempts.get(username, 0) + 1
                left = MAX_FAILED_ATTEMPTS - failed_attempts[username]
                msg = "Wrong username or password."
                msg += f" {left} attempt(s) left." if left else " Account is now blocked."
            else:
                msg = "Wrong username or password."
            flash(msg, "error")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("login"))


@app.route("/slots")
@login_required
def slots_page():
    return render_template("slots.html", slots=slots)


@app.route("/entry", methods=["GET", "POST"])
@role_required("attendant")
def entry():
    if request.method == "POST":
        vehicle = request.form.get("vehicle", "").strip().upper()
        vtype = request.form.get("type", "")
        if not vehicle or vtype not in ("Car", "Bike"):
            flash("Enter a vehicle number and choose a type.", "error")
        elif find_slot_by_vehicle(vehicle):
            flash(f"{vehicle} is already parked.", "error")
        else:
            slot = find_first_free_slot(vtype)
            if slot is None:
                flash(f"All {vtype} slots are full. Entry refused.", "error")
            else:
                slot["vehicle"] = vehicle
                slot["entry_time"] = datetime.now().replace(second=0, microsecond=0)
                flash(f"{vehicle} allotted slot {slot['number']}.", "success")
    return render_template("entry.html")


@app.route("/exit", methods=["GET", "POST"])
@role_required("attendant")
def exit_vehicle():
    receipt = None
    if request.method == "POST":
        vehicle = request.form.get("vehicle", "").strip().upper()
        slot = find_slot_by_vehicle(vehicle)
        try:
            exit_time = datetime.strptime(request.form.get("exit_time", ""), TIME_FORMAT)
        except ValueError:
            exit_time = None

        if slot is None:
            flash(f"{vehicle or 'That vehicle'} is not parked here.", "error")
        elif exit_time is None:
            flash("Enter a valid exit time.", "error")
        elif exit_time < slot["entry_time"]:
            flash("Exit time cannot be before entry time.", "error")
        else:
            charge, hours = calculate_charge(slot["entry_time"], exit_time)
            receipt = {"vehicle": vehicle, "slot": slot["number"], "entry": slot["entry_time"],
                       "exit": exit_time, "hours": hours, "charge": charge}
            slot["vehicle"] = None
            slot["entry_time"] = None
    default_time = datetime.now().strftime(TIME_FORMAT)
    return render_template("exit.html", receipt=receipt, default_time=default_time)


@app.route("/dashboard")
@login_required
def dashboard():
    if session["role"] == "manager":
        parked = [s for s in slots if s["vehicle"]]
        return render_template("manager_dashboard.html", parked=parked)
    return render_template("attendant_dashboard.html", summary=count_slots())


if __name__ == "__main__":
    app.run(debug=True)
