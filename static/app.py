import math

from flask import (
    Flask,
    render_template,
    request,
    redirect,
    url_for,
    session,
    flash,
    jsonify
)

from database import (
    create_database,
    register_user,
    login_user,
    add_food,
    get_available_food,
    get_donor_food,
    get_ngo_food_by_status,
    accept_food,
    create_pickup,
    update_food_status,
    get_food_by_id,
    get_pickup_by_food_id,
    get_pickup_by_id,
    update_pickup_location,
    get_available_food_with_donor_ratings,
    get_donor_priority_list,
    get_review_eligibility,
    get_review_by_food_and_ngo,
    add_donor_review
)


app = Flask(__name__)
app.secret_key = "sharebite-mini-project-secret"

# Create the database tables and add GPS columns if they do not exist.
create_database()


# ---------------------------------------------------
# Helper Functions
# ---------------------------------------------------

def is_logged_in():
    return "user_id" in session


def current_user_role():
    return session.get("role")


def donor_required():
    return is_logged_in() and current_user_role() == "Donor"


def ngo_required():
    return is_logged_in() and current_user_role() == "NGO"


# ---------------------------------------------------
# Home Route
# ---------------------------------------------------

@app.route("/")
def index():
    return render_template("index.html")


@app.route("/donor-information")
def donor_information():
    return render_template("donor_information.html")


@app.route("/ngo-information")
def ngo_information():
    return render_template("ngo_information.html")


# ---------------------------------------------------
# Register Route
# ---------------------------------------------------

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "").strip()
        phone = request.form.get("phone", "").strip()
        address = request.form.get("address", "").strip()
        role = request.form.get("role", "").strip()

        if not name or not email or not password or not role:
            flash("Please fill all required fields.", "danger")
            return redirect(url_for("register"))

        if role not in ["Donor", "NGO"]:
            flash("Please select a valid role.", "danger")
            return redirect(url_for("register"))

        # Matches database.py:
        # register_user(name, email, password, phone, address, role)
        success = register_user(
            name, email, password, phone, address, role
        )

        if success:
            flash("Registration successful. Please login.", "success")
            return redirect(url_for("login"))

        flash("This email is already registered.", "danger")
        return redirect(url_for("register"))

    return render_template("register.html")


# ---------------------------------------------------
# Login Route
# ---------------------------------------------------

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "").strip()

        if not email or not password:
            flash("Please enter email and password.", "danger")
            return redirect(url_for("login"))

        # Matches database.py:
        # login_user(email, password)
        user = login_user(email, password)

        if user:
            session["user_id"] = user["id"]
            session["name"] = user["name"]
            session["email"] = user["email"]
            session["role"] = user["role"]

            flash("Login successful.", "success")

            if user["role"] == "Donor":
                return redirect(url_for("donor_dashboard"))

            if user["role"] == "NGO":
                return redirect(url_for("ngo_dashboard"))

        flash("Invalid email or password.", "danger")
        return redirect(url_for("login"))

    return render_template("login.html")


# ---------------------------------------------------
# Logout Route
# ---------------------------------------------------

@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("index"))


# ---------------------------------------------------
# Donor Dashboard
# ---------------------------------------------------

@app.route("/donor_dashboard")
def donor_dashboard():
    if not donor_required():
        flash("Please login as a donor to access this page.", "danger")
        return redirect(url_for("login"))

    # A donor must see only donations created by their own account.
    foods = get_donor_food(session.get("user_id"))

    total_donations = len(foods)
    available = sum(
        1 for food in foods if food["status"] == "Available"
    )
    completed = sum(
        1 for food in foods if food["status"] == "Completed"
    )

    return render_template(
        "donor_dashboard.html",
        foods=foods,
        total_donations=total_donations,
        available=available,
        completed=completed
    )


# ---------------------------------------------------
# Add Food Route
# ---------------------------------------------------

