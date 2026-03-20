import os

from flask import Flask, render_template, request, redirect, url_for, session, flash
import pymysql
import re
import logging
from datetime import datetime, timedelta

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "secret gani")
app.config["SESSION_COOKIE_SECURE"] = os.environ.get("VERCEL") == "1"


logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


logger.info("Flask app initialized")


_connection = None


def get_connection():
    global _connection

    if _connection is not None:
        try:
            _connection.ping(reconnect=True)
            return _connection
        except Exception:
            logger.warning("Existing database connection is no longer usable; reconnecting")

    _connection = pymysql.connect(
        host=os.environ.get("DB_HOST", "localhost"),
        user=os.environ.get("DB_USER", "root"),
        password=os.environ.get("DB_PASSWORD", "malupiton002"),
        database=os.environ.get("DB_NAME", "smartpos"),
        port=int(os.environ.get("DB_PORT", "3306")),
        cursorclass=pymysql.cursors.DictCursor,
        connect_timeout=10,
    )
    return _connection


class ConnectionProxy:
    def __getattr__(self, name):
        return getattr(get_connection(), name)


connection = ConnectionProxy()


def normalize_gadget_category(value):
    raw_value = str(value or "").strip()
    normalized = raw_value.casefold()

    if normalized == "all":
        return "all"
    if normalized in {"phone", "phones", "mobile", "mobiles", "smartphone", "smartphones"}:
        return "Phone"
    if normalized in {"tablet", "tablets", "ipad", "ipads"}:
        return "Tablet"
    if normalized in {"desktop", "desktops", "pc", "pcs", "computer", "computers"}:
        return "Desktop"
    if normalized in {"accessory", "accessories", "gadget accessory", "gadget accessories"}:
        return "Accessories"

    return raw_value.title() if raw_value else "Accessories"


def ensure_delivery_confirmations_table():
    with connection.cursor() as cursor:
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS delivery_confirmations (
                order_id INT NOT NULL PRIMARY KEY,
                user_id INT NOT NULL,
                confirmed_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
    connection.commit()


def ensure_order_status_updates_table():
    with connection.cursor() as cursor:
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS order_status_updates (
                order_id INT NOT NULL PRIMARY KEY,
                status VARCHAR(50) NOT NULL,
                updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
    connection.commit()

@app.route("/")
def landing():
    return render_template("landing.html")

@app.route("/about")
def about():
    return render_template("about.html")


@app.route("/contact")
def contact():
    return render_template("contact.html")

@app.route('/contact_support', methods=['POST'])
def contact_support():
    message = request.form.get('message', '').strip()
    email = request.form.get('email', '').strip()
    contact = request.form.get('contact', '').strip()

    if not message:
        flash('Message cannot be empty', 'danger')
        return redirect(url_for('contact'))

    if not re.match(r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$', email):
        flash('Invalid email format', 'danger')
        return redirect(url_for('contact'))

    if not contact.isdigit() or len(contact) > 11:
        flash('Contact must be numeric and up to 11 digits', 'danger')
        return redirect(url_for('contact'))

    user_id = session.get('user_id')
    user_name = session.get('user_name')

    timestamp = datetime.utcnow().isoformat()
    logger.info(f"Support message received: ts={timestamp} user_id={user_id} user_name={user_name} email={email} contact={contact} message={message}")

    flash('Your message has been received. We will get back to you shortly.', 'success')
    return redirect(url_for('contact'))

@app.route("/signin", methods=["GET", "POST"])
def signin():
    if request.method == "POST":
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "").strip()

        if not email or not password:
            flash("Email and password are required", "danger")
            return redirect(url_for("signin"))

        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT * FROM `user` WHERE user_email=%s", (email,))
                user = cursor.fetchone()
                if not user:
                    flash("Invalid email or password", "danger")
                    return redirect(url_for("signin"))
        except Exception as e:
            flash("Database error", "danger")
            return redirect(url_for("signin"))

        if user and user["user_password"] == password:
            session["user_id"] = user["user_id"]
            session["user_name"] = user["user_name"]
            session["role"] = user["role"]
            flash("Signed in successfully", "success")

            if user["role"] == "admin":
                return redirect(url_for("admin"))
            elif user["role"] == "driver":
                return redirect(url_for("driver"))
            else:
                return redirect(url_for("home"))

        flash("Invalid email or password", "danger")
        return redirect(url_for("signin"))

    return render_template("signin.html")

@app.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        contact = request.form.get("contact", "").strip()
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "").strip()
        address = request.form.get("address", "").strip()

        if not username or not contact or not email or not password or not address:
            flash("All fields are required", "danger")
            return redirect(url_for("signup"))

        if not re.match(r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$', email):
            flash("Invalid email format", "danger")
            return redirect(url_for("signup"))

        if len(password) < 8 or not re.search(r'[a-z]', password) or not re.search(r'[A-Z]', password) or not re.search(r'\d', password):
            flash("Password must be at least 8 characters long and contain at least one lowercase letter, one uppercase letter, and one number.", "danger")
            return redirect(url_for("signup"))

        if not contact.isdigit() or len(contact) > 11:
            flash("Contact must be a valid number with up to 11 digits", "danger")
            return redirect(url_for("signup"))

        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT * FROM `user` WHERE user_email=%s", (email,))
                if cursor.fetchone():
                    flash("Email already registered", "danger")
                    return redirect(url_for("signup"))
                cursor.execute(
                    "INSERT INTO `user` (user_name,user_contact, user_email, user_password, role) "
                    "VALUES (%s, %s, %s, %s, %s)",
                    (username, contact, email, password, "user")
                )
                user_id = cursor.lastrowid
                cursor.execute(
                    "INSERT INTO user_addresses (user_id, address) VALUES (%s, %s)",
                    (user_id, address)
                )
                connection.commit()
        except Exception as e:
            flash("Database error", "danger")
            return redirect(url_for("signup"))
        flash("Account created successfully. Please sign in.", "success")
        return redirect(url_for("signin"))
    return render_template("signup.html")

@app.route("/admin")
def admin():
    if session.get("role") != "admin":
        flash("Access denied", "danger")
        return redirect(url_for("signin"))
    return render_template("admin.html", username=session.get("user_name"))

@app.route("/admin/dashboard")
def admin_dashboard():
    if session.get("role") != "admin":
        flash("Access denied", "danger")
        return redirect(url_for("signin"))
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) as total_orders FROM transactions")
            total_orders = cursor.fetchone()["total_orders"]
            cursor.execute("SELECT SUM(total_price) as total_sales FROM transactions")
            total_sales = cursor.fetchone()["total_sales"] or 0
            cursor.execute("SELECT COUNT(*) as active_users FROM `user`")
            active_users = cursor.fetchone()["active_users"]
    except Exception as e:
        flash("Database error")
        total_orders = 0
        total_sales = 0
        active_users = 0
    return render_template(
        "admin_dashboard.html",
        total_orders=total_orders,
        total_sales=total_sales,
        active_users=active_users,
        username=session.get("user_name"),
    )

@app.route("/driver")
def driver():
    if session.get("role") != "driver":
        flash("Access denied")
        return redirect(url_for("signin"))
    return render_template("driver_dashboard.html", username=session.get("user_name"))

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("landing"))

