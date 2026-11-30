import os
import sqlite3
import datetime
from werkzeug.security import generate_password_hash

DB_PATH = os.environ.get("DEME_DB_PATH", os.path.join(os.path.dirname(__file__), "deme.db"))


def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=30.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


def init_db():
    conn = get_db()
    cur = conn.cursor()

    cur.executescript("""
    PRAGMA user_version = 4;

    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        full_name TEXT NOT NULL,
        shop_name TEXT NOT NULL,
        email TEXT UNIQUE NOT NULL,
        mobile_number TEXT NOT NULL,
        password_hash TEXT NOT NULL,
        preferred_language TEXT NOT NULL DEFAULT 'mr',
        whatsapp_opt_in INTEGER NOT NULL DEFAULT 1,
        daily_report_time TEXT NOT NULL DEFAULT '08:00',
        created_at TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS products (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        name TEXT NOT NULL,
        brand TEXT DEFAULT '',
        category TEXT NOT NULL,
        supplier TEXT DEFAULT '',
        aliases TEXT DEFAULT '',
        created_at TEXT NOT NULL,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS batches (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        batch_code TEXT NOT NULL,
        product_id INTEGER NOT NULL,
        quantity INTEGER NOT NULL CHECK(quantity >= 0),
        cost_price REAL NOT NULL CHECK(cost_price >= 0),
        selling_price REAL NOT NULL CHECK(selling_price >= 0),
        mfg_date TEXT NOT NULL,
        received_date TEXT NOT NULL,
        expiry_date TEXT NOT NULL,
        created_at TEXT NOT NULL,
        UNIQUE(user_id, batch_code),
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
        FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS sales (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        batch_id INTEGER NOT NULL,
        product_id INTEGER NOT NULL,
        qty_sold INTEGER NOT NULL CHECK(qty_sold > 0),
        unit_price REAL NOT NULL,
        unit_cost REAL NOT NULL,
        total_amount REAL NOT NULL,
        gross_profit REAL NOT NULL,
        request_token TEXT UNIQUE NOT NULL,
        sold_at TEXT NOT NULL,
        source TEXT DEFAULT 'POS',
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
        FOREIGN KEY (batch_id) REFERENCES batches(id) ON DELETE CASCADE,
        FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS recommendations (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        batch_id INTEGER NOT NULL,
        suggested_discount_pct REAL NOT NULL,
        suggested_price REAL NOT NULL,
        estimated_revenue REAL NOT NULL,
        margin_preserved REAL NOT NULL,
        status TEXT NOT NULL DEFAULT 'PENDING',
        updated_at TEXT NOT NULL,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
        FOREIGN KEY (batch_id) REFERENCES batches(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS recommendation_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        recommendation_id INTEGER,
        batch_id INTEGER NOT NULL,
        action TEXT NOT NULL,
        old_price REAL NOT NULL,
        new_price REAL NOT NULL,
        discount_pct REAL NOT NULL,
        acted_by TEXT NOT NULL,
        acted_at TEXT NOT NULL,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS settings (
        user_id INTEGER PRIMARY KEY,
        critical_days INTEGER NOT NULL DEFAULT 2,
        warning_days INTEGER NOT NULL DEFAULT 15,
        velocity_window_days INTEGER NOT NULL DEFAULT 30,
        min_sales_for_confidence INTEGER NOT NULL DEFAULT 2,
        cost_floor_enabled INTEGER NOT NULL DEFAULT 1,
        currency_symbol TEXT NOT NULL DEFAULT '₹',
        daily_whatsapp_time TEXT NOT NULL DEFAULT '08:00',
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS whatsapp_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        recipient_phone TEXT NOT NULL,
        message_type TEXT NOT NULL,
        language TEXT NOT NULL,
        message_body TEXT NOT NULL,
        delivery_status TEXT NOT NULL,
        sent_at TEXT NOT NULL,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS voice_audit_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        user_name TEXT NOT NULL,
        language TEXT NOT NULL,
        transcript TEXT NOT NULL,
        intent TEXT NOT NULL,
        extracted_json TEXT NOT NULL,
        execution_status TEXT NOT NULL,
        undo_payload TEXT DEFAULT '',
        created_at TEXT NOT NULL,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    );
    """)

    # Seed Demo Account (ID 1) if empty
    cur.execute("SELECT COUNT(*) FROM users")
    if cur.fetchone()[0] == 0:
        now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cur.execute("""
            INSERT INTO users (full_name, shop_name, email, mobile_number, password_hash, preferred_language, whatsapp_opt_in, daily_report_time, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            "Swayam Patil",
            "Smart Bazar Kirana & Supermarket",
            "swayampatil9911@gmail.com",
            "+91 9876543210",
            generate_password_hash("deme1234"),
            "mr",
            1,
            "08:00",
            now
        ))
        demo_uid = cur.lastrowid
        ensure_user_settings(conn, demo_uid)
        seed_sample_bazar_for_user(conn, demo_uid)

    conn.commit()
    conn.close()


def ensure_user_settings(conn, user_id):
    row = conn.execute("SELECT user_id FROM settings WHERE user_id = ?", (user_id,)).fetchone()
    if not row:
        conn.execute("""
            INSERT INTO settings (user_id, critical_days, warning_days, velocity_window_days, min_sales_for_confidence, cost_floor_enabled, currency_symbol, daily_whatsapp_time)
            VALUES (?, 2, 15, 30, 2, 1, '₹', '08:00')
        """, (user_id,))
        conn.commit()


def seed_sample_bazar_for_user(conn, user_id):
    cur = conn.cursor()
    today = datetime.date.today()
    now_ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    seed_products = [
        ("Bread", "Sunrise Bakery", "Bakery", "Sunrise Distributors", "bread,pav,slice bread,ब्रेड,पाव"),
        ("Yogurt", "Amul Dairy", "Dairy & Eggs", "Amul Kolhapur Depot", "yogurt,dahi,curd,dahi cup,दही"),
        ("Milk Packet", "Gokul Dairy", "Dairy & Eggs", "Gokul Milk Union", "milk,milk packet,dudh,dudha che packet,doodh,दूध"),
        ("Fresh Juice", "Tropicana", "Beverages", "Varun Beverages", "juice,fresh juice,orange juice,ras,ज्यूस"),
        ("Power Supplements", "Optimum Nutrition", "Health & Supplements", "NutraCare India", "supplement,protein,power supplements"),
        ("Fresh Apple", "Himachal Orchard", "Produce", "Kisan Mandi Direct", "apple,apples,safarchand,seb,सफरचंद,सेब"),
        ("Potato Chips", "Lays FMCG", "Snacks", "PepsiCo Agency", "chips,potato chips,lays,wafer,चिप्स"),
        ("Parle-G Biscuits", "Parle", "Biscuits & Bakery", "Parle Wholesale", "parle,parle-g,parle g,biscuit,biskut,पार्ले जी,बिस्किट"),
        ("Paneer Block", "Govind Dairy", "Dairy & Eggs", "Govind Milk Agency", "paneer,cottage cheese,पनीर"),
    ]
    prod_ids = {}
    for name, brand, cat, sup, aliases in seed_products:
        cur.execute(
            "INSERT INTO products (user_id, name, brand, category, supplier, aliases, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (user_id, name, brand, cat, sup, aliases, now_ts)
        )
        prod_ids[name] = cur.lastrowid

    seed_batches = [
        ("BCH010", "Bread", 10, 28.0, 40.0, -11, -10, -2),
        ("BCH004", "Yogurt", 25, 18.0, 25.0, -5, -4, 0),
        ("BCH001", "Milk Packet", 30, 24.0, 32.0, -3, -2, 1),
        ("BCH005", "Fresh Juice", 15, 80.0, 110.0, -10, -8, 2),
        ("BCH002", "Bread", 20, 28.0, 40.0, -4, -3, 3),
        ("BCH009", "Power Supplements", 8, 450.0, 650.0, -75, -60, 5),
        ("BCH007", "Fresh Apple", 40, 60.0, 90.0, -6, -5, 10),
        ("BCH006", "Paneer Block", 18, 70.0, 95.0, -3, -2, 22),
        ("BCH003", "Potato Chips", 50, 20.0, 30.0, -30, -15, 45),
        ("BCH008", "Parle-G Biscuits", 120, 8.0, 10.0, -15, -5, 60),
    ]

    batch_ids = {}
    for bcode, pname, qty, cp, sp, mfg_off, rec_off, exp_off in seed_batches:
        mfg_d = (today + datetime.timedelta(days=mfg_off)).isoformat()
        rec_d = (today + datetime.timedelta(days=rec_off)).isoformat()
        exp_d = (today + datetime.timedelta(days=exp_off)).isoformat()
        cur.execute("""
            INSERT INTO batches (user_id, batch_code, product_id, quantity, cost_price, selling_price, mfg_date, received_date, expiry_date, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (user_id, bcode, prod_ids[pname], qty, cp, sp, mfg_d, rec_d, exp_d, now_ts))
        batch_ids[bcode] = cur.lastrowid

    seed_sales = [
        ("BCH002", "Bread", 8, 40.0, 28.0, 0, "09:45:00"),
        ("BCH001", "Milk Packet", 15, 32.0, 24.0, 0, "10:30:00"),
        ("BCH008", "Parle-G Biscuits", 35, 10.0, 8.0, 0, "11:15:00"),
        ("BCH007", "Fresh Apple", 10, 90.0, 60.0, -1, "13:10:00"),
        ("BCH005", "Fresh Juice", 5, 110.0, 80.0, -2, "16:30:00"),
        ("BCH004", "Yogurt", 12, 25.0, 18.0, -3, "11:30:00"),
        ("BCH010", "Bread", 10, 40.0, 28.0, -4, "10:15:00"),
        ("BCH009", "Power Supplements", 2, 650.0, 450.0, -5, "18:20:00"),
        ("BCH003", "Potato Chips", 24, 30.0, 20.0, -6, "15:00:00"),
    ]
    for idx, (bcode, pname, qty, up, uc, day_off, t_str) in enumerate(seed_sales, start=1):
        s_date = (today + datetime.timedelta(days=day_off)).isoformat() + " " + t_str
        rev = round(qty * up, 2)
        gp = round(qty * (up - uc), 2)
        cur.execute("""
            INSERT INTO sales (user_id, batch_id, product_id, qty_sold, unit_price, unit_cost, total_amount, gross_profit, request_token, sold_at, source)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (user_id, batch_ids[bcode], prod_ids[pname], qty, up, uc, rev, gp, f"SEED-U{user_id}-{idx:04d}", s_date, "POS"))

    cur.execute("""
        INSERT INTO whatsapp_logs (user_id, recipient_phone, message_type, language, message_body, delivery_status, sent_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (
        user_id,
        "+91 9876543210",
        "DAILY_8AM_SUMMARY",
        "mr",
        "📊 DEME - Daily Business Report\nनमस्कार! तुमच्या दुकानाचा आजचा रिपोर्ट:\n• एकूण उपलब्ध स्टॉक: 338 Units\n• Critical Batches: 3 (Yogurt, Milk Packet, Fresh Juice)\n• आजची विक्री: ₹1,150 | Gross Profit: ₹286",
        "DELIVERED (Cloud API)",
        today.isoformat() + " 08:00:00"
    ))
    conn.commit()