@app.route("/add_food", methods=["GET", "POST"])
def add_food_route():
    if not donor_required():
        flash("Only donors can add food.", "danger")
        return redirect(url_for("login"))

    if request.method == "POST":
        food_name = request.form.get("food_name", "").strip()
        quantity = request.form.get("quantity", "").strip()
        location = request.form.get("location", "").strip()
        prepared_time = request.form.get("prepared_time", "").strip()
        best_before = request.form.get("best_before", "").strip()
        description = request.form.get("description", "").strip()

        if not food_name or not quantity or not location:
            flash(
                "Food name, quantity and location are required.",
                "danger"
            )
            return redirect(url_for("add_food_route"))

        # Matches database.py:
        # add_food(food_name, quantity, location,
        #          prepared_time, best_before, description)
        food_id = add_food(
            food_name,
            quantity,
            location,
            prepared_time,
            best_before,
            description,
            session.get('user_id')
        )

        if food_id:
            flash("Food added successfully.", "success")
            return redirect(url_for("donor_dashboard"))

        flash("Unable to add food.", "danger")
        return redirect(url_for("add_food_route"))

    return render_template("add_food.html")


# ---------------------------------------------------
# NGO Dashboard
# ---------------------------------------------------

@app.route("/ngo_dashboard")
def ngo_dashboard():
    if not ngo_required():
        flash("Only NGOs can access this page.", "danger")
        return redirect(url_for("login"))

    # Available donations are still visible to every NGO until one accepts
    # them. Once accepted, only that accepting NGO can see/manage them.
    current_ngo_id = session.get("user_id")
    food_items = get_available_food_with_donor_ratings()
    accepted_food_items = get_ngo_food_by_status(current_ngo_id, "Accepted")
    scheduled_food_items = get_ngo_food_by_status(current_ngo_id, "Pickup Scheduled")

    return render_template(
        "ngo_dashboard.html",
        food_items=food_items,
        donor_priority_list=get_donor_priority_list(),
        accepted_food_items=accepted_food_items,
        scheduled_food_items=scheduled_food_items
    )


# ---------------------------------------------------
# Accept Food Route
# ---------------------------------------------------

@app.route("/accept_food/<int:food_id>", methods=["POST"])
def accept_food_route(food_id):
    if not ngo_required():
        flash("Only NGOs can accept food.", "danger")
        return redirect(url_for("login"))

    food = get_food_by_id(food_id)

    if not food:
        flash("Food item not found.", "danger")
        return redirect(url_for("ngo_dashboard"))

    if food["status"] != "Available":
        flash("This food is no longer available.", "danger")
        return redirect(url_for("ngo_dashboard"))

    # database.py changes the status from Available to Accepted.
    success = accept_food(food_id, session.get('user_id'))

    if success:
        flash("Food accepted successfully. Please schedule the pickup.", "success")

        # Important: continue to pickup scheduling after acceptance.
        return redirect(url_for("pickup", food_id=food_id))

    flash("Unable to accept this food.", "danger")
    return redirect(url_for("ngo_dashboard"))


# ---------------------------------------------------
# Pickup Scheduling Route
# ---------------------------------------------------

@app.route("/pickup/<int:food_id>", methods=["GET", "POST"])
def pickup(food_id):
    if not ngo_required():
        flash("Only NGOs can schedule pickups.", "danger")
        return redirect(url_for("login"))

    food = get_food_by_id(food_id)

    if not food:
        flash("Food item not found.", "danger")
        return redirect(url_for("ngo_dashboard"))

    # database.py sets this status after accept_food().
    if food["status"] != "Accepted":
        flash("This food is not ready for pickup scheduling.", "danger")
        return redirect(url_for("ngo_dashboard"))

    if food["accepted_by_ngo_id"] is not None and food["accepted_by_ngo_id"] != session.get("user_id"):
        flash("Only the NGO that accepted this donation can schedule its pickup.", "danger")
        return redirect(url_for("ngo_dashboard"))

    if request.method == "POST":
        # Use the submitted NGO name if the form contains it.
        # Otherwise, use the logged-in NGO's session name.
        # Always use the authenticated NGO identity; do not trust a hidden form field.
        ngo_name = session.get("name", "").strip()
        pickup_date = request.form.get("date", "").strip()
        pickup_time = request.form.get("time", "").strip()
        latitude_value = request.form.get("latitude", "").strip()
        longitude_value = request.form.get("longitude", "").strip()

        if not ngo_name or not pickup_date or not pickup_time:
            flash("Please fill all pickup details.", "danger")
            return redirect(url_for("pickup", food_id=food_id))

        # Matches database.py:
        # create_pickup(food_id, ngo_name, date, time)
        pickup_id = create_pickup(
            food_id,
            ngo_name,
            pickup_date,
            pickup_time,
            session.get("user_id")
        )

        if pickup_id:
            # Save coordinates only when the NGO explicitly captured them.
            if latitude_value and longitude_value:
                try:
                    latitude = float(latitude_value)
                    longitude = float(longitude_value)
                    if (math.isfinite(latitude) and math.isfinite(longitude)
                            and -90 <= latitude <= 90
                            and -180 <= longitude <= 180):
                        update_pickup_location(pickup_id, latitude, longitude)
                    else:
                        flash("Pickup scheduled, but the GPS coordinates were invalid and were not saved.", "warning")
                except (TypeError, ValueError):
                    flash("Pickup scheduled, but the GPS coordinates were invalid and were not saved.", "warning")

            flash("Pickup scheduled successfully.", "success")
            return redirect(url_for("tracking", food_id=food_id))

        flash("Unable to schedule pickup.", "danger")
        return redirect(url_for("pickup", food_id=food_id))

    return render_template("pickup.html", food=food)