@app.route("/home")
def home():
    if "user_id" not in session:
        return redirect(url_for("signin"))
    return render_template("home.html", username=session.get("user_name"))

@app.route("/shop")
def shop():
    if "user_id" not in session:
        flash("Please sign in first")
        return redirect(url_for("signin"))
    category = normalize_gadget_category(request.args.get("category", "all"))
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT * FROM gadgets ORDER BY category, gadget_name")
            gadgets = cursor.fetchall()
            cursor.execute("SELECT user_name, user_contact FROM `user` WHERE user_id=%s", (session["user_id"],))
            user_data = cursor.fetchone()
            cursor.execute("SELECT address FROM user_addresses WHERE user_id=%s", (session["user_id"],))
            addr = cursor.fetchone()
            user = {
                "user_name": user_data["user_name"] if user_data else "",
                "user_contact": user_data["user_contact"] if user_data else "",
                "user_address": addr["address"] if addr else ""
            }
    except Exception as e:
        flash("Database error")
        gadgets = []
        user = {"user_name": "", "user_contact": "", "user_address": ""}

    for gadget in gadgets:
        gadget["category"] = normalize_gadget_category(gadget.get("category"))

    if category != "all":
        gadgets = [g for g in gadgets if g.get("category") == category]

    return render_template("shop.html", gadgets=gadgets, current_category=category, user=user)

@app.route("/cart")
def cart():
    if "user_id" not in session:
        flash("Please sign in first")
        return redirect(url_for("signin"))

    user_name = session.get("user_name")

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT o.order_id, o.gadget_name, o.quantity, o.total_price, d.gadget_price, d.gadget_id, d.image_url "
                "FROM orders o "
                "JOIN gadgets d ON o.gadget_name = d.gadget_name "
                "WHERE o.user_name=%s",
                (user_name,),
            )
            order_items = cursor.fetchall()
            cursor.execute("SELECT user_name, user_contact FROM `user` WHERE user_id=%s", (session["user_id"],))
            user_data = cursor.fetchone()
            cursor.execute("SELECT address FROM user_addresses WHERE user_id=%s", (session["user_id"],))
            addr = cursor.fetchone()
            user = {
                "user_name": user_data["user_name"] if user_data else "",
                "user_contact": user_data["user_contact"] if user_data else "",
                "user_address": addr["address"] if addr else ""
            }
    except Exception as e:
        flash("Database error")
        order_items = []
        user = {"user_name": "", "user_contact": "", "user_address": ""}

    cart = []
    for item in order_items:
        cart.append(
            {
                "gadget_id": item["gadget_id"],
                "gadget_name": item["gadget_name"],
                "price": float(item["gadget_price"]),
                "quantity": item["quantity"],
                "total": float(item["total_price"]),
                "image_url": item.get("image_url"),
            }
        )

    session["cart"] = cart
    total = 0
    for item in cart:
        total += item["price"] * item["quantity"]
    return render_template("cart.html", orders=cart, total=total, user=user)

@app.route("/add_to_cart/<int:gadget_id>", methods=["GET", "POST"])
def add_to_cart(gadget_id):
    if "user_id" not in session:
        flash("Please sign in first")
        return redirect(url_for("signin"))

    if request.method == "POST":
        quantity_str = request.form.get("quantity", "1")
        if quantity_str.isdigit():
            quantity = int(quantity_str)
        else:
            quantity = 1
    else:
        quantity_str = request.args.get("quantity", "1")
        if quantity_str.isdigit():
            quantity = int(quantity_str)
        else:
            quantity = 1

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT gadget_id, gadget_name, gadget_price, gadget_stocks FROM gadgets WHERE gadget_id=%s",
                (gadget_id,),
            )
            gadget = cursor.fetchone()

        if not gadget:
            flash("Gadget not found")
            return redirect(url_for("shop"))

        stock = gadget.get("gadget_stocks")
        if stock is not None and quantity > stock:
            flash("Only {stock} items left in stock for {gadget}.".format(stock=stock, gadget=gadget.get('gadget_name')))
            return redirect(url_for("shop"))

        user_name = session.get("user_name")
        total_price = float(gadget["gadget_price"]) * quantity

        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT order_id, quantity FROM orders WHERE user_name=%s AND gadget_name=%s",
                (user_name, gadget["gadget_name"]),
            )
            existing_order = cursor.fetchone()

            if existing_order:
                new_quantity = existing_order["quantity"] + quantity
                new_total = float(gadget["gadget_price"]) * new_quantity
                cursor.execute(
                    "UPDATE orders SET quantity=%s, total_price=%s WHERE order_id=%s",
                    (new_quantity, new_total, existing_order["order_id"]),
                )
            else:
                cursor.execute("SELECT MAX(order_id) FROM orders")
                result = cursor.fetchone()
                max_order_id = result["MAX(order_id)"] if result else None
                new_order_id = (max_order_id or 1000) + 1
                cursor.execute(
                    "INSERT INTO orders (order_id, gadget_name, user_name, quantity, total_price) VALUES (%s, %s, %s, %s, %s)",
                    (new_order_id, gadget["gadget_name"], user_name, quantity, total_price),
                )
            connection.commit()
    except Exception as e:
            flash(f"Database error: {str(e)}")
            return redirect(url_for("shop"))

    flash("Added to cart", "success")
    if request.form.get("buy_now"):
        return redirect(url_for("cart"))
    return redirect(request.referrer or url_for("shop"))

