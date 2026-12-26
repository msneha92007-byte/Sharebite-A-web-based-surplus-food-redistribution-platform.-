import sqlite3

DATABASE = "sharebite.db"


def get_connection():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def create_database():
    """Create ShareBite tables and safely add review/GPS ownership fields."""
    conn = get_connection()
    try:
        cursor = conn.cursor()

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS USERS (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT UNIQUE NOT NULL,
                password TEXT NOT NULL,
                phone TEXT,
                address TEXT,
                role TEXT NOT NULL
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS FOOD (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                food_name TEXT NOT NULL,
                quantity TEXT NOT NULL,
                location TEXT NOT NULL,
                prepared_time TEXT,
                best_before TEXT,
                description TEXT,
                status TEXT NOT NULL DEFAULT 'Available'
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS PICKUP (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                food_id INTEGER NOT NULL,
                ngo_name TEXT NOT NULL,
                date TEXT NOT NULL,
                time TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'Scheduled',
                FOREIGN KEY (food_id) REFERENCES FOOD(id)
            )
        """)

        # Additive migrations: existing FOOD and PICKUP rows are not deleted.
        food_columns = {
            row["name"] for row in cursor.execute("PRAGMA table_info(FOOD)").fetchall()
        }
        if "donor_id" not in food_columns:
            cursor.execute("ALTER TABLE FOOD ADD COLUMN donor_id INTEGER REFERENCES USERS(id)")
        if "accepted_by_ngo_id" not in food_columns:
            cursor.execute("ALTER TABLE FOOD ADD COLUMN accepted_by_ngo_id INTEGER REFERENCES USERS(id)")

        pickup_columns = {
            row["name"] for row in cursor.execute("PRAGMA table_info(PICKUP)").fetchall()
        }
        if "latitude" not in pickup_columns:
            cursor.execute("ALTER TABLE PICKUP ADD COLUMN latitude REAL")
        if "longitude" not in pickup_columns:
            cursor.execute("ALTER TABLE PICKUP ADD COLUMN longitude REAL")
        if "location_updated_at" not in pickup_columns:
            cursor.execute("ALTER TABLE PICKUP ADD COLUMN location_updated_at TEXT")
        if "ngo_id" not in pickup_columns:
            cursor.execute("ALTER TABLE PICKUP ADD COLUMN ngo_id INTEGER REFERENCES USERS(id)")

        # Safely recover legacy pickup ownership only when the NGO name matches
        # exactly one registered NGO account.
        cursor.execute("""
            UPDATE PICKUP
            SET ngo_id = (
                SELECT MIN(u.id)
                FROM USERS u
                WHERE u.role = 'NGO'
                  AND LOWER(TRIM(u.name)) = LOWER(TRIM(PICKUP.ngo_name))
                  AND (
                      SELECT COUNT(*) FROM USERS u2
                      WHERE u2.role = 'NGO'
                        AND LOWER(TRIM(u2.name)) = LOWER(TRIM(PICKUP.ngo_name))
                  ) = 1
            )
            WHERE ngo_id IS NULL
        """)
        cursor.execute("""
            UPDATE FOOD
            SET accepted_by_ngo_id = (
                SELECT p.ngo_id FROM PICKUP p
                WHERE p.food_id = FOOD.id AND p.ngo_id IS NOT NULL
                ORDER BY p.id DESC LIMIT 1
            )
            WHERE accepted_by_ngo_id IS NULL
              AND EXISTS (
                  SELECT 1 FROM PICKUP p
                  WHERE p.food_id = FOOD.id AND p.ngo_id IS NOT NULL
              )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS DONOR_REVIEWS (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                food_id INTEGER NOT NULL,
                donor_id INTEGER NOT NULL,
                ngo_id INTEGER NOT NULL,
                rating INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
                review_text TEXT NOT NULL,
                review_date TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (food_id) REFERENCES FOOD(id),
                FOREIGN KEY (donor_id) REFERENCES USERS(id),
                FOREIGN KEY (ngo_id) REFERENCES USERS(id),
                UNIQUE (food_id, ngo_id)
            )
        """)

        conn.commit()
    finally:
        conn.close()


def register_user(name, email, password, phone, address, role):
    conn = get_connection()
    try:
        conn.execute("""
            INSERT INTO USERS
            (name, email, password, phone, address, role)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (name, email, password, phone, address, role))
        conn.commit()
        return True
    except sqlite3.IntegrityError:
        return False
    finally:
        conn.close()


def login_user(email, password):
    conn = get_connection()
    try:
        return conn.execute("""
            SELECT * FROM USERS WHERE email = ? AND password = ?
        """, (email, password)).fetchone()
    finally:
        conn.close()


def add_food(food_name, quantity, location, prepared_time, best_before, description, donor_id=None):
    conn = get_connection()
    try:
        cursor = conn.execute("""
            INSERT INTO FOOD
            (food_name, quantity, location, prepared_time, best_before,
             description, status, donor_id)
            VALUES (?, ?, ?, ?, ?, ?, 'Available', ?)
        """, (food_name, quantity, location, prepared_time, best_before, description, donor_id))
        conn.commit()
        return cursor.lastrowid
    finally:
        conn.close()


def get_available_food():
    conn = get_connection()
    try:
        return conn.execute("""
            SELECT * FROM FOOD WHERE status = 'Available' ORDER BY id DESC
        """).fetchall()
    finally:
        conn.close()


def get_donor_food(donor_id=None):
    """Return only the logged-in donor's own donations.

    donor_id is required by dashboard routes. Keeping the optional default
    preserves compatibility with any older internal calls, but callers should
    always pass the authenticated donor ID.
    """
    conn = get_connection()
    try:
        if donor_id is None:
            return []
        return conn.execute(
            "SELECT * FROM FOOD WHERE donor_id = ? ORDER BY id DESC",
            (donor_id,)
        ).fetchall()
    finally:
        conn.close()


def get_ngo_food_by_status(ngo_id, status):
    """Return only donations assigned to this NGO for the requested status."""
    if ngo_id is None:
        return []
    conn = get_connection()
    try:
        return conn.execute("""
            SELECT f.*, u.name AS donor_name
            FROM FOOD f
            LEFT JOIN USERS u ON u.id = f.donor_id
            WHERE f.status = ? AND f.accepted_by_ngo_id = ?
            ORDER BY f.id DESC
        """, (status, ngo_id)).fetchall()
    finally:
        conn.close()


def get_available_food_with_donor_ratings():
    """Return available donations with real donor review averages; unrated last."""
    conn = get_connection()
    try:
        return conn.execute("""
            SELECT f.*, u.name AS donor_name,
                   r.average_rating, COALESCE(r.review_count, 0) AS review_count
            FROM FOOD f
            LEFT JOIN USERS u ON u.id = f.donor_id
            LEFT JOIN (
                SELECT donor_id, AVG(rating) AS average_rating, COUNT(*) AS review_count
                FROM DONOR_REVIEWS
                GROUP BY donor_id
            ) r ON r.donor_id = f.donor_id
            WHERE f.status = 'Available'
            ORDER BY
                CASE WHEN r.average_rating IS NULL THEN 1 ELSE 0 END,
                r.average_rating DESC,
                f.id DESC
        """).fetchall()
    finally:
        conn.close()


def get_donor_priority_list():
    """Return one row per donor with available food, ordered by real review average."""
    conn = get_connection()
    try:
        return conn.execute("""
            SELECT u.id AS donor_id, u.name AS donor_name,
                   r.average_rating, COALESCE(r.review_count, 0) AS review_count,
                   a.available_donations, a.donation_count
            FROM USERS u
            JOIN (
                SELECT donor_id,
                       GROUP_CONCAT(food_name, ', ') AS available_donations,
                       COUNT(*) AS donation_count
                FROM FOOD
                WHERE status = 'Available' AND donor_id IS NOT NULL
                GROUP BY donor_id
            ) a ON a.donor_id = u.id
            LEFT JOIN (
                SELECT donor_id, AVG(rating) AS average_rating, COUNT(*) AS review_count
                FROM DONOR_REVIEWS
                GROUP BY donor_id
            ) r ON r.donor_id = u.id
            WHERE u.role = 'Donor'
            ORDER BY
                CASE WHEN r.average_rating IS NULL THEN 1 ELSE 0 END,
                r.average_rating DESC,
                u.name COLLATE NOCASE ASC
        """).fetchall()
    finally:
        conn.close()


def accept_food(food_id, ngo_id=None):
    conn = get_connection()
    try:
        cursor = conn.execute("""
            UPDATE FOOD
            SET status = 'Accepted', accepted_by_ngo_id = ?
            WHERE id = ? AND status = 'Available'
        """, (ngo_id, food_id))
        conn.commit()
        return cursor.rowcount > 0
    finally:
        conn.close()


def create_pickup(food_id, ngo_name, date, time, ngo_id=None):
    conn = get_connection()
    try:
        cursor = conn.execute("""
            INSERT INTO PICKUP (food_id, ngo_name, date, time, status, ngo_id)
            VALUES (?, ?, ?, ?, 'Scheduled', ?)
        """, (food_id, ngo_name, date, time, ngo_id))
        # Older accepted donations may not have an NGO ID yet. Assign the
        # currently authenticated NGO when that legacy donation is scheduled.
        conn.execute("""
            UPDATE FOOD
            SET status = 'Pickup Scheduled',
                accepted_by_ngo_id = COALESCE(accepted_by_ngo_id, ?)
            WHERE id = ? AND status = 'Accepted'
        """, (ngo_id, food_id))
        conn.commit()
        return cursor.lastrowid
    finally:
        conn.close()


def update_food_status(food_id, status):
    conn = get_connection()
    try:
        cursor = conn.execute("UPDATE FOOD SET status = ? WHERE id = ?", (status, food_id))
        conn.commit()
        return cursor.rowcount > 0
    finally:
        conn.close()


def get_food_by_id(food_id):
    conn = get_connection()
    try:
        return conn.execute("SELECT * FROM FOOD WHERE id = ?", (food_id,)).fetchone()
    finally:
        conn.close()


def get_pickup_by_food_id(food_id):
    conn = get_connection()
    try:
        return conn.execute("""
            SELECT * FROM PICKUP WHERE food_id = ? ORDER BY id DESC LIMIT 1
        """, (food_id,)).fetchone()
    finally:
        conn.close()


def get_pickup_by_id(pickup_id):
    conn = get_connection()
    try:
        return conn.execute("SELECT * FROM PICKUP WHERE id = ?", (pickup_id,)).fetchone()
    finally:
        conn.close()


def update_pickup_location(pickup_id, latitude, longitude):
    conn = get_connection()
    try:
        cursor = conn.execute("""
            UPDATE PICKUP SET latitude = ?, longitude = ?,
                location_updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
        """, (latitude, longitude, pickup_id))
        conn.commit()
        return cursor.rowcount > 0
    finally:
        conn.close()


def get_review_eligibility(food_id, ngo_id):
    """Return donation details only when this NGO accepted and completed it."""
    conn = get_connection()
    try:
        return conn.execute("""
            SELECT f.*, u.name AS donor_name
            FROM FOOD f
            JOIN PICKUP p ON p.food_id = f.id
            LEFT JOIN USERS u ON u.id = f.donor_id
            WHERE f.id = ?
              AND f.status = 'Completed'
              AND f.donor_id IS NOT NULL
              AND f.accepted_by_ngo_id = ?
            ORDER BY p.id DESC LIMIT 1
        """, (food_id, ngo_id)).fetchone()
    finally:
        conn.close()


def get_review_by_food_and_ngo(food_id, ngo_id):
    conn = get_connection()
    try:
        return conn.execute("""
            SELECT * FROM DONOR_REVIEWS WHERE food_id = ? AND ngo_id = ?
        """, (food_id, ngo_id)).fetchone()
    finally:
        conn.close()


def add_donor_review(food_id, donor_id, ngo_id, rating, review_text):
    """Insert one review per NGO per donation after validating completion/ownership."""
    conn = get_connection()
    try:
        eligible = conn.execute("""
            SELECT f.donor_id
            FROM FOOD f
            JOIN PICKUP p ON p.food_id = f.id
            WHERE f.id = ?
              AND f.status = 'Completed'
              AND f.donor_id IS NOT NULL
              AND f.accepted_by_ngo_id = ?
            ORDER BY p.id DESC LIMIT 1
        """, (food_id, ngo_id)).fetchone()

        if not eligible or eligible["donor_id"] is None or eligible["donor_id"] != donor_id:
            return False

        conn.execute("""
            INSERT INTO DONOR_REVIEWS
            (food_id, donor_id, ngo_id, rating, review_text)
            VALUES (?, ?, ?, ?, ?)
        """, (food_id, donor_id, ngo_id, rating, review_text))
        conn.commit()
        return True
    except sqlite3.IntegrityError:
        return False
    finally:
        conn.close()