# ---------------------------------------------------
# Tracking Page
# ---------------------------------------------------

@app.route("/tracking/<int:food_id>")
def tracking(food_id):
    if not is_logged_in():
        flash("Please login first.", "danger")
        return redirect(url_for("login"))

    food = get_food_by_id(food_id)

    if not food:
        flash("Food item not found.", "danger")
        return redirect(url_for("index"))

    # Matches get_pickup_by_food_id(food_id) in database.py.
    pickup_record = get_pickup_by_food_id(food_id)

    if not pickup_record:
        flash("Pickup has not been scheduled yet.", "warning")
        if ngo_required() and food["status"] == "Accepted":
            return redirect(url_for("pickup", food_id=food_id))
        if donor_required():
            return redirect(url_for("donor_dashboard"))
        return redirect(url_for("ngo_dashboard"))

    return render_template(
        "tracking.html",
        food=food,
        pickup=pickup_record,
        has_review=bool(get_review_by_food_and_ngo(food_id, session.get("user_id"))) if ngo_required() else False
    )


# ---------------------------------------------------
# GPS API: Save Latest Pickup Coordinates
# ---------------------------------------------------

@app.route(
    "/api/pickup/<int:pickup_id>/location",
    methods=["POST"]
)
def save_pickup_location_api(pickup_id):
    if not ngo_required():
        return jsonify({
            "success": False,
            "message": "Only a logged-in NGO can update pickup coordinates."
        }), 403

    pickup_record = get_pickup_by_id(pickup_id)

    if not pickup_record:
        return jsonify({
            "success": False,
            "message": "Pickup record not found."
        }), 404

    payload = request.get_json(silent=True) or {}
    latitude_value = payload.get("latitude")
    longitude_value = payload.get("longitude")

    try:
        latitude = float(latitude_value)
        longitude = float(longitude_value)
    except (TypeError, ValueError):
        return jsonify({
            "success": False,
            "message": "Provide numeric latitude and longitude values."
        }), 400

    if not math.isfinite(latitude) or not math.isfinite(longitude):
        return jsonify({
            "success": False,
            "message": "Coordinates must be finite numbers."
        }), 400

    if not -90 <= latitude <= 90:
        return jsonify({
            "success": False,
            "message": "Latitude must be between -90 and 90."
        }), 400

    if not -180 <= longitude <= 180:
        return jsonify({
            "success": False,
            "message": "Longitude must be between -180 and 180."
        }), 400

    # Matches database.py:
    # update_pickup_location(pickup_id, latitude, longitude)
    saved = update_pickup_location(
        pickup_id,
        latitude,
        longitude
    )

    if not saved:
        return jsonify({
            "success": False,
            "message": "Coordinates could not be saved."
        }), 404

    return jsonify({
        "success": True,
        "message": "Pickup coordinates updated.",
        "pickup_id": pickup_id,
        "latitude": latitude,
        "longitude": longitude
    }), 200


# ---------------------------------------------------
# GPS API: Retrieve Latest Pickup Coordinates
# ---------------------------------------------------

@app.route(
    "/api/pickup/<int:pickup_id>/location",
    methods=["GET"]
)
def get_pickup_location_api(pickup_id):
    if not is_logged_in():
        return jsonify({
            "success": False,
            "message": "Please login first."
        }), 401

    pickup_record = get_pickup_by_id(pickup_id)

    if not pickup_record:
        return jsonify({
            "success": False,
            "message": "Pickup record not found."
        }), 404

    return jsonify({
        "success": True,
        "pickup_id": pickup_id,
        "latitude": pickup_record["latitude"],
        "longitude": pickup_record["longitude"],
        "location_updated_at": pickup_record["location_updated_at"]
    }), 200