@app.route("/update_quantity/<int:gadget_id>", methods=["POST"])
def update_quantity(gadget_id):
    if "user_id" not in session:
        flash("Please sign in first")
        return redirect(url_for("signin"))

    action = request.form.get("action")
    user_name = session.get("user_name")

    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT gadget_price, gadget_stocks FROM gadgets WHERE gadget_id=%s", (gadget_id,))
            gadget = cursor.fetchone()
            if not gadget:
                if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                    return {"error": "Gadget not found"}, 404
                flash("Gadget not found")
                return redirect(url_for("cart"))

            cursor.execute("SELECT quantity FROM orders WHERE user_name=%s AND gadget_name=(SELECT gadget_name FROM gadgets WHERE gadget_id=%s)", (user_name, gadget_id))
            order = cursor.fetchone()
            if not order:
                if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                    return {"error": "Item not in cart"}, 404
                flash("Item not in cart")
                return redirect(url_for("cart"))

            current_quantity = order["quantity"]
            if action == "increase":
                new_quantity = current_quantity + 1
            elif action == "decrease":
                new_quantity = current_quantity - 1
            else:
                flash("Invalid action")
                return redirect(url_for("cart"))

            if new_quantity <= 0:
                cursor.execute("DELETE FROM orders WHERE user_name=%s AND gadget_name=(SELECT gadget_name FROM gadgets WHERE gadget_id=%s)", (user_name, gadget_id))
                connection.commit()
                if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                    with connection.cursor() as c2:
                        c2.execute("SELECT SUM(total_price) as total FROM orders WHERE user_name=%s", (user_name,))
                        total_result = c2.fetchone()
                        total = float(total_result["total"] or 0)
                    return {"quantity": 0, "subtotal": "0.00", "total": "%.2f" % total}
                flash("Item removed from cart", "success")
                return redirect(url_for("cart"))

            if new_quantity > gadget["gadget_stocks"]:
                if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                    return {"error": "Only %s items left in stock." % gadget['gadget_stocks']}, 400
                flash("Only {stock} items left in stock.".format(stock=gadget['gadget_stocks']))
                return redirect(url_for("cart"))

            total_price = float(gadget["gadget_price"]) * new_quantity
            cursor.execute("UPDATE orders SET quantity=%s, total_price=%s WHERE user_name=%s AND gadget_name=(SELECT gadget_name FROM gadgets WHERE gadget_id=%s)", (new_quantity, total_price, user_name, gadget_id))
            connection.commit()
    except Exception as e:
        logger.error(f"Database error in update_quantity: {str(e)}")
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return {"error": "Database error"}, 500
        flash("Database error")
        return redirect(url_for("cart"))

    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT o.quantity, o.total_price, d.gadget_price FROM orders o JOIN gadgets d ON o.gadget_name = d.gadget_name WHERE o.user_name=%s AND d.gadget_id=%s", (user_name, gadget_id))
                row = cursor.fetchone()
                qty = row['quantity'] if row else 0
                item_subtotal = float(row['total_price']) if row else 0.0
                cursor.execute("SELECT SUM(total_price) as total FROM orders WHERE user_name=%s", (user_name,))
                total_result = cursor.fetchone()
                total = float(total_result['total'] or 0)
        except Exception as e:
            logger.error(f"Database error preparing AJAX response in update_quantity: {str(e)}")
            return {"error": "Database error"}, 500
        return {"quantity": qty, "subtotal": "%.2f" % item_subtotal, "total": "%.2f" % total}

    flash("Quantity updated", "success")
    return redirect(url_for("cart"))

@app.route("/remove_from_cart/<int:gadget_id>", methods=["POST"])
def remove_from_cart(gadget_id):
    if "user_id" not in session:
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return {"error": "Please sign in first"}, 401
        flash("Please sign in first", "danger")
        return redirect(url_for("signin"))

    cart = []
    for item in session.get("cart", []):
        if item["gadget_id"] != gadget_id:
            cart.append(item)
    user_name = session.get("user_name")

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "DELETE FROM orders WHERE user_name=%s AND gadget_name=(SELECT gadget_name FROM gadgets WHERE gadget_id=%s)",
                (user_name, gadget_id),
            )
            cursor.execute("SELECT SUM(total_price) as total FROM orders WHERE user_name=%s", (user_name,))
            total_result = cursor.fetchone()
            total = float(total_result["total"] or 0)
            connection.commit()
    except Exception as e:
        logger.error(f"Database error in remove_from_cart: {str(e)}")
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return {"error": "Database error"}, 500
        flash("Database error")
        return redirect(url_for("cart"))

    session["cart"] = cart
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return {"total": "%.2f" % total}
    return redirect(url_for("cart"))

@app.route("/confirm_purchase", methods=["POST"])
def confirm_purchase():
    if "user_id" not in session:
        flash("Please sign in first")
        return redirect(url_for("signin"))

    name = request.form.get("name", "").strip()
    contact = request.form.get("contact", "").strip()
    address = request.form.get("address", "").strip()

    gadget_id_str = request.form.get("gadget_id")
    if gadget_id_str:
        try:
            gadget_id = int(gadget_id_str)
        except ValueError:
            flash("Invalid gadget")
            return redirect(url_for("shop"))

        quantity_str = request.form.get("quantity", "1")
        if quantity_str.isdigit():
            quantity = int(quantity_str)
        else:
            quantity = 1

        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT gadget_id, gadget_name, gadget_price, gadget_stocks FROM gadgets WHERE gadget_id=%s", (gadget_id,))
                gadget = cursor.fetchone()

            if not gadget:
                flash("Gadget not found")
                return redirect(url_for("shop"))

            if gadget["gadget_stocks"] < quantity:
                flash("Insufficient stock for " + gadget['gadget_name'] + ". Only " + str(gadget['gadget_stocks']) + " left.")
                return redirect(url_for("shop"))

            payment_method = request.form.get("payment_method", "COD").strip()

            name = session.get("user_name")
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT user_contact FROM `user` WHERE user_id=%s", (session["user_id"],))
                    contact_data = cursor.fetchone()
                    contact = contact_data["user_contact"] if contact_data else ""
                    cursor.execute("SELECT address FROM user_addresses WHERE user_id=%s", (session["user_id"],))
                    addr_data = cursor.fetchone()
                    address = addr_data["address"] if addr_data else ""
            except Exception as e:
                contact = ""
                address = ""

            with connection.cursor() as cursor:
                cursor.execute(
                    "INSERT INTO order_history (user_id) "
                    "VALUES (%s)",
                    (session["user_id"],)
                )
                order_id = cursor.lastrowid
                connection.commit()

            with connection.cursor() as cursor:
                total_price = float(gadget["gadget_price"]) * quantity
                delivery_fee = 50.0
                total_with_fee = total_price + delivery_fee
                cursor.execute(
                    "INSERT INTO transactions "
                    "(order_id, user_id, user_name, user_contact, gadget_name, quantity, payment_method, sub_total, delivery_fee, total_price, user_address, driver_id, status) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                    (
                        order_id,
                        session["user_id"],
                        name,
                        contact,
                        gadget["gadget_name"],
                        quantity,
                        payment_method,
                        total_price,
                        delivery_fee,
                        total_with_fee,
                        address,
                        None,
                        'pending',
                    ),
                )
                cursor.execute(
                    "INSERT INTO order_items (order_id, gadget_name, quantity, price, total) "
                    "VALUES (%s, %s, %s, %s, %s)",
                    (order_id, gadget["gadget_name"], quantity, float(gadget["gadget_price"]), total_price),
                )
                cursor.execute(
                    "UPDATE gadgets SET gadget_stocks = gadget_stocks - %s WHERE gadget_id = %s",
                    (quantity, gadget_id),
                )
                connection.commit()
            with connection.cursor() as cursor:
                cursor.execute("SELECT user_id FROM `user` WHERE role='crew'")
                crews = cursor.fetchall()
                for crew in crews:
                    cursor.execute("INSERT INTO crew (user_id, order_id, status) VALUES (%s, %s, 'assigned')", (crew["user_id"], order_id))
                connection.commit()
        except Exception as e:
            logger.error(f"Database error in confirm_purchase single: {str(e)}")
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return ({"error": "Database error"}), 500
            else:
                flash(f"Database error: {str(e)}")
                return redirect(url_for("shop"))

        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return ({"success": True, "message": "Purchase confirmed!"})
        else:
            flash("Purchase confirmed!", "success")
            return redirect(url_for("shop"))
    else:
        try:
            user_name = session.get("user_name")
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT o.order_id, o.gadget_name, o.quantity, o.total_price, d.gadget_price, d.gadget_id "
                    "FROM orders o "
                    "JOIN gadgets d ON o.gadget_name = d.gadget_name "
                    "WHERE o.user_name=%s",
                    (user_name,),
                )
                order_items = cursor.fetchall()

            cart = []
            for item in order_items:
                cart.append(
                    {
                        "gadget_id": item["gadget_id"],
                        "gadget_name": item["gadget_name"],
                        "price": float(item["gadget_price"]),
                        "quantity": item["quantity"],
                        "total": float(item["total_price"]),
                    }
                )

            session["cart"] = cart

            selected_gadget_ids = [int(gid) for gid in request.form.getlist("selected_gadgets")]
            cart = [item for item in cart if item["gadget_id"] in selected_gadget_ids]

            if not cart:
                flash("No item selected")
                return redirect(url_for("cart"))

            payment_method = request.form.get("payment_method", "COD").strip()

            try:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT user_contact FROM `user` WHERE user_id=%s", (session["user_id"],))
                    contact_data = cursor.fetchone()
                    contact = contact_data["user_contact"] if contact_data else ""
                    cursor.execute("SELECT address FROM user_addresses WHERE user_id=%s", (session["user_id"],))
                    addr_data = cursor.fetchone()
                    address = addr_data["address"] if addr_data else ""
            except Exception as e:
                contact = ""
                address = ""



            with connection.cursor() as cursor:
                cursor.execute(
                    "INSERT INTO order_history (user_id) "
                    "VALUES (%s)",
                    (session["user_id"],)
                )
                order_id = cursor.lastrowid
                connection.commit()

            sub_total = sum(item["total"] for item in cart)
            delivery_fee = 50.0
            total_price = sub_total + delivery_fee

            with connection.cursor() as cursor:
                cursor.execute(
                    "INSERT INTO transactions "
                    "(order_id, user_id, user_name, user_contact, payment_method, sub_total, delivery_fee, total_price, user_address, driver_id, status) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                    (
                        order_id,
                        session["user_id"],
                        session["user_name"],
                        contact,
                        payment_method,
                        sub_total,
                        delivery_fee,
                        total_price,
                        address,
                        None,
                        'pending',
                    ),
                )
                for item in cart:
                    cursor.execute(
                        "INSERT INTO order_items (order_id, gadget_name, quantity, price, total) "
                        "VALUES (%s, %s, %s, %s, %s)",
                        (order_id, item["gadget_name"], item["quantity"], item["price"], item["total"]),
                    )
                    cursor.execute(
                        "UPDATE gadgets SET gadget_stocks = gadget_stocks - %s WHERE gadget_id = %s",
                        (item["quantity"], item["gadget_id"]),
                    )
                total_quantity = sum(item["quantity"] for item in cart)
                gadget_names = ", ".join(item["gadget_name"] for item in cart)
                cursor.execute(
                    "UPDATE transactions SET quantity = %s, gadget_name = %s WHERE order_id = %s",
                    (total_quantity, gadget_names, order_id),
                )
                connection.commit()
            with connection.cursor() as cursor:
                cursor.execute("SELECT user_id FROM `user` WHERE role='crew'")
                crews = cursor.fetchall()
                for crew in crews:
                    cursor.execute("INSERT INTO crew (user_id, order_id, status) VALUES (%s, %s, 'assigned')", (crew["user_id"], order_id))
                connection.commit()
            with connection.cursor() as cursor:
                for gadget_id in selected_gadget_ids:
                    cursor.execute(
                        "DELETE FROM orders WHERE user_name=%s AND gadget_name=(SELECT gadget_name FROM gadgets WHERE gadget_id=%s)",
                        (user_name, gadget_id),
                    )
                connection.commit()
        except Exception as e:
            logger.error(f"Database error in confirm_purchase cart: {str(e)}")
            flash(f"Database error: {str(e)}")
            return redirect(url_for("cart"))

        session.pop("cart", None)
        flash("Purchase confirmed!", "success")
        return redirect(url_for("cart"))