# ---------------------------------------------------
# Complete Food Route
# ---------------------------------------------------

@app.route("/complete/<int:food_id>", methods=["POST"])
def complete(food_id):
    if not ngo_required():
        flash("Only the assigned NGO can mark a donation as completed.", "danger")
        return redirect(url_for("login"))

    food = get_food_by_id(food_id)

    if not food:
        flash("Food item not found.", "danger")
        return redirect(url_for("index"))

    if food["status"] != "Pickup Scheduled":
        flash("This food is not ready to be completed.", "danger")
        return redirect(url_for("tracking", food_id=food_id))

    if food["accepted_by_ngo_id"] != session.get("user_id"):
        flash("Only the NGO that accepted this donation can complete it.", "danger")
        return redirect(url_for("ngo_dashboard"))

    # Matches update_food_status(food_id, status) in database.py.
    success = update_food_status(food_id, "Completed")

    if success:
        flash("Food delivery marked as completed. Please share your feedback for the donor.", "success")
        return redirect(url_for("donor_review", food_id=food_id))

    flash("Unable to update food status.", "danger")
    return redirect(url_for("tracking", food_id=food_id))


# ---------------------------------------------------
# Donor Review Route
# ---------------------------------------------------

@app.route("/donor_review/<int:food_id>", methods=["GET", "POST"])
def donor_review(food_id):
    if not ngo_required():
        flash("Only NGOs can review a donor.", "danger")
        return redirect(url_for("login"))

    current_ngo_id = session.get("user_id")
    food = get_review_eligibility(food_id, current_ngo_id)
    if not food:
        # Give a useful explanation instead of showing the same ownership
        # error for missing donor links, missing pickups, and wrong NGO accounts.
        donation = get_food_by_id(food_id)
        pickup_record = get_pickup_by_food_id(food_id)

        if not donation:
            flash("This donation could not be found.", "danger")
        elif donation["status"] != "Completed":
            flash("You can review a donor only after the donation is marked Completed.", "danger")
        elif donation["accepted_by_ngo_id"] != current_ngo_id:
            flash("Only the NGO that accepted this donation can submit its review. Please log in with that NGO account.", "danger")
        elif not pickup_record:
            flash("A pickup record was not found for this donation, so a review cannot be verified.", "danger")
        elif donation["donor_id"] is None:
            flash("This is an older donation without a linked donor account. Its donor cannot be identified safely, so it cannot be reviewed. New donations will be linked automatically.", "danger")
        else:
            flash("The donation's review details could not be verified. Please check its pickup and ownership records.", "danger")
        return redirect(url_for("ngo_dashboard"))

    existing_review = get_review_by_food_and_ngo(food_id, session.get("user_id"))
    if existing_review:
        flash("You have already submitted a review for this donation.", "success")
        return redirect(url_for("ngo_dashboard"))

    if request.method == "POST":
        try:
            rating = int(request.form.get("rating", ""))
        except (TypeError, ValueError):
            rating = 0
        review_text = request.form.get("review_text", "").strip()

        if rating < 1 or rating > 5 or not review_text:
            flash("Please select a rating from 1 to 5 and write your review.", "danger")
            return render_template("donor_review.html", food=food)

        saved = add_donor_review(
            food_id, food["donor_id"], session.get("user_id"),
            rating, review_text
        )
        if saved:
            flash("Thank you! Your donor review has been submitted successfully.", "success")
            return redirect(url_for("ngo_dashboard"))

        flash("The review could not be saved. It may already have been submitted.", "danger")
        return redirect(url_for("ngo_dashboard"))

    return render_template("donor_review.html", food=food)


# ---------------------------------------------------
# Error Handlers
# ---------------------------------------------------

@app.errorhandler(404)
def page_not_found(error):
    return "Page not found.", 404


@app.errorhandler(500)
def internal_server_error(error):
    return "Something went wrong on the server.", 500


# ---------------------------------------------------
# Run Flask Application
# ---------------------------------------------------

if __name__ == "__main__":
    app.run(
        debug=True,
        host="127.0.0.1",
        port=5000
    )