@app.route("/orderhistory")
def orderhistory():
    user_id = session.get("user_id")
    if not user_id:
        flash("Please sign in first")
        return redirect(url_for("signin"))
    try:
        ensure_delivery_confirmations_table()
        ensure_order_status_updates_table()
        with connection.cursor() as cursor:
            if session.get("role") == "admin":
                cursor.execute(
                    "SELECT t.*, oi.gadget_name as item_gadget_name, oi.quantity as item_quantity, oi.price, oi.total, "
                    "g.image_url as item_image_url, d.user_name as driver_name, "
                    "CASE WHEN dc.order_id IS NULL THEN 0 ELSE 1 END as delivery_confirmed, "
                    "dc.confirmed_at as delivery_confirmed_at, osu.updated_at as status_updated_at "
                    "FROM transactions t "
                    "LEFT JOIN order_items oi ON t.order_id = oi.order_id "
                    "LEFT JOIN gadgets g ON oi.gadget_name = g.gadget_name "
                    "LEFT JOIN `user` d ON t.driver_id = d.user_id "
                    "LEFT JOIN delivery_confirmations dc ON t.order_id = dc.order_id "
                    "LEFT JOIN order_status_updates osu ON t.order_id = osu.order_id "
                    "WHERE t.status != 'delivered' ORDER BY t.order_id DESC"
                )
            else:
                cursor.execute(
                    "SELECT t.*, oi.gadget_name as item_gadget_name, oi.quantity as item_quantity, oi.price, oi.total, "
                    "g.image_url as item_image_url, d.user_name as driver_name, "
                    "CASE WHEN dc.order_id IS NULL THEN 0 ELSE 1 END as delivery_confirmed, "
                    "dc.confirmed_at as delivery_confirmed_at, osu.updated_at as status_updated_at "
                    "FROM transactions t "
                    "LEFT JOIN order_items oi ON t.order_id = oi.order_id "
                    "LEFT JOIN gadgets g ON oi.gadget_name = g.gadget_name "
                    "LEFT JOIN `user` d ON t.driver_id = d.user_id "
                    "LEFT JOIN delivery_confirmations dc ON t.order_id = dc.order_id "
                    "LEFT JOIN order_status_updates osu ON t.order_id = osu.order_id "
                    "WHERE t.user_id=%s ORDER BY t.order_id DESC",
                    (user_id,),
                )
            rows = cursor.fetchall()
    except Exception as e:
        flash("Database error")
        return redirect(url_for("home"))

    grouped_orders = {}
    for row in rows:
        oid = row["order_id"]
        if oid not in grouped_orders:
            grouped_orders[oid] = {
                'summary': {
                    'order_id': row['order_id'],
                    'user_id': row['user_id'],
                    'user_name': row['user_name'],
                    'user_contact': row['user_contact'],
                    'payment_method': row['payment_method'],
                    'sub_total': row['sub_total'],
                    'delivery_fee': row['delivery_fee'],
                    'total_price': row['total_price'],
                    'user_address': row['user_address'],
                    'status': row['status'],
                    'driver_id': row.get('driver_id'),
                    'driver_name': row.get('driver_name'),
                    'delivery_confirmed': bool(row.get('delivery_confirmed')),
                    'delivery_confirmed_at': row.get('delivery_confirmed_at'),
                    'status_updated_at': row.get('status_updated_at')
                },
                'items': []
            }
        if row['item_gadget_name']:
            grouped_orders[oid]['items'].append({
                'gadget_name': row['item_gadget_name'],
                'quantity': row['item_quantity'],
                'price': row['price'],
                'total': row['total'],
                'image_url': row.get('item_image_url')
            })

    for oid, order in grouped_orders.items():
        order['all_delivered'] = order['summary']['status'] == 'delivered'

    return render_template("orderhistory.html", grouped_orders=grouped_orders)

@app.route("/order_status/<int:order_id>")
def order_status(order_id):
    user_id = session.get("user_id")
    if not user_id:
        flash("Please sign in first")
        return redirect(url_for("signin"))
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT * FROM transactions WHERE order_id=%s AND user_id=%s", (order_id, user_id))
            items = cursor.fetchall()
    except Exception as e:
        flash("Database error")
        return redirect(url_for("orderhistory"))
    if not items:
        flash("Order not found")
        return redirect(url_for("orderhistory"))
    return render_template("order_status.html", order_id=order_id, items=items)

@app.route("/profile")
def profile():
    if "user_id" not in session:
        flash("Please sign in first")
        return redirect(url_for("signin"))
    try:    
        with connection.cursor() as cursor:
            cursor.execute("SELECT user_name, user_contact, user_email FROM `user` WHERE user_id=%s", (session["user_id"],))
            user = cursor.fetchone()
            cursor.execute("SELECT address FROM user_addresses WHERE user_id=%s", (session["user_id"],))
            addr = cursor.fetchone()
            user["user_address"] = addr["address"] if addr else ""
    except Exception as e:
        flash("Database error")
        return redirect(url_for("home"))
    return render_template("profile.html", user=user)

@app.route("/admin/menu", methods=["GET", "POST"])
def admin_menu():
    if session.get("role") != "admin":
        flash("Access denied")
        return redirect(url_for("signin"))

    raw_category = request.form.get("current_category", request.args.get("category", "all"))
    current_category = "add_new_gadget" if raw_category == "add_new_gadget" else normalize_gadget_category(raw_category)

    if request.method == "POST":
        action = request.form.get("action")
        if action == "update":
            gadget_id = request.form.get("gadget_id")
            new_price = request.form.get("price")
            new_stocks = request.form.get("stock")
            new_category = request.form.get("category", "Phone").strip()

            if new_price.replace('.', '', 1).isdigit() and new_stocks.isdigit():
                new_price_float = float(new_price)
                new_stocks_int = int(new_stocks)
            else:
                flash("Invalid price or stock value")
                return redirect(url_for("admin_menu", category=current_category))

            try:
                with connection.cursor() as cursor:
                    cursor.execute(
                        "UPDATE gadgets SET gadget_price=%s, gadget_stocks=%s, category=%s WHERE gadget_id=%s",
                        (new_price_float, new_stocks_int, new_category, gadget_id),
                    )
                    connection.commit()
                flash("Gadget updated successfully", "success")
            except Exception as e:
                logger.error(f"Database error in admin_menu update: {str(e)}")
                flash("Database error")
                return redirect(url_for("admin_menu", category=current_category))
        elif action == "add":
            gadget_name = request.form.get("gadget_name", "").strip()
            gadget_disc = request.form.get("gadget_disc", "").strip()
            gadget_price_str = request.form.get("gadget_price", "")
            gadget_stocks_str = request.form.get("gadget_stocks", "")
            category = request.form.get("category", "Phone")

            if not gadget_name or not gadget_disc or not gadget_price_str or not gadget_stocks_str:
                flash("All fields are required for adding a gadget")
                return redirect(url_for("admin_menu", category=current_category))

            try:
                gadget_price = float(gadget_price_str)
                gadget_stocks = int(gadget_stocks_str)
            except ValueError:
                flash("Invalid price or stock value")
                return redirect(url_for("admin_menu", category=current_category))

            try:
                with connection.cursor() as cursor:
                    cursor.execute(
                        "INSERT INTO gadgets (gadget_name, gadget_disc, gadget_price, gadget_stocks, category) VALUES (%s, %s, %s, %s, %s)",
                        (gadget_name, gadget_disc, gadget_price, gadget_stocks, category),
                    )
                    connection.commit()
                flash("Gadget added successfully", "success")
            except Exception as e:
                logger.error(f"Database error in admin_menu add: {str(e)}")
                flash("Database error")
                return redirect(url_for("admin_menu", category=current_category))
        return redirect(url_for("admin_menu", category=current_category))

    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT * FROM gadgets ORDER BY category, gadget_name")
            gadgets = cursor.fetchall()
    except Exception as e:
        logger.error(f"Database error loading admin_menu: {str(e)}")
        flash("Database error")
        gadgets = []

    for gadget in gadgets:
        gadget["category"] = normalize_gadget_category(gadget.get("category"))

    if current_category not in {"all", "add_new_gadget"}:
        gadgets = [g for g in gadgets if g.get("category") == current_category]

    return render_template("admin_manage_menu.html", gadgets=gadgets, current_category=current_category)

@app.route("/admin/orders")
def admin_orders():
    if session.get("role") != "admin":
        flash("Access denied", "danger")
        return redirect(url_for("signin"))
    try:
        ensure_order_status_updates_table()
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT "
                "t.order_id, t.user_id, t.user_name, t.user_contact, t.payment_method, "
                "t.sub_total, t.delivery_fee, t.total_price, t.user_address, t.status, t.driver_id, "
                "d.user_name AS driver_name, osu.updated_at AS status_updated_at, "
                "oi.gadget_name AS item_gadget_name, oi.quantity AS item_quantity, oi.price AS item_price, oi.total AS item_total, "
                "g.image_url AS item_image_url "
                "FROM transactions t "
                "LEFT JOIN order_items oi ON t.order_id = oi.order_id "
                "LEFT JOIN `user` d ON t.driver_id = d.user_id "
                "LEFT JOIN order_status_updates osu ON t.order_id = osu.order_id "
                "LEFT JOIN gadgets g ON oi.gadget_name = g.gadget_name "
                "WHERE t.status != 'delivered' "
                "ORDER BY t.order_id DESC"
            )
            rows = cursor.fetchall()
            cursor.execute("SELECT user_id, user_name FROM `user` WHERE role='driver'")
            drivers = cursor.fetchall()
    except Exception as e:
        logger.error(f"Database error loading admin_orders: {str(e)}")
        flash("Database error")
        rows = []
        drivers = []
    grouped_orders = {}
    for row in rows:
        oid = row["order_id"]
        if oid not in grouped_orders:
            grouped_orders[oid] = {
                'summary': {
                    'order_id': row['order_id'],
                    'user_id': row['user_id'],
                    'user_name': row['user_name'],
                    'user_contact': row['user_contact'],
                    'payment_method': row['payment_method'],
                    'sub_total': row['sub_total'],
                    'delivery_fee': row['delivery_fee'],
                    'total_price': row['total_price'],
                    'user_address': row['user_address'],
                    'status': row['status'],
                    'driver_id': row.get('driver_id'),
                    'driver_name': row.get('driver_name'),
                    'status_updated_at': row.get('status_updated_at')
                },
                'items': []
            }
        if row.get('item_gadget_name'):
            grouped_orders[oid]['items'].append({
                'gadget_name': row['item_gadget_name'],
                'quantity': row['item_quantity'],
                'price': row['item_price'],
                'total': row['item_total'],
                'image_url': row.get('item_image_url')
            })
    return render_template("admin_orders.html", grouped_orders=grouped_orders, drivers=drivers)

@app.route("/assign_driver/<int:order_id>", methods=["POST"])
def assign_driver(order_id):
    if session.get("role") != "admin":
        flash("Access denied", "danger")
        return redirect(url_for("signin"))
    driver_id = request.form.get("driver_id")
    try:
        with connection.cursor() as cursor:
            cursor.execute("UPDATE transactions SET driver_id=%s WHERE order_id=%s", (driver_id, order_id))
            connection.commit()
        flash("Driver assigned successfully!", "success")
    except Exception as e:
        flash("Database error")
        return redirect(url_for("admin_orders"))
    return redirect(url_for("admin_orders"))

@app.route("/admin/user", methods=["GET", "POST"])
def admin_user():
    if session.get("role") != "admin":
        flash("Access denied", "danger")
        return redirect(url_for("signin"))
    if request.method == "POST":
        action = request.form.get("action")
        try:
            with connection.cursor() as cursor:
                if action == "update_role":
                    user_id = request.form.get("user_id", "").strip()
                    role = request.form.get("role", "").strip()
                    if not user_id or not role:
                        flash("User and role are required", "danger")
                        return redirect(url_for("admin_user"))
                    cursor.execute("UPDATE `user` SET role=%s WHERE user_id=%s", (role, user_id))
                    connection.commit()
                    if str(user_id) == str(session.get("user_id")):
                        session["role"] = role
                    flash("Role updated", "success")
                elif action == "delete":
                    user_id = request.form.get("user_id", "").strip()
                    if str(user_id) == str(session.get("user_id")):
                        flash("Cannot delete your own account", "danger")
                    else:
                        cursor.execute("SELECT user_name FROM `user` WHERE user_id=%s", (user_id,))
                        target_user = cursor.fetchone()
                        if not target_user:
                            flash("User not found", "danger")
                            return redirect(url_for("admin_user"))

                        cursor.execute("SELECT DISTINCT order_id FROM transactions WHERE user_id=%s", (user_id,))
                        transaction_order_ids = [row["order_id"] for row in cursor.fetchall()]
                        cursor.execute("SELECT DISTINCT order_id FROM order_history WHERE user_id=%s", (user_id,))
                        history_order_ids = [row["order_id"] for row in cursor.fetchall()]
                        order_ids = list(set(transaction_order_ids + history_order_ids))

                        for order_id in order_ids:
                            cursor.execute("DELETE FROM crew WHERE order_id=%s", (order_id,))
                            cursor.execute("DELETE FROM order_items WHERE order_id=%s", (order_id,))
                        cursor.execute("DELETE FROM transactions WHERE user_id=%s", (user_id,))
                        cursor.execute("DELETE FROM order_history WHERE user_id=%s", (user_id,))
                        cursor.execute("DELETE FROM orders WHERE user_name=%s", (target_user["user_name"],))
                        cursor.execute("DELETE FROM user_addresses WHERE user_id=%s", (user_id,))
                        cursor.execute("DELETE FROM `user` WHERE user_id=%s", (user_id,))
                        connection.commit()
                        flash("User deleted", "success")
                elif action == "add":
                    username = request.form.get("username", "").strip()
                    contact = request.form.get("contact", "").strip()
                    email = request.form.get("email", "").strip()
                    password = request.form.get("password", "").strip()
                    address = request.form.get("address", "").strip()
                    role = request.form.get("role", "").strip()

                    if not username or not contact or not email or not password or not address or not role:
                        flash("All fields are required", "danger")
                        return redirect(url_for("admin_user"))

                    if not contact.isdigit() or len(contact) > 11:
                        flash("Contact must be a valid number with up to 11 digits", "danger")
                        return redirect(url_for("admin_user"))

                    cursor.execute("SELECT user_id FROM `user` WHERE user_email=%s", (email,))
                    if cursor.fetchone():
                        flash("Email already registered", "danger")
                        return redirect(url_for("admin_user"))

                    cursor.execute(
                        "INSERT INTO `user` (user_name, user_contact, user_email, user_password, role) VALUES (%s, %s, %s, %s, %s)",
                        (username, contact, email, password, role),
                    )
                    user_id = cursor.lastrowid
                    cursor.execute("INSERT INTO user_addresses (user_id, address) VALUES (%s, %s)", (user_id, address))
                    connection.commit()
                    flash("User added", "success")
                else:
                    flash("Invalid action", "danger")
        except Exception as e:
            connection.rollback()
            logger.error(f"Database error in admin_user ({action}): {str(e)}")
            flash("Database error", "danger")
            return redirect(url_for("admin_user"))
        return redirect(url_for("admin_user"))
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT * FROM `user`")
            users = cursor.fetchall()
    except Exception as e:
        flash("Database error")
        users = []
    return render_template("admin_manage_user.html", users=users)

@app.route("/admin/reports")
def admin_reports():
    if session.get("role") != "admin":
        flash("Access denied", "danger")
        return redirect(url_for("signin"))
    try:
        ensure_delivery_confirmations_table()
        ensure_order_status_updates_table()
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT "
                "t.order_id, t.user_id, t.user_name, t.user_contact, t.payment_method, "
                "t.sub_total, t.delivery_fee, t.total_price, t.user_address, t.status, t.driver_id, "
                "d.user_name AS driver_name, dc.confirmed_at AS delivery_confirmed_at, osu.updated_at AS status_updated_at, "
                "oi.gadget_name AS item_gadget_name, oi.quantity AS item_quantity, oi.price AS item_price, oi.total AS item_total, "
                "g.image_url AS item_image_url "
                "FROM transactions t "
                "LEFT JOIN order_items oi ON t.order_id = oi.order_id "
                "LEFT JOIN `user` d ON t.driver_id = d.user_id "
                "LEFT JOIN gadgets g ON oi.gadget_name = g.gadget_name "
                "INNER JOIN delivery_confirmations dc ON t.order_id = dc.order_id "
                "LEFT JOIN order_status_updates osu ON t.order_id = osu.order_id "
                "WHERE t.status='delivered' "
                "ORDER BY t.order_id DESC"
            )
            rows = cursor.fetchall()
    except Exception as e:
        logger.error(f"Database error loading admin_reports: {str(e)}")
        flash("Database error")
        rows = []
    grouped_orders = {}
    for row in rows:
        oid = row["order_id"]
        if oid not in grouped_orders:
            grouped_orders[oid] = {
                'summary': {
                    'order_id': row['order_id'],
                    'user_id': row['user_id'],
                    'user_name': row['user_name'],
                    'user_contact': row['user_contact'],
                    'payment_method': row['payment_method'],
                    'sub_total': row['sub_total'],
                    'delivery_fee': row['delivery_fee'],
                    'total_price': row['total_price'],
                    'user_address': row['user_address'],
                    'status': row['status'],
                    'driver_id': row.get('driver_id'),
                    'driver_name': row.get('driver_name'),
                    'delivery_confirmed_at': row.get('delivery_confirmed_at'),
                    'status_updated_at': row.get('status_updated_at')
                },
                'items': []
            }
        if row.get('item_gadget_name'):
            grouped_orders[oid]['items'].append({
                'gadget_name': row['item_gadget_name'],
                'quantity': row['item_quantity'],
                'price': row['item_price'],
                'total': row['item_total'],
                'image_url': row.get('item_image_url')
            })
    return render_template("admin_sales_report.html", grouped_orders=grouped_orders)

@app.route("/admin/settings")
def admin_settings():
    if session.get("role") != "admin":
        flash("Access denied", "danger")
        return redirect(url_for("signin"))
    weekly_sales = 0.0
    monthly_sales = 0.0
    top_item = None
    unavailable_items = []
    low_stock_items = []

    today = datetime.now()
    week_start = (today - timedelta(days=today.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    month_start = today.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    try:
        ensure_delivery_confirmations_table()
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT COALESCE(SUM(t.total_price), 0) AS total "
                "FROM transactions t "
                "INNER JOIN delivery_confirmations dc ON t.order_id = dc.order_id "
                "WHERE t.status='delivered' AND dc.confirmed_at >= %s",
                (week_start,),
            )
            weekly_result = cursor.fetchone()
            weekly_sales = float(weekly_result["total"] or 0)

            cursor.execute(
                "SELECT COALESCE(SUM(t.total_price), 0) AS total "
                "FROM transactions t "
                "INNER JOIN delivery_confirmations dc ON t.order_id = dc.order_id "
                "WHERE t.status='delivered' AND dc.confirmed_at >= %s",
                (month_start,),
            )
            monthly_result = cursor.fetchone()
            monthly_sales = float(monthly_result["total"] or 0)

            cursor.execute(
                "SELECT oi.gadget_name, COALESCE(SUM(oi.quantity), 0) AS total_quantity, g.image_url "
                "FROM order_items oi "
                "INNER JOIN delivery_confirmations dc ON oi.order_id = dc.order_id "
                "LEFT JOIN gadgets g ON oi.gadget_name = g.gadget_name "
                "GROUP BY oi.gadget_name, g.image_url "
                "ORDER BY total_quantity DESC, oi.gadget_name ASC "
                "LIMIT 1"
            )
            top_item = cursor.fetchone()

            cursor.execute(
                "SELECT gadget_name, gadget_stocks, image_url, category "
                "FROM gadgets WHERE gadget_stocks <= 0 "
                "ORDER BY gadget_name ASC"
            )
            unavailable_items = cursor.fetchall()

            cursor.execute(
                "SELECT gadget_name, gadget_stocks, image_url, category "
                "FROM gadgets WHERE gadget_stocks BETWEEN 1 AND 3 "
                "ORDER BY gadget_stocks ASC, gadget_name ASC"
            )
            low_stock_items = cursor.fetchall()
    except Exception as e:
        logger.error(f"Database error loading admin_settings: {str(e)}")
        flash("Database error", "danger")

    return render_template(
        "admin_sale_track.html",
        weekly_sales=weekly_sales,
        monthly_sales=monthly_sales,
        top_item=top_item,
        unavailable_items=unavailable_items,
        low_stock_items=low_stock_items,
        week_start=week_start,
        month_start=month_start,
    )

@app.route("/driver/orders")
def driver_orders():
    if session.get("role") != "driver":
        flash("Access denied")
        return redirect(url_for("signin"))
    driver_id = session.get("user_id")
    try:
        ensure_order_status_updates_table()
        with connection.cursor() as cursor:
            cursor.execute("SELECT t.*, oi.gadget_name, oi.quantity, oi.price, oi.total, g.image_url, osu.updated_at AS status_updated_at FROM transactions t LEFT JOIN order_items oi ON t.order_id = oi.order_id LEFT JOIN gadgets g ON oi.gadget_name = g.gadget_name LEFT JOIN order_status_updates osu ON t.order_id = osu.order_id WHERE t.driver_id=%s AND t.status != 'delivered' ORDER BY t.order_id DESC", (driver_id,))
            rows = cursor.fetchall()
    except Exception as e:
        flash("Database error")
        rows = []
    grouped_orders = {}
    for row in rows:
        oid = row["order_id"]
        if oid not in grouped_orders:
            grouped_orders[oid] = {
                'summary': {
                    'order_id': row['order_id'],
                    'user_id': row['user_id'],
                    'user_name': row['user_name'],
                    'user_contact': row['user_contact'],
                    'payment_method': row['payment_method'],
                    'sub_total': row['sub_total'],
                    'delivery_fee': row['delivery_fee'],
                    'total_price': row['total_price'],
                    'user_address': row['user_address'],
                    'status': row['status'],
                    'driver_id': row.get('driver_id'),
                    'status_updated_at': row.get('status_updated_at')
                },
                'items': []
            }
        if row['gadget_name']:
            grouped_orders[oid]['items'].append({
                'gadget_name': row['gadget_name'],
                'quantity': row['quantity'],
                'price': row['price'],
                'total': row['total'],
                'image_url': row.get('image_url')
            })
    return render_template("driver_orders.html", grouped_orders=grouped_orders)

@app.route("/driver/order_detail/<int:order_id>")
def driver_order_detail(order_id):
    if session.get("role") != "driver":
        flash("Access denied")
        return redirect(url_for("signin"))
    driver_id = session.get("user_id")
    try:
        ensure_order_status_updates_table()
        with connection.cursor() as cursor:
            cursor.execute("SELECT t.*, oi.gadget_name, oi.quantity, oi.price, oi.total, g.image_url, osu.updated_at AS status_updated_at FROM transactions t LEFT JOIN order_items oi ON t.order_id = oi.order_id LEFT JOIN gadgets g ON oi.gadget_name = g.gadget_name LEFT JOIN order_status_updates osu ON t.order_id = osu.order_id WHERE t.order_id=%s AND t.driver_id=%s", (order_id, driver_id))
            rows = cursor.fetchall()
    except Exception as e:
        flash("Database error")
        return redirect(url_for("driver_orders"))
    if not rows:
        flash("Order not found")
        return redirect(url_for("driver_orders"))
    grouped_order = {
        'summary': {
            'order_id': rows[0]['order_id'],
            'user_id': rows[0]['user_id'],
            'user_name': rows[0]['user_name'],
            'user_contact': rows[0]['user_contact'],
            'payment_method': rows[0]['payment_method'],
            'sub_total': rows[0]['sub_total'],
            'delivery_fee': rows[0]['delivery_fee'],
            'total_price': rows[0]['total_price'],
            'user_address': rows[0]['user_address'],
            'status': rows[0]['status'],
            'driver_id': rows[0].get('driver_id'),
            'status_updated_at': rows[0].get('status_updated_at')
        },
        'items': []
    }
    for row in rows:
        if row['gadget_name']:
            grouped_order['items'].append({
                'gadget_name': row['gadget_name'],
                'quantity': row['quantity'],
                'price': row['price'],
                'total': row['total'],
                'image_url': row.get('image_url')
            })
    return render_template("driver_order_detail.html", order_id=order_id, grouped_order=grouped_order)

@app.route("/update_status/<int:order_id>", methods=["POST"])
def update_status(order_id):
    if session.get("role") != "driver":
        flash("Access denied")
        return redirect(url_for("signin"))
    driver_id = session.get("user_id")
    new_status = request.form.get("status")
    try:
        ensure_order_status_updates_table()
        with connection.cursor() as cursor:
            cursor.execute("UPDATE transactions SET status=%s WHERE order_id=%s AND driver_id=%s", (new_status, order_id, driver_id))
            cursor.execute(
                "INSERT INTO order_status_updates (order_id, status, updated_at) VALUES (%s, %s, NOW()) "
                "ON DUPLICATE KEY UPDATE status=VALUES(status), updated_at=VALUES(updated_at)",
                (order_id, new_status),
            )
            connection.commit()
        flash("Status updated", "success")
    except Exception as e:
        flash("Database error")
        return redirect(url_for("driver_order_detail", order_id=order_id))
    return redirect(url_for("driver_order_detail", order_id=order_id))

@app.route("/driver/history")
def driver_history():
    if session.get("role") != "driver":
        flash("Access denied")
        return redirect(url_for("signin"))
    driver_id = session.get("user_id")
    try:
        ensure_order_status_updates_table()
        with connection.cursor() as cursor:
            cursor.execute("SELECT t.*, oi.gadget_name, oi.quantity, oi.price, oi.total, g.image_url, osu.updated_at AS status_updated_at FROM transactions t LEFT JOIN order_items oi ON t.order_id = oi.order_id LEFT JOIN gadgets g ON oi.gadget_name = g.gadget_name LEFT JOIN order_status_updates osu ON t.order_id = osu.order_id WHERE t.driver_id=%s AND t.status='delivered' ORDER BY t.order_id DESC", (driver_id,))
            rows = cursor.fetchall()
    except Exception as e:
        flash("Database error")
        rows = []
    grouped_orders = {}
    for row in rows:
        oid = row["order_id"]
        if oid not in grouped_orders:
            grouped_orders[oid] = {
                'summary': {
                    'order_id': row['order_id'],
                    'user_id': row['user_id'],
                    'user_name': row['user_name'],
                    'user_contact': row['user_contact'],
                    'payment_method': row['payment_method'],
                    'sub_total': row['sub_total'],
                    'delivery_fee': row['delivery_fee'],
                    'total_price': row['total_price'],
                    'user_address': row['user_address'],
                    'status': row['status'],
                    'driver_id': row.get('driver_id'),
                    'status_updated_at': row.get('status_updated_at')
                },
                'items': []
            }
        if row['gadget_name']:
            grouped_orders[oid]['items'].append({
                'gadget_name': row['gadget_name'],
                'quantity': row['quantity'],
                'price': row['price'],
                'total': row['total'],
                'image_url': row.get('image_url')
            })
    return render_template("driver_history.html", grouped_orders=grouped_orders)

@app.route("/remove_order/<int:order_id>", methods=["POST"])
def remove_order(order_id):
    user_id = session.get("user_id")
    if not user_id:
        flash("Please sign in first")
        return redirect(url_for("signin"))
    if session.get("role") == "admin":
        flash("Access denied")
        return redirect(url_for("orderhistory"))
    try:
        with connection.cursor() as cursor:
            cursor.execute("DELETE FROM transactions WHERE order_id=%s AND user_id=%s", (order_id, user_id))
            cursor.execute("DELETE FROM order_history WHERE order_id=%s AND user_id=%s", (order_id, user_id))
            connection.commit()
        flash("order removed", "success")
    except Exception as e:
        flash("Database error")
        return redirect(url_for("orderhistory"))
    return redirect(url_for("orderhistory"))

@app.route("/remove_all_orders", methods=["POST"])
def remove_all_orders():
    user_id = session.get("user_id")
    if not user_id:
        flash("Please sign in first")
        return redirect(url_for("signin"))
    if session.get("role") == "admin":
        flash("Access denied")
        return redirect(url_for("orderhistory"))
    try:
        with connection.cursor() as cursor:
            cursor.execute("DELETE FROM transactions WHERE user_id=%s", (user_id,))
            cursor.execute("DELETE FROM order_history WHERE user_id=%s", (user_id,))
            connection.commit()
        flash("orders removed", "success")
    except Exception as e:
        flash("Database error")
        return redirect(url_for("orderhistory"))
    return redirect(url_for("orderhistory"))

@app.route("/confirm_delivery/<int:order_id>", methods=["POST"])
def confirm_delivery(order_id):
    user_id = session.get("user_id")
    if not user_id:
        flash("Please sign in first")
        return redirect(url_for("signin"))
    try:
        ensure_delivery_confirmations_table()
        with connection.cursor() as cursor:
            cursor.execute("SELECT status FROM transactions WHERE order_id=%s AND user_id=%s", (order_id, user_id))
            statuses = [row['status'] for row in cursor.fetchall()]
            if not statuses:
                flash("Order not found")
                return redirect(url_for("orderhistory"))
            if any(s != 'delivered' for s in statuses):
                flash("Order is not fully delivered yet")
                return redirect(url_for("orderhistory"))
            cursor.execute("SELECT order_id FROM delivery_confirmations WHERE order_id=%s AND user_id=%s", (order_id, user_id))
            existing_confirmation = cursor.fetchone()
            if existing_confirmation:
                flash("Delivery already confirmed", "info")
                return redirect(url_for("orderhistory"))
            cursor.execute(
                "INSERT INTO delivery_confirmations (order_id, user_id) VALUES (%s, %s)",
                (order_id, user_id),
            )
            connection.commit()
        flash("Delivery confirmed successfully", "success")
    except Exception as e:
        logger.error(f"Database error in confirm_delivery: {str(e)}")
        flash("Database error")
        return redirect(url_for("orderhistory"))
    return redirect(url_for("orderhistory"))

@app.route("/get_gadget/<int:gadget_id>")
def get_gadget(gadget_id):
    if "user_id" not in session:
        return {"error": "Please sign in first"}, 401
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT gadget_id, gadget_name, gadget_price FROM gadgets WHERE gadget_id=%s", (gadget_id,))
            gadget = cursor.fetchone()
        if not gadget:
            return {"error": "Gadget not found"}, 404
        return {"gadget_id": gadget["gadget_id"], "gadget_name": gadget["gadget_name"], "gadget_price": float(gadget["gadget_price"])}
    except Exception as e:
        return {"error": "Database error"}, 500




if __name__ == "__main__":
    port = int(os.environ.get("FLASK_RUN_PORT", "5001"))
    logger.info("Starting SmartPOS on http://127.0.0.1:%s", port)
    app.run(debug=True, port=port)


