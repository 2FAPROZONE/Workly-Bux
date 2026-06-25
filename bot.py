# ============================================================
#  🤖  TASKLY BOT - v3 Final
#  Author: Built for Shuvo
# ============================================================

import telebot
from telebot.types import (
    ReplyKeyboardMarkup, KeyboardButton,
    InlineKeyboardMarkup, InlineKeyboardButton,
    ReplyKeyboardRemove
)
import sqlite3
import time
import pyotp
import re

# ============================================================
#  ⚙️  CONFIG
# ============================================================
BOT_TOKEN = "8899169658:AAGpaSA6o6d18PDFPv-9oSEWnk26EYUJSqk"
ADMIN_IDS = [7258097604]
DB_FILE   = "taskly.db"

bot = telebot.TeleBot(BOT_TOKEN, threaded=True)

# ============================================================
#  📄  TASK DISPLAY — শুধু এই ৩টা field admin বদলাতে পারবে
#  বাকি সব (REQUIRED, After registration ইত্যাদি) সবসময় fixed
# ============================================================
DEFAULT_REVIEW_TIME   = 24
DEFAULT_TASK_TITLE    = "📱 Create Fb cookies 🍪"
DEFAULT_DESC_HEADLINE = "In this task, you must create a new Inst acc using only a real mobile device."

FIXED_DESC_BODY = (
    "🔐 REQUIRED!\n"
    "You must use the information provided by the Telegram bot to register.\n\n"
    "❗If you use your own information, your application will be REJECTED without verification.\n\n"
    "After registration:\n"
    "👉 No need to send any info\n"
    "✅ Just click the \"Account Registered\" button\n\n"
    "✍️ Report instruction:\n."
)

def build_task_display(review_hours, task_title, desc_headline):
    """
    Admin শুধু review_hours, task_title, desc_headline দেয়।
    বাকি FIXED_DESC_BODY সবসময় নিচে auto যোগ হয়।
    """
    full_desc = f"{desc_headline}\n{FIXED_DESC_BODY}"
    return (
        f"⏳ Review time: {review_hours} hours ⏳\n\n"
        f"📋 Task: {task_title}\n\n"
        f"📄 Description: {full_desc}\n\n"
        f"⏳ Review time: {review_hours} hours ⏳"
    )

# ============================================================
#  🗄️  DATABASE
# ============================================================
def get_db():
    conn = sqlite3.connect(DB_FILE, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn

def init_db():
    with get_db() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            user_id      INTEGER PRIMARY KEY,
            username     TEXT,
            full_name    TEXT,
            balance      REAL DEFAULT 0.0,
            total_earned REAL DEFAULT 0.0,
            is_banned    INTEGER DEFAULT 0,
            joined_at    TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS tasks (
            task_id         INTEGER PRIMARY KEY AUTOINCREMENT,
            category        TEXT NOT NULL,
            title           TEXT NOT NULL,
            display_title   TEXT,
            desc_headline   TEXT,
            review_hours    INTEGER DEFAULT 24,
            reward          REAL DEFAULT 0.0,
            first_name      TEXT DEFAULT '',
            last_name       TEXT DEFAULT '',
            username_cred   TEXT DEFAULT '',
            password_cred   TEXT DEFAULT '',
            has_2fa         INTEGER DEFAULT 0,
            totp_key        TEXT DEFAULT '',
            is_active       INTEGER DEFAULT 1,
            created_at      TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS submissions (
            sub_id       INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id      INTEGER NOT NULL,
            task_id      INTEGER NOT NULL,
            sub_date     TEXT DEFAULT (date('now')),
            status       TEXT DEFAULT 'pending',
            submitted_at TEXT DEFAULT (datetime('now')),
            reviewed_at  TEXT,
            FOREIGN KEY(user_id) REFERENCES users(user_id),
            FOREIGN KEY(task_id) REFERENCES tasks(task_id)
        );

        CREATE TABLE IF NOT EXISTS withdrawals (
            wd_id        INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id      INTEGER NOT NULL,
            method       TEXT NOT NULL,
            wallet       TEXT NOT NULL,
            amount       REAL NOT NULL,
            fee          REAL NOT NULL,
            receive      REAL NOT NULL,
            status       TEXT DEFAULT 'pending',
            requested_at TEXT DEFAULT (datetime('now')),
            processed_at TEXT,
            FOREIGN KEY(user_id) REFERENCES users(user_id)
        );

        CREATE TABLE IF NOT EXISTS referrals (
            ref_id      INTEGER PRIMARY KEY AUTOINCREMENT,
            referrer_id INTEGER NOT NULL,
            referred_id INTEGER NOT NULL,
            earned      REAL DEFAULT 0.0,
            joined_at   TEXT DEFAULT (datetime('now')),
            UNIQUE(referred_id)
        );

        CREATE TABLE IF NOT EXISTS settings (
            key   TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );

        INSERT OR IGNORE INTO settings VALUES ('referral_pct',    '20');
        INSERT OR IGNORE INTO settings VALUES ('bkash_min',       '0.50');
        INSERT OR IGNORE INTO settings VALUES ('bkash_fee_pct',   '10');
        INSERT OR IGNORE INTO settings VALUES ('nagad_min',       '0.50');
        INSERT OR IGNORE INTO settings VALUES ('nagad_fee_pct',   '10');
        INSERT OR IGNORE INTO settings VALUES ('binance_min',     '0.20');
        INSERT OR IGNORE INTO settings VALUES ('binance_fee_flat','0.025');
        INSERT OR IGNORE INTO settings VALUES ('forward_channel', '0');
        INSERT OR IGNORE INTO settings VALUES ('terms_url', 'https://telegra.ph/Terms-of-Use-06-07-2');
        """)
    print("✅ Database initialized.")

def get_setting(key, default="0"):
    with get_db() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

def set_setting(key, value):
    with get_db() as conn:
        conn.execute("INSERT OR REPLACE INTO settings VALUES (?,?)", (key, str(value)))

# ============================================================
#  👤  USER HELPERS
# ============================================================
def ensure_user(msg):
    uid   = msg.from_user.id
    name  = ((msg.from_user.first_name or "") + " " + (msg.from_user.last_name or "")).strip()
    uname = msg.from_user.username or ""
    with get_db() as conn:
        conn.execute("INSERT OR IGNORE INTO users (user_id, username, full_name) VALUES (?,?,?)",
                     (uid, uname, name))
        conn.execute("UPDATE users SET username=?, full_name=? WHERE user_id=?", (uname, name, uid))

def get_user(uid):
    with get_db() as conn:
        return conn.execute("SELECT * FROM users WHERE user_id=?", (uid,)).fetchone()

def get_balance(uid):
    user = get_user(uid)
    return float(user["balance"]) if user else 0.0

def add_balance(uid, amount):
    with get_db() as conn:
        conn.execute(
            "UPDATE users SET balance=balance+?, total_earned=total_earned+? WHERE user_id=?",
            (amount, amount if amount > 0 else 0, uid)
        )

def deduct_balance(uid, amount):
    with get_db() as conn:
        conn.execute("UPDATE users SET balance=balance-? WHERE user_id=?", (amount, uid))

def is_banned(uid):
    user = get_user(uid)
    return bool(user["is_banned"]) if user else False

# ============================================================
#  📋  TASK HELPERS
# ============================================================
def get_categories():
    with get_db() as conn:
        rows = conn.execute(
            "SELECT DISTINCT category FROM tasks WHERE is_active=1 ORDER BY category"
        ).fetchall()
        return [r["category"] for r in rows]

def get_tasks_by_category(category):
    with get_db() as conn:
        return conn.execute(
            "SELECT * FROM tasks WHERE category=? AND is_active=1 ORDER BY task_id",
            (category,)
        ).fetchall()

def get_task(task_id):
    with get_db() as conn:
        return conn.execute("SELECT * FROM tasks WHERE task_id=?", (task_id,)).fetchone()

def already_submitted_today(uid, task_id):
    with get_db() as conn:
        row = conn.execute("""
            SELECT sub_id FROM submissions
            WHERE user_id=? AND task_id=? AND sub_date=date('now') AND status!='rejected'
        """, (uid, task_id)).fetchone()
        return row is not None

def create_submission(uid, task_id):
    with get_db() as conn:
        cur = conn.execute("INSERT INTO submissions (user_id, task_id) VALUES (?,?)", (uid, task_id))
        return cur.lastrowid

def approve_submission(sub_id):
    with get_db() as conn:
        row = conn.execute("""
            SELECT s.user_id, t.reward FROM submissions s
            JOIN tasks t ON s.task_id=t.task_id WHERE s.sub_id=?
        """, (sub_id,)).fetchone()
        if not row:
            return None
        uid    = row["user_id"]
        reward = float(row["reward"])
        conn.execute(
            "UPDATE users SET balance=balance+?, total_earned=total_earned+? WHERE user_id=?",
            (reward, reward, uid)
        )
        conn.execute(
            "UPDATE submissions SET status='approved', reviewed_at=datetime('now') WHERE sub_id=?",
            (sub_id,)
        )
        ref_pct = float(get_setting("referral_pct", "20")) / 100
        ref_row = conn.execute("SELECT referrer_id FROM referrals WHERE referred_id=?", (uid,)).fetchone()
        if ref_row:
            commission = round(reward * ref_pct, 6)
            conn.execute("UPDATE users SET balance=balance+? WHERE user_id=?",
                         (commission, ref_row["referrer_id"]))
            conn.execute("UPDATE referrals SET earned=earned+? WHERE referred_id=?", (commission, uid))
        return uid, reward

def reject_submission(sub_id):
    with get_db() as conn:
        row = conn.execute("""
            SELECT s.user_id, t.title FROM submissions s
            JOIN tasks t ON s.task_id=t.task_id WHERE s.sub_id=?
        """, (sub_id,)).fetchone()
        if not row:
            return None
        conn.execute(
            "UPDATE submissions SET status='rejected', reviewed_at=datetime('now') WHERE sub_id=?",
            (sub_id,)
        )
        return row["user_id"], row["title"]

# ============================================================
#  💸  WITHDRAW HELPERS
# ============================================================
def calc_withdraw(method, amount):
    if method == "Binance":
        fee = float(get_setting("binance_fee_flat", "0.025"))
    elif method == "bKash":
        fee = round(amount * float(get_setting("bkash_fee_pct", "10")) / 100, 4)
    else:
        fee = round(amount * float(get_setting("nagad_fee_pct", "10")) / 100, 4)
    return fee, round(amount - fee, 4)

def get_min_withdraw(method):
    key = {"Binance": "binance_min", "bKash": "bkash_min", "Nagad": "nagad_min"}.get(method, "bkash_min")
    return float(get_setting(key, "0.20"))

def create_withdrawal(uid, method, wallet, amount, fee, receive):
    with get_db() as conn:
        cur = conn.execute(
            "INSERT INTO withdrawals (user_id,method,wallet,amount,fee,receive) VALUES (?,?,?,?,?,?)",
            (uid, method, wallet, amount, fee, receive)
        )
        conn.execute("UPDATE users SET balance=balance-? WHERE user_id=?", (amount, uid))
        return cur.lastrowid

def get_pending_withdrawals():
    with get_db() as conn:
        return conn.execute("""
            SELECT w.*, u.full_name FROM withdrawals w
            JOIN users u ON w.user_id=u.user_id
            WHERE w.status='pending' ORDER BY w.requested_at
        """).fetchall()

def approve_withdrawal(wd_id):
    with get_db() as conn:
        conn.execute(
            "UPDATE withdrawals SET status='approved', processed_at=datetime('now') WHERE wd_id=?",
            (wd_id,)
        )
        return conn.execute("SELECT * FROM withdrawals WHERE wd_id=?", (wd_id,)).fetchone()

def reject_withdrawal(wd_id):
    with get_db() as conn:
        row = conn.execute("SELECT * FROM withdrawals WHERE wd_id=?", (wd_id,)).fetchone()
        if row:
            conn.execute("UPDATE users SET balance=balance+? WHERE user_id=?",
                         (row["amount"], row["user_id"]))
            conn.execute(
                "UPDATE withdrawals SET status='rejected', processed_at=datetime('now') WHERE wd_id=?",
                (wd_id,)
            )
        return row

# ============================================================
#  🏆  LEADERBOARD
# ============================================================
_lb_cache = []
_lb_time  = 0

def get_leaderboard():
    global _lb_cache, _lb_time
    if time.time() - _lb_time < 1800 and _lb_cache:
        return _lb_cache
    with get_db() as conn:
        rows = conn.execute("""
            SELECT s.user_id, u.full_name, COUNT(*) as completed
            FROM submissions s JOIN users u ON s.user_id=u.user_id
            WHERE s.status='approved' AND s.sub_date=date('now')
            GROUP BY s.user_id ORDER BY completed DESC LIMIT 5
        """).fetchall()
    _lb_cache = rows
    _lb_time  = time.time()
    return rows

# ============================================================
#  📢  BROADCAST
# ============================================================
def get_all_user_ids():
    with get_db() as conn:
        return [r["user_id"] for r in conn.execute(
            "SELECT user_id FROM users WHERE is_banned=0"
        ).fetchall()]

# ============================================================
#  🗺️  SESSION STATE
# ============================================================
_states = {}

def get_state(uid):
    return _states.get(uid, {}).get("state", "home")

def get_data(uid):
    return _states.get(uid, {}).get("data", {})

def set_state(uid, state, data=None):
    _states[uid] = {"state": state, "data": data or {}}

def update_data(uid, **kw):
    if uid not in _states:
        _states[uid] = {"state": "home", "data": {}}
    _states[uid]["data"].update(kw)

def clear_state(uid):
    _states[uid] = {"state": "home", "data": {}}

# ============================================================
#  ⌨️  KEYBOARDS
# ============================================================

# --- User keyboards ---
def main_kb(uid):
    kb = ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row(KeyboardButton("💰 Balance"),      KeyboardButton("📋 Tasks"))
    kb.row(KeyboardButton("📤 Withdraw"),     KeyboardButton("👤 Profile"))
    kb.row(KeyboardButton("👥 My Referrals"), KeyboardButton("🏆 Top"))
    if uid in ADMIN_IDS:
        kb.row(KeyboardButton("Admin Panel 👑"))
    return kb

def cancel_kb():
    kb = ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row(KeyboardButton("❌ Cancel"))
    return kb

def skip_cancel_kb():
    kb = ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row(KeyboardButton("⏭️ Skip"), KeyboardButton("❌ Cancel"))
    return kb

def yes_no_kb():
    kb = ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row(KeyboardButton("✅ Yes"), KeyboardButton("❌ No"))
    return kb

def task_action_kb():
    # Start উপরে, Cancel নিচে — আলাদা row
    kb = ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row(KeyboardButton("▶️ Start"))
    kb.row(KeyboardButton("❌ Cancel"))
    return kb

def registered_kb():
    # Account Registered উপরে, Cancel নিচে — আলাদা row
    kb = ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row(KeyboardButton("✅ Account Registered"))
    kb.row(KeyboardButton("❌ Cancel"))
    return kb

def registered_done_kb():
    kb = ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row(KeyboardButton("✅ Account Registered Done"))
    kb.row(KeyboardButton("❌ Cancel"))
    return kb

def withdraw_method_kb():
    kb = ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row(KeyboardButton("bKash"), KeyboardButton("Nagad"))
    kb.row(KeyboardButton("Binance (UID)"))
    kb.row(KeyboardButton("❌ Cancel"))
    return kb

# --- Admin keyboards ---
def admin_main_kb():
    kb = ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row(KeyboardButton("📋 Task Manager"),  KeyboardButton("💰 Withdraw Manager"))
    kb.row(KeyboardButton("👥 Users Manager"), KeyboardButton("📢 Broadcast"))
    kb.row(KeyboardButton("⚙️ Settings"),      KeyboardButton("📊 Statistics"))
    kb.row(KeyboardButton("🏠 Home"))
    return kb

def admin_task_kb():
    kb = ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row(KeyboardButton("➕ Create Task"), KeyboardButton("📂 Task List"))
    kb.row(KeyboardButton("✏️ Edit Task"),  KeyboardButton("🗑️ Delete Task"))
    kb.row(KeyboardButton("🔙 Admin Menu"))
    return kb

def admin_wd_kb():
    kb = ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row(KeyboardButton("📥 Pending Withdrawals"))
    kb.row(KeyboardButton("⚙️ Fees & Minimums"))
    kb.row(KeyboardButton("🔙 Admin Menu"))
    return kb

def admin_users_kb():
    kb = ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row(KeyboardButton("🔍 Search User"), KeyboardButton("📋 All Users"))
    kb.row(KeyboardButton("🔙 Admin Menu"))
    return kb

def admin_settings_kb():
    kb = ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row(KeyboardButton("💸 Referral %"),   KeyboardButton("📉 Binance Fee"))
    kb.row(KeyboardButton("📊 bKash Fee %"),  KeyboardButton("📊 Nagad Fee %"))
    kb.row(KeyboardButton("🔢 Min Withdraw"), KeyboardButton("📡 Forward Channel"))
    kb.row(KeyboardButton("🔙 Admin Menu"))
    return kb

def task_preview_kb():
    """
    Task create করার সময় preview দেখানোর keyboard।
    ৩টা আলাদা edit বাটন + Save বাটন।
    """
    kb = ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row(KeyboardButton("✏️ Review Time"),  KeyboardButton("📋 Task Title"))
    kb.row(KeyboardButton("📄 Description"),  KeyboardButton("💾 Save Task"))
    kb.row(KeyboardButton("❌ Cancel"))
    return kb

# ============================================================
#  🛠️  MISC HELPERS
# ============================================================
def mask_id(uid):
    s = str(uid)
    return s[:4] + "***" + s[-2:] if len(s) >= 8 else s[:2] + "***"

def is_admin(uid):
    return uid in ADMIN_IDS

def forward_to_channel(text, parse_mode="Markdown"):
    ch = get_setting("forward_channel", "0")
    if ch and ch != "0":
        try:
            bot.send_message(int(ch), text, parse_mode=parse_mode)
        except Exception as e:
            print(f"Forward error: {e}")

def generate_totp(key):
    try:
        return pyotp.TOTP(key).now()
    except:
        return None

def send_home(uid, text=None):
    clear_state(uid)
    bot.send_message(uid, text or "🏠 Main Menu", reply_markup=main_kb(uid))

# ============================================================
#  📬  ADMIN SUBMISSION NOTIFICATION
#  কেউ task submit করলে admin panel-এ পুরো details আসবে
# ============================================================
def notify_admin_submission(uid, task, sub_id):
    user  = get_user(uid)
    fname = user["full_name"] if user else "N/A"
    uname = f"@{user['username']}" if user and user["username"] else "N/A"
    title = task["title"] if isinstance(task, dict) else task["title"]

    # Task credentials যদি থাকে তাহলে দেখাবে
    cred_lines = []
    if task.get("first_name"):    cred_lines.append(f"👤 First name: `{task['first_name']}`")
    if task.get("last_name"):     cred_lines.append(f"👤 Last name: `{task['last_name']}`")
    if task.get("username_cred"): cred_lines.append(f"🔖 Username: `{task['username_cred']}`")
    if task.get("password_cred"): cred_lines.append(f"🔑 Password: `{task['password_cred']}`")

    cred_section = ""
    if cred_lines:
        cred_section = "\n\n📋 *Task Credentials:*\n" + "\n".join(cred_lines)

    msg_text = (
        f"📥 *New Task Submission*\n"
        f"━━━━━━━━━━━━━━━━━━━━━\n"
        f"🆔 Sub ID: `{sub_id}`\n"
        f"👤 Name: {fname}\n"
        f"🔖 Username: {uname}\n"
        f"🆔 User ID: `{uid}`\n"
        f"📋 Task: {title}\n"
        f"💰 Reward: ${task['reward']:.4f}"
        f"{cred_section}"
    )

    for adm in ADMIN_IDS:
        try:
            kb = InlineKeyboardMarkup()
            kb.row(
                InlineKeyboardButton("✅ Approve", callback_data=f"approve_{sub_id}"),
                InlineKeyboardButton("❌ Reject",  callback_data=f"reject_{sub_id}")
            )
            bot.send_message(adm, msg_text, reply_markup=kb, parse_mode="Markdown")
        except Exception as e:
            print(f"Admin notify error: {e}")
    forward_to_channel(msg_text)

# ============================================================
#  🚀  /start COMMAND
# ============================================================
@bot.message_handler(commands=["start"])
def cmd_start(msg):
    uid = msg.from_user.id
    ensure_user(msg)

    parts = msg.text.split()
    if len(parts) > 1 and parts[1].startswith("ref_"):
        try:
            ref_uid = int(parts[1].split("_")[1])
            if ref_uid != uid:
                with get_db() as conn:
                    conn.execute(
                        "INSERT OR IGNORE INTO referrals (referrer_id,referred_id) VALUES (?,?)",
                        (ref_uid, uid)
                    )
        except Exception:
            pass

    if is_banned(uid):
        bot.send_message(uid, "🚫 You are banned from this bot.")
        return

    terms = get_setting("terms_url", "https://telegra.ph/Terms-of-Use-06-07-2")
    bot.send_message(
        uid,
        "👋 *Welcome!*\n\n"
        "ℹ️ This bot helps you earn money by doing simple tasks.\n\n"
        "By using this bot, you automatically agree to the current "
        f"Terms of Use and Privacy Policy.\n👉 {terms}",
        reply_markup=main_kb(uid),
        parse_mode="Markdown"
    )
    clear_state(uid)

# ============================================================
#  ⚙️  /admin COMMAND
# ============================================================
@bot.message_handler(commands=["admin"])
def cmd_admin(msg):
    uid = msg.from_user.id
    if not is_admin(uid):
        bot.send_message(uid, "❌ Access denied.")
        return
    bot.send_message(uid, "⚙️ *Admin Panel*\n\nChoose an option:",
                     reply_markup=admin_main_kb(), parse_mode="Markdown")
    set_state(uid, "admin_main")

# ============================================================
#  📊  /approve  /reject  /addbalance  /deductbalance
# ============================================================
@bot.message_handler(commands=["approve"])
def cmd_approve(msg):
    if not is_admin(msg.from_user.id): return
    parts = msg.text.split()
    if len(parts) < 2:
        bot.send_message(msg.chat.id, "Usage: /approve <sub_id>"); return
    result = approve_submission(int(parts[1]))
    if result:
        uid, reward = result
        try: bot.send_message(uid, f"✅ *Submission approved!* ${reward:.4f} credited.", parse_mode="Markdown")
        except: pass
        bot.send_message(msg.chat.id, f"✅ Sub #{parts[1]} approved.")
    else:
        bot.send_message(msg.chat.id, "❌ Not found.")

@bot.message_handler(commands=["reject"])
def cmd_reject(msg):
    if not is_admin(msg.from_user.id): return
    parts = msg.text.split()
    if len(parts) < 2:
        bot.send_message(msg.chat.id, "Usage: /reject <sub_id>"); return
    result = reject_submission(int(parts[1]))
    if result:
        uid, title = result
        try: bot.send_message(uid, f"❌ Submission rejected. Task: {title}")
        except: pass
        bot.send_message(msg.chat.id, f"❌ Sub #{parts[1]} rejected.")
    else:
        bot.send_message(msg.chat.id, "❌ Not found.")

@bot.message_handler(commands=["addbalance"])
def cmd_add(msg):
    if not is_admin(msg.from_user.id): return
    parts = msg.text.split()
    if len(parts) < 3:
        bot.send_message(msg.chat.id, "Usage: /addbalance <uid> <amount>"); return
    add_balance(int(parts[1]), float(parts[2]))
    bot.send_message(msg.chat.id, f"✅ Added ${parts[2]} to {parts[1]}")
    try: bot.send_message(int(parts[1]), f"✅ *${float(parts[2]):.4f} added to your balance!*", parse_mode="Markdown")
    except: pass

@bot.message_handler(commands=["deductbalance"])
def cmd_deduct(msg):
    if not is_admin(msg.from_user.id): return
    parts = msg.text.split()
    if len(parts) < 3:
        bot.send_message(msg.chat.id, "Usage: /deductbalance <uid> <amount>"); return
    deduct_balance(int(parts[1]), float(parts[2]))
    bot.send_message(msg.chat.id, f"✅ Deducted ${parts[2]} from {parts[1]}")

# ============================================================
#  📲  INLINE CALLBACK HANDLER
# ============================================================
@bot.callback_query_handler(func=lambda call: True)
def callback_handler(call):
    uid  = call.from_user.id
    data = call.data

    if data.startswith("approve_") and is_admin(uid):
        sub_id = int(data.split("_")[1])
        result = approve_submission(sub_id)
        if result:
            user_id, reward = result
            try:
                bot.send_message(
                    user_id,
                    f"✅ *Your submission has been approved!*\n💰 ${reward:.4f} credited to your balance.",
                    parse_mode="Markdown"
                )
            except: pass
            bot.answer_callback_query(call.id, f"✅ Approved! ${reward:.4f} credited.")
            try: bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id, reply_markup=None)
            except: pass
        else:
            bot.answer_callback_query(call.id, "❌ Not found or already processed.")

    elif data.startswith("reject_") and is_admin(uid):
        sub_id = int(data.split("_")[1])
        result = reject_submission(sub_id)
        if result:
            user_id, title = result
            try:
                bot.send_message(user_id, f"❌ *Submission rejected.*\nTask: {title}", parse_mode="Markdown")
            except: pass
            bot.answer_callback_query(call.id, "❌ Rejected.")
            try: bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id, reply_markup=None)
            except: pass
        else:
            bot.answer_callback_query(call.id, "❌ Not found.")

    elif data.startswith("approvewd_") and is_admin(uid):
        wd_id = int(data.split("_")[1])
        row   = approve_withdrawal(wd_id)
        if row:
            try:
                bot.send_message(
                    row["user_id"],
                    f"✅ *Withdrawal approved!*\n"
                    f"Amount: ${float(row['receive']):.4f}\n"
                    f"Method: {row['method']}\n"
                    f"Wallet: `{row['wallet']}`",
                    parse_mode="Markdown"
                )
            except: pass
            bot.answer_callback_query(call.id, "✅ Withdrawal approved!")
            try: bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id, reply_markup=None)
            except: pass
        else:
            bot.answer_callback_query(call.id, "❌ Not found.")

    elif data.startswith("rejectwd_") and is_admin(uid):
        wd_id = int(data.split("_")[1])
        row   = reject_withdrawal(wd_id)
        if row:
            try:
                bot.send_message(
                    row["user_id"],
                    f"❌ *Withdrawal rejected.*\n${float(row['amount']):.4f} refunded to your balance.",
                    parse_mode="Markdown"
                )
            except: pass
            bot.answer_callback_query(call.id, "❌ Rejected & refunded.")
            try: bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id, reply_markup=None)
            except: pass
        else:
            bot.answer_callback_query(call.id, "❌ Not found.")

    else:
        bot.answer_callback_query(call.id, "❌ Access denied.")

# ============================================================
#  📨  MAIN MESSAGE ROUTER
# ============================================================
@bot.message_handler(content_types=["text", "photo", "video", "document", "voice", "audio"])
def main_router(msg):
    uid   = msg.from_user.id
    ensure_user(msg)

    if is_banned(uid):
        bot.send_message(uid, "🚫 You are banned.")
        return

    text  = msg.text or ""
    state = get_state(uid)
    data  = get_data(uid)

    # ── Cancel — সবসময় কাজ করবে ──────────────────────────
    if text == "❌ Cancel":
        send_home(uid, "❌ Cancelled.")
        return

    # ── Home buttons ───────────────────────────────────────
    if text == "💰 Balance":
        handle_balance(uid); return
    if text == "📋 Tasks":
        handle_tasks(uid); return
    if text == "📤 Withdraw":
        handle_withdraw_start(uid); return
    if text == "👤 Profile":
        handle_profile(uid); return
    if text == "👥 My Referrals":
        handle_referrals(uid); return
    if text == "🏆 Top":
        handle_top(uid); return
    if text == "🏠 Home":
        send_home(uid); return
    if text == "Admin Panel 👑" and is_admin(uid):
        bot.send_message(uid, "⚙️ *Admin Panel*\n\nChoose an option:",
                         reply_markup=admin_main_kb(), parse_mode="Markdown")
        set_state(uid, "admin_main")
        return

    # ── Task flow ──────────────────────────────────────────
    if state == "task_select_category":
        cats = get_categories()
        if text in cats:
            tasks = get_tasks_by_category(text)
            if not tasks:
                bot.send_message(uid, "⚠️ No tasks in this category.", reply_markup=main_kb(uid))
                return
            kb = ReplyKeyboardMarkup(resize_keyboard=True)
            for t in tasks:
                kb.row(KeyboardButton(t["title"]))
            kb.row(KeyboardButton("❌ Cancel"))
            bot.send_message(uid, "📌 Select a task:", reply_markup=kb)
            set_state(uid, "task_select_task", {"category": text, "tasks": [dict(t) for t in tasks]})
        return

    if state == "task_select_task":
        tasks    = data.get("tasks", [])
        selected = next((t for t in tasks if t["title"] == text), None)
        if selected:
            show_task_details(uid, selected)
        return

    if state == "task_view":
        task = data.get("task")
        if not task:
            send_home(uid); return
        if text == "▶️ Start":
            handle_task_start(uid, task)
        return

    if state == "task_show_creds":
        task = data.get("task")
        if not task:
            send_home(uid); return
        if text == "✅ Account Registered":
            if task.get("has_2fa") and task.get("totp_key"):
                bot.send_message(uid,
                    "🔑 *Please enter your 2FA key to get the code:*",
                    reply_markup=cancel_kb(), parse_mode="Markdown")
                set_state(uid, "task_2fa_key", {"task": task})
            else:
                sub_id = create_submission(uid, task["task_id"])
                notify_admin_submission(uid, task, sub_id)
                bot.send_message(uid, "✅ *Your report has been received! Please wait for review.*",
                                 reply_markup=main_kb(uid), parse_mode="Markdown")
                clear_state(uid)
        return

    if state == "task_2fa_key":
        task = data.get("task")
        key  = text.strip().replace(" ", "")
        code = generate_totp(key)
        if not code:
            bot.send_message(uid, "❌ Invalid 2FA key. Try again.", reply_markup=cancel_kb())
            return
        bot.send_message(uid,
            f"🔑 *Your one-time code:* `{code}`\n\n👆 Tap the code to copy",
            parse_mode="Markdown")
        bot.send_message(uid,
            "👉 Press the button below to confirm registration:",
            reply_markup=registered_done_kb())
        set_state(uid, "task_2fa_confirm", {"task": task})
        return

    if state == "task_2fa_confirm":
        task = data.get("task")
        if text == "✅ Account Registered Done":
            sub_id = create_submission(uid, task["task_id"])
            notify_admin_submission(uid, task, sub_id)
            bot.send_message(uid, "✅ *Your report has been received! Please wait for review.*",
                             reply_markup=main_kb(uid), parse_mode="Markdown")
            clear_state(uid)
        return

    # ── Withdraw flow ──────────────────────────────────────
    if state == "withdraw_method":
        method_map = {"bKash": "bKash", "Nagad": "Nagad", "Binance (UID)": "Binance"}
        if text in method_map:
            method  = method_map[text]
            min_amt = get_min_withdraw(method)
            if method == "Binance":
                fee_disp      = f"${float(get_setting('binance_fee_flat','0.025')):.3f} flat"
                wallet_prompt = "📤 Enter your *Binance UID*:"
            else:
                pct_key       = "bkash_fee_pct" if method == "bKash" else "nagad_fee_pct"
                fee_disp      = f"{get_setting(pct_key,'10')}%"
                wallet_prompt = f"📤 Enter your *{method} number*:"
            bot.send_message(uid,
                f"*You selected {method}*\n"
                f"📉 Fee: {fee_disp}\n"
                f"🔢 Minimum withdrawal: ${min_amt:.2f}\n\n"
                f"{wallet_prompt}",
                reply_markup=cancel_kb(), parse_mode="Markdown")
            set_state(uid, "withdraw_wallet", {"method": method, "min": min_amt})
        return

    if state == "withdraw_wallet":
        wallet = text.strip()
        if len(wallet) < 5:
            bot.send_message(uid, "❌ Invalid. Enter a valid wallet/number.")
            return
        method = data["method"]
        if method == "Binance":
            fee_disp = f"${float(get_setting('binance_fee_flat','0.025')):.3f} flat"
        else:
            pct_key  = "bkash_fee_pct" if method == "bKash" else "nagad_fee_pct"
            fee_disp = f"{get_setting(pct_key,'10')}%"
        bot.send_message(uid,
            f"*You selected {method}*\n"
            f"📉 Fee: {fee_disp}\n"
            f"🔢 Minimum withdrawal: ${data['min']:.2f}\n\n"
            f"💵 Enter amount to withdraw:",
            reply_markup=cancel_kb(), parse_mode="Markdown")
        update_data(uid, wallet=wallet)
        set_state(uid, "withdraw_amount", data)
        return

    if state == "withdraw_amount":
        try:
            amount = round(float(text.strip()), 4)
        except:
            bot.send_message(uid, "❌ Enter a valid number."); return
        method  = data["method"]
        wallet  = data["wallet"]
        min_amt = data["min"]
        bal     = get_balance(uid)
        if amount < min_amt:
            bot.send_message(uid, f"❌ Minimum withdrawal is ${min_amt:.2f}"); return
        if amount > bal:
            bot.send_message(uid, f"❌ Insufficient balance. Your balance: ${bal:.4f}"); return
        fee, receive = calc_withdraw(method, amount)
        wd_id = create_withdrawal(uid, method, wallet, amount, fee, receive)
        bot.send_message(uid,
            f"✅ *Withdrawal request created!*\n\n"
            f"💳 Method: {method}\n"
            f"👛 Wallet: `{wallet}`\n"
            f"💵 Debit: ${amount:.4f}\n"
            f"📉 Fee: ${fee:.4f}\n"
            f"💰 You will receive: ${receive:.4f}",
            reply_markup=main_kb(uid), parse_mode="Markdown")
        user  = get_user(uid)
        notif = (
            f"📤 *New Withdrawal Request*\n\n"
            f"🆔 WD ID: `{wd_id}`\n"
            f"👤 User: `{uid}` ({user['full_name'] if user else ''})\n"
            f"💳 Method: {method}\n"
            f"👛 Wallet: `{wallet}`\n"
            f"💵 Amount: ${amount:.4f}\n"
            f"📉 Fee: ${fee:.4f}\n"
            f"💰 Receive: ${receive:.4f}"
        )
        for adm in ADMIN_IDS:
            kb2 = InlineKeyboardMarkup()
            kb2.row(
                InlineKeyboardButton("✅ Approve", callback_data=f"approvewd_{wd_id}"),
                InlineKeyboardButton("❌ Reject",  callback_data=f"rejectwd_{wd_id}")
            )
            try: bot.send_message(adm, notif, reply_markup=kb2, parse_mode="Markdown")
            except: pass
        forward_to_channel(notif)
        clear_state(uid)
        return

    # ── Admin flows ────────────────────────────────────────
    if is_admin(uid):
        handle_admin(uid, msg, text, state, data)

# ============================================================
#  📋  TASK DISPLAY FUNCTIONS
# ============================================================
def handle_tasks(uid):
    cats = get_categories()
    if not cats:
        bot.send_message(uid, "⚠️ No tasks available yet.", reply_markup=main_kb(uid))
        return
    kb = ReplyKeyboardMarkup(resize_keyboard=True)
    for c in cats:
        kb.row(KeyboardButton(c))
    kb.row(KeyboardButton("❌ Cancel"))
    bot.send_message(uid, "📂 Please select a task category:", reply_markup=kb)
    set_state(uid, "task_select_category")

def show_task_details(uid, task):
    if already_submitted_today(uid, task["task_id"]):
        bot.send_message(uid,
            "⚠️ You already submitted this task today. Try again tomorrow.",
            reply_markup=main_kb(uid))
        clear_state(uid)
        return
    review_hours  = task.get("review_hours")  or DEFAULT_REVIEW_TIME
    disp_title    = task.get("display_title") or DEFAULT_TASK_TITLE
    desc_headline = task.get("desc_headline") or DEFAULT_DESC_HEADLINE
    display_txt   = build_task_display(review_hours, disp_title, desc_headline)
    bot.send_message(uid, display_txt, reply_markup=task_action_kb())
    task_dict = dict(task) if not isinstance(task, dict) else task
    set_state(uid, "task_view", {"task": task_dict})

def handle_task_start(uid, task):
    if isinstance(task, sqlite3.Row):
        task = dict(task)

    cred_lines = []
    if task.get("first_name"):    cred_lines.append(f"👤 First name: `{task['first_name']}`")
    if task.get("last_name"):     cred_lines.append(f"👤 Last name: `{task['last_name']}`")
    if task.get("username_cred"): cred_lines.append(f"🔖 Username: `{task['username_cred']}`")
    if task.get("password_cred"): cred_lines.append(f"🔑 Password: `{task['password_cred']}`")

    if cred_lines:
        cred_block = (
            "🔐 *Account Credentials*\n"
            "━━━━━━━━━━━━━━━━━━━━━\n" +
            "\n".join(cred_lines) +
            "\n━━━━━━━━━━━━━━━━━━━━━\n"
            "👆 Tap any value to copy"
        )
        bot.send_message(uid, cred_block, parse_mode="Markdown")
        bot.send_message(uid,
            "✅ Complete the registration using the credentials above, "
            "then press *Account Registered* to confirm.",
            reply_markup=registered_kb(), parse_mode="Markdown")
        set_state(uid, "task_show_creds", {"task": task})
    else:
        sub_id = create_submission(uid, task["task_id"])
        notify_admin_submission(uid, task, sub_id)
        bot.send_message(uid, "✅ *Your report has been received! Please wait for review.*",
                         reply_markup=main_kb(uid), parse_mode="Markdown")
        clear_state(uid)

# ============================================================
#  💰  BALANCE / PROFILE / TOP / REFERRALS
# ============================================================
def handle_balance(uid):
    bal = get_balance(uid)
    with get_db() as conn:
        pending = conn.execute(
            "SELECT COUNT(*) as c FROM submissions WHERE user_id=? AND status='pending'", (uid,)
        ).fetchone()["c"]
    bot.send_message(uid,
        f"💰 *Your balance: ${bal:.4f}*\n\n⏳ Pending submissions: {pending}",
        reply_markup=main_kb(uid), parse_mode="Markdown")

def handle_profile(uid):
    user = get_user(uid)
    if not user:
        send_home(uid); return
    with get_db() as conn:
        done = conn.execute(
            "SELECT COUNT(*) as c FROM submissions WHERE user_id=? AND status='approved'", (uid,)
        ).fetchone()["c"]
    bot.send_message(uid,
        f"👤 *Your Profile:*\n\n"
        f"ℹ️ ID: `{uid}`\n"
        f"💵 Total Earning: ${float(user['total_earned']):.4f}\n"
        f"✅ Completed Tasks: {done}",
        reply_markup=main_kb(uid), parse_mode="Markdown")

def handle_top(uid):
    lb     = get_leaderboard()
    medals = ["🥇", "🥈", "🥉", "4️⃣", "5️⃣"]
    if not lb:
        bot.send_message(uid, "🏆 *Top 5 Users Today*\n\nNo completed tasks yet.",
                         reply_markup=main_kb(uid), parse_mode="Markdown")
        return
    lines = "\n".join(
        f"{medals[i]} {mask_id(r['user_id'])} — {r['completed']} tasks"
        for i, r in enumerate(lb)
    )
    bot.send_message(uid,
        "🏆 *Top 5 Users Today*\n\n"
        "ℹ️ Results announced daily 7:00–9:00 AM, winners are rewarded.\n"
        "🔄 Updates every 30 minutes.\n\n" + lines,
        reply_markup=main_kb(uid), parse_mode="Markdown")

def handle_referrals(uid):
    bot_info = bot.get_me()
    ref_link = f"https://t.me/{bot_info.username}?start=ref_{uid}"
    with get_db() as conn:
        total   = conn.execute("SELECT COUNT(*) as c FROM referrals WHERE referrer_id=?", (uid,)).fetchone()["c"]
        new_24h = conn.execute("""SELECT COUNT(*) as c FROM referrals WHERE referrer_id=?
                                  AND joined_at>=datetime('now','-1 day')""", (uid,)).fetchone()["c"]
        e30d    = conn.execute("""SELECT COALESCE(SUM(earned),0) as e FROM referrals WHERE referrer_id=?
                                  AND joined_at>=datetime('now','-30 days')""", (uid,)).fetchone()["e"]
        e24h    = conn.execute("""SELECT COALESCE(SUM(earned),0) as e FROM referrals WHERE referrer_id=?
                                  AND joined_at>=datetime('now','-1 day')""", (uid,)).fetchone()["e"]
    pct = get_setting("referral_pct", "20")
    bot.send_message(uid,
        f"👥 *Your Referrals*\n\n"
        f"👥 Total referrals: {total}\n"
        f"🆕 New in last 24 hours: {new_24h}\n\n"
        f"💰 Earned in last 30 days: ${float(e30d):.4f}\n"
        f"💵 Earned in last 24 hours: ${float(e24h):.4f}\n\n"
        f"🔗 Your referral link:\n`{ref_link}`\n\n"
        f"ℹ️ You receive {pct}% of your referrals' earnings.",
        reply_markup=main_kb(uid), parse_mode="Markdown")

def handle_withdraw_start(uid):
    bal = get_balance(uid)
    bot.send_message(uid,
        f"📤 *Choose withdraw method:*\n\nYour balance: ${bal:.4f}",
        reply_markup=withdraw_method_kb(), parse_mode="Markdown")
    set_state(uid, "withdraw_method")

# ============================================================
#  ⚙️  ADMIN HANDLER
# ============================================================
def handle_admin(uid, msg, text, state, data):

    # ── Navigation ────────────────────────────────────────
    if text == "📋 Task Manager":
        bot.send_message(uid, "📋 *Task Manager*", reply_markup=admin_task_kb(), parse_mode="Markdown")
        set_state(uid, "admin_tasks"); return

    if text == "💰 Withdraw Manager":
        bot.send_message(uid, "💰 *Withdraw Manager*", reply_markup=admin_wd_kb(), parse_mode="Markdown")
        set_state(uid, "admin_wd"); return

    if text == "👥 Users Manager":
        bot.send_message(uid, "👥 *Users Manager*", reply_markup=admin_users_kb(), parse_mode="Markdown")
        set_state(uid, "admin_users"); return

    if text == "📢 Broadcast":
        bot.send_message(uid,
            "📢 *Broadcast*\n\nSend any message (text, photo, video, file, voice).\n"
            "It will be forwarded to ALL users.",
            reply_markup=cancel_kb(), parse_mode="Markdown")
        set_state(uid, "admin_broadcast"); return

    if text == "⚙️ Settings":
        show_admin_settings(uid); return

    if text == "📊 Statistics":
        show_statistics(uid); return

    if text == "🔙 Admin Menu":
        bot.send_message(uid, "⚙️ *Admin Panel*", reply_markup=admin_main_kb(), parse_mode="Markdown")
        set_state(uid, "admin_main"); return

    # ── TASK MANAGER ──────────────────────────────────────
    if state == "admin_tasks":
        if text == "➕ Create Task":
            bot.send_message(uid, "📝 Enter *Task Title* (internal name):",
                             reply_markup=cancel_kb(), parse_mode="Markdown")
            set_state(uid, "atask_title"); return
        if text == "📂 Task List":
            show_task_list(uid); return
        if text == "🗑️ Delete Task":
            bot.send_message(uid, "🗑️ Enter Task ID to delete:", reply_markup=cancel_kb())
            set_state(uid, "atask_delete"); return
        if text == "✏️ Edit Task":
            bot.send_message(uid, "✏️ Enter Task ID to edit:", reply_markup=cancel_kb())
            set_state(uid, "atask_edit_id"); return

    # ── CREATE TASK — step by step ────────────────────────
    if state == "atask_title":
        update_data(uid, title=text.strip())
        bot.send_message(uid, "💰 Enter *Reward* (USD, e.g. 0.05):",
                         reply_markup=cancel_kb(), parse_mode="Markdown")
        set_state(uid, "atask_reward", get_data(uid)); return

    if state == "atask_reward":
        try:    reward = float(text.strip())
        except: bot.send_message(uid, "❌ Invalid number."); return
        update_data(uid, reward=reward)
        bot.send_message(uid, "📂 Enter *Category* name:",
                         reply_markup=cancel_kb(), parse_mode="Markdown")
        set_state(uid, "atask_category", get_data(uid)); return

    if state == "atask_category":
        update_data(uid, category=text.strip())
        bot.send_message(uid, "👤 Enter *First Name* for credentials (or Skip):",
                         reply_markup=skip_cancel_kb(), parse_mode="Markdown")
        set_state(uid, "atask_fname", get_data(uid)); return

    if state == "atask_fname":
        update_data(uid, first_name="" if text == "⏭️ Skip" else text.strip())
        bot.send_message(uid, "👤 Enter *Last Name* (or Skip):",
                         reply_markup=skip_cancel_kb(), parse_mode="Markdown")
        set_state(uid, "atask_lname", get_data(uid)); return

    if state == "atask_lname":
        update_data(uid, last_name="" if text == "⏭️ Skip" else text.strip())
        bot.send_message(uid, "🔖 Enter *Username* credential (or Skip):",
                         reply_markup=skip_cancel_kb(), parse_mode="Markdown")
        set_state(uid, "atask_uname", get_data(uid)); return

    if state == "atask_uname":
        update_data(uid, username_cred="" if text == "⏭️ Skip" else text.strip())
        bot.send_message(uid, "🔑 Enter *Password* (or Skip):",
                         reply_markup=skip_cancel_kb(), parse_mode="Markdown")
        set_state(uid, "atask_pass", get_data(uid)); return

    if state == "atask_pass":
        update_data(uid, password_cred="" if text == "⏭️ Skip" else text.strip())
        bot.send_message(uid, "🔐 Does this task require *2FA*?",
                         reply_markup=yes_no_kb(), parse_mode="Markdown")
        set_state(uid, "atask_2fa", get_data(uid)); return

    if state == "atask_2fa":
        has_2fa = 1 if text == "✅ Yes" else 0
        update_data(uid, has_2fa=has_2fa)
        if has_2fa:
            bot.send_message(uid, "🔑 Enter the *TOTP Secret Key*:",
                             reply_markup=cancel_kb(), parse_mode="Markdown")
            set_state(uid, "atask_totp", get_data(uid))
        else:
            update_data(uid, totp_key="")
            show_task_preview(uid)
        return

    if state == "atask_totp":
        key = text.strip()
        if not generate_totp(key):
            bot.send_message(uid, "❌ Invalid TOTP key. Try again."); return
        update_data(uid, totp_key=key)
        show_task_preview(uid)
        return

    # ── TASK PREVIEW — ৩টা আলাদা বাটন দিয়ে edit করা যাবে ──
    if state == "atask_preview":
        if text == "💾 Save Task":
            finalize_create_task(uid)
            return
        if text == "✏️ Review Time":
            bot.send_message(uid,
                "⏳ Enter new *Review Time* (hours):\n\nExample: 24",
                reply_markup=cancel_kb(), parse_mode="Markdown")
            set_state(uid, "atask_preview_review", get_data(uid))
            return
        if text == "📋 Task Title":
            bot.send_message(uid,
                "📋 Enter new *Task Display Title*:\n\nExample: 📱 Create Fb cookies 🍪",
                reply_markup=cancel_kb(), parse_mode="Markdown")
            set_state(uid, "atask_preview_title", get_data(uid))
            return
        if text == "📄 Description":
            bot.send_message(uid,
                "📄 Enter new *Description* (first line only):\n\n"
                "Example: In this task, you must create a new Fb acc.\n\n"
                "⚠️ The rest of the text (REQUIRED, After registration etc.) is always fixed.",
                reply_markup=cancel_kb(), parse_mode="Markdown")
            set_state(uid, "atask_preview_desc", get_data(uid))
            return
        return

    if state == "atask_preview_review":
        try:    val = int(text.strip())
        except:
            bot.send_message(uid, "❌ Enter a number. Example: 24"); return
        update_data(uid, review_hours=val)
        bot.send_message(uid, f"✅ Review Time set to *{val} hours*.", parse_mode="Markdown")
        show_task_preview(uid)
        return

    if state == "atask_preview_title":
        update_data(uid, display_title=text.strip())
        bot.send_message(uid, "✅ Task Title updated.", parse_mode="Markdown")
        show_task_preview(uid)
        return

    if state == "atask_preview_desc":
        update_data(uid, desc_headline=text.strip())
        bot.send_message(uid, "✅ Description updated.", parse_mode="Markdown")
        show_task_preview(uid)
        return

    # ── DELETE TASK ───────────────────────────────────────
    if state == "atask_delete":
        try:    task_id = int(text.strip())
        except: bot.send_message(uid, "❌ Invalid ID."); return
        task = get_task(task_id)
        if not task:
            bot.send_message(uid, "❌ Task not found."); return
        with get_db() as conn:
            conn.execute("UPDATE tasks SET is_active=0 WHERE task_id=?", (task_id,))
        bot.send_message(uid, f"✅ Task *{task['title']}* (ID:{task_id}) deleted.",
                         reply_markup=admin_task_kb(), parse_mode="Markdown")
        set_state(uid, "admin_tasks"); return

    # ── EDIT TASK ─────────────────────────────────────────
    if state == "atask_edit_id":
        try:    task_id = int(text.strip())
        except: bot.send_message(uid, "❌ Invalid ID."); return
        task = get_task(task_id)
        if not task:
            bot.send_message(uid, "❌ Task not found."); return
        update_data(uid, edit_task_id=task_id)
        kb2 = ReplyKeyboardMarkup(resize_keyboard=True)
        for f in ["Title", "Display Title", "Description", "Review Hours", "Reward",
                  "First Name", "Last Name", "Username", "Password", "2FA Key"]:
            kb2.row(KeyboardButton(f"Edit {f}"))
        kb2.row(KeyboardButton("❌ Cancel"))
        bot.send_message(uid,
            f"✏️ *Task {task_id}: {task['title']}*\n\n"
            f"📂 Category: {task['category']}\n"
            f"💰 Reward: ${task['reward']}\n"
            f"⏳ Review: {task.get('review_hours', DEFAULT_REVIEW_TIME)} hours\n\n"
            f"What do you want to edit?",
            reply_markup=kb2, parse_mode="Markdown")
        set_state(uid, "atask_edit_field", get_data(uid)); return

    if state == "atask_edit_field":
        col_map = {
            "Edit Title":        ("title",          "Enter new Title:"),
            "Edit Display Title":("display_title",  "Enter new Display Title:"),
            "Edit Description":  ("desc_headline",  "Enter new Description (first line only):"),
            "Edit Review Hours": ("review_hours",   "Enter new Review Hours (number):"),
            "Edit Reward":       ("reward",         "Enter new Reward (USD):"),
            "Edit First Name":   ("first_name",     "Enter new First Name:"),
            "Edit Last Name":    ("last_name",      "Enter new Last Name:"),
            "Edit Username":     ("username_cred",  "Enter new Username:"),
            "Edit Password":     ("password_cred",  "Enter new Password:"),
            "Edit 2FA Key":      ("totp_key",       "Enter new TOTP key:"),
        }
        if text in col_map:
            col, prompt = col_map[text]
            update_data(uid, edit_col=col)
            bot.send_message(uid, f"✏️ {prompt}", reply_markup=cancel_kb())
            set_state(uid, "atask_edit_value", get_data(uid))
        return

    if state == "atask_edit_value":
        col     = data.get("edit_col")
        task_id = data.get("edit_task_id")
        val     = text.strip()
        if col == "review_hours":
            try:    val = int(val)
            except: bot.send_message(uid, "❌ Enter a number."); return
        if col == "reward":
            try:    val = float(val)
            except: bot.send_message(uid, "❌ Enter a number."); return
        if col == "totp_key":
            if not generate_totp(val):
                bot.send_message(uid, "❌ Invalid TOTP key."); return
            with get_db() as conn:
                conn.execute("UPDATE tasks SET has_2fa=1 WHERE task_id=?", (task_id,))
        with get_db() as conn:
            conn.execute(f"UPDATE tasks SET {col}=? WHERE task_id=?", (val, task_id))
        bot.send_message(uid, f"✅ *{col}* updated!", reply_markup=admin_task_kb(), parse_mode="Markdown")
        set_state(uid, "admin_tasks"); return

    # ── WITHDRAW MANAGER ──────────────────────────────────
    if state == "admin_wd":
        if text == "📥 Pending Withdrawals":
            show_pending_withdrawals(uid); return
        if text == "⚙️ Fees & Minimums":
            show_admin_settings(uid); return

    if state == "admin_wd_list":
        m = re.match(r"✅ Approve WD#(\d+)", text)
        if m:
            wd_id = int(m.group(1))
            row   = approve_withdrawal(wd_id)
            if row:
                try:
                    bot.send_message(row["user_id"],
                        f"✅ *Withdrawal approved!*\n"
                        f"Amount: ${float(row['receive']):.4f}\n"
                        f"Method: {row['method']}\n"
                        f"Wallet: `{row['wallet']}`",
                        parse_mode="Markdown")
                except: pass
                bot.send_message(uid, f"✅ WD#{wd_id} approved.", reply_markup=admin_wd_kb())
            set_state(uid, "admin_wd"); return
        m = re.match(r"❌ Reject WD#(\d+)", text)
        if m:
            wd_id = int(m.group(1))
            row   = reject_withdrawal(wd_id)
            if row:
                try:
                    bot.send_message(row["user_id"],
                        f"❌ *Withdrawal rejected.*\n${float(row['amount']):.4f} refunded to balance.",
                        parse_mode="Markdown")
                except: pass
                bot.send_message(uid, f"❌ WD#{wd_id} rejected & refunded.", reply_markup=admin_wd_kb())
            set_state(uid, "admin_wd"); return

    # ── USERS MANAGER ─────────────────────────────────────
    if state == "admin_users":
        if text == "🔍 Search User":
            bot.send_message(uid, "🔍 Enter User ID:", reply_markup=cancel_kb())
            set_state(uid, "admin_search_user"); return
        if text == "📋 All Users":
            show_all_users(uid); return

    if state == "admin_search_user":
        try:    s_uid = int(text.strip())
        except: bot.send_message(uid, "❌ Invalid ID."); return
        user = get_user(s_uid)
        if not user:
            bot.send_message(uid, "❌ User not found."); return
        with get_db() as conn:
            done = conn.execute(
                "SELECT COUNT(*) as c FROM submissions WHERE user_id=? AND status='approved'", (s_uid,)
            ).fetchone()["c"]
        kb2 = ReplyKeyboardMarkup(resize_keyboard=True)
        kb2.row(KeyboardButton(f"➕ Add {s_uid}"), KeyboardButton(f"➖ Deduct {s_uid}"))
        kb2.row(
            KeyboardButton(f"🚫 Ban {s_uid}") if not user["is_banned"]
            else KeyboardButton(f"✅ Unban {s_uid}")
        )
        kb2.row(KeyboardButton("🔙 Admin Menu"))
        bot.send_message(uid,
            f"👤 *User Info*\n\n"
            f"🆔 ID: `{s_uid}`\n"
            f"📛 Name: {user['full_name']}\n"
            f"🔖 @{user['username']}\n"
            f"💰 Balance: ${float(user['balance']):.4f}\n"
            f"💵 Total Earned: ${float(user['total_earned']):.4f}\n"
            f"✅ Tasks Done: {done}\n"
            f"🚫 Banned: {'Yes' if user['is_banned'] else 'No'}\n"
            f"📅 Joined: {user['joined_at']}",
            reply_markup=kb2, parse_mode="Markdown")
        update_data(uid, viewed_user=s_uid)
        set_state(uid, "admin_user_action", get_data(uid)); return

    if state == "admin_user_action":
        m = re.match(r"➕ Add (\d+)", text)
        if m:
            update_data(uid, ba="add", bt=int(m.group(1)))
            bot.send_message(uid, "➕ Enter amount to ADD:", reply_markup=cancel_kb())
            set_state(uid, "admin_bal_amt", get_data(uid)); return
        m = re.match(r"➖ Deduct (\d+)", text)
        if m:
            update_data(uid, ba="deduct", bt=int(m.group(1)))
            bot.send_message(uid, "➖ Enter amount to DEDUCT:", reply_markup=cancel_kb())
            set_state(uid, "admin_bal_amt", get_data(uid)); return
        m = re.match(r"🚫 Ban (\d+)", text)
        if m:
            with get_db() as conn:
                conn.execute("UPDATE users SET is_banned=1 WHERE user_id=?", (int(m.group(1)),))
            bot.send_message(uid, f"🚫 User `{m.group(1)}` banned.",
                             reply_markup=admin_users_kb(), parse_mode="Markdown")
            set_state(uid, "admin_users"); return
        m = re.match(r"✅ Unban (\d+)", text)
        if m:
            with get_db() as conn:
                conn.execute("UPDATE users SET is_banned=0 WHERE user_id=?", (int(m.group(1)),))
            bot.send_message(uid, f"✅ User `{m.group(1)}` unbanned.",
                             reply_markup=admin_users_kb(), parse_mode="Markdown")
            set_state(uid, "admin_users"); return

    if state == "admin_bal_amt":
        try:    amount = float(text.strip())
        except: bot.send_message(uid, "❌ Invalid number."); return
        action = data.get("ba")
        target = data.get("bt")
        if action == "add":
            add_balance(target, amount)
            bot.send_message(uid, f"✅ Added ${amount:.4f} to `{target}`.",
                             reply_markup=admin_users_kb(), parse_mode="Markdown")
            try: bot.send_message(target, f"✅ *${amount:.4f} added to your balance!*", parse_mode="Markdown")
            except: pass
        else:
            deduct_balance(target, amount)
            bot.send_message(uid, f"✅ Deducted ${amount:.4f} from `{target}`.",
                             reply_markup=admin_users_kb(), parse_mode="Markdown")
        set_state(uid, "admin_users"); return

    # ── BROADCAST ─────────────────────────────────────────
    if state == "admin_broadcast":
        all_users = get_all_user_ids()
        success   = 0
        if msg.content_type == "text" and text:
            for u in all_users:
                try: bot.send_message(u, text); success += 1; time.sleep(0.05)
                except: pass
        elif msg.content_type in ("photo", "video", "document", "voice", "audio"):
            for u in all_users:
                try: bot.copy_message(u, uid, msg.message_id); success += 1; time.sleep(0.05)
                except: pass
        bot.send_message(uid, f"📢 Broadcast sent to {success}/{len(all_users)} users.",
                         reply_markup=admin_main_kb())
        set_state(uid, "admin_main"); return

    # ── SETTINGS ──────────────────────────────────────────
    settings_map = {
        "💸 Referral %":      ("referral_pct",    "Enter referral commission % (e.g. 20):"),
        "📉 Binance Fee":     ("binance_fee_flat", "Enter Binance flat fee USD (e.g. 0.025):"),
        "📊 bKash Fee %":     ("bkash_fee_pct",   "Enter bKash fee % (e.g. 10):"),
        "📊 Nagad Fee %":     ("nagad_fee_pct",   "Enter Nagad fee % (e.g. 10):"),
        "📡 Forward Channel": ("forward_channel", "Enter channel/group ID (e.g. -1001234567890):"),
    }
    if state == "admin_settings":
        if text == "🔢 Min Withdraw":
            kb2 = ReplyKeyboardMarkup(resize_keyboard=True)
            kb2.row(KeyboardButton("Min bKash"), KeyboardButton("Min Nagad"), KeyboardButton("Min Binance"))
            kb2.row(KeyboardButton("❌ Cancel"))
            bot.send_message(uid, "Set minimum for which method?", reply_markup=kb2)
            set_state(uid, "admin_set_min"); return
        if text in settings_map:
            key, prompt = settings_map[text]
            update_data(uid, setting_key=key)
            bot.send_message(uid, f"⚙️ {prompt}", reply_markup=cancel_kb())
            set_state(uid, "admin_set_val", get_data(uid)); return

    if state == "admin_set_min":
        min_map = {
            "Min bKash":   ("bkash_min",   "Min bKash (USD):"),
            "Min Nagad":   ("nagad_min",   "Min Nagad (USD):"),
            "Min Binance": ("binance_min", "Min Binance (USD):"),
        }
        if text in min_map:
            key, prompt = min_map[text]
            update_data(uid, setting_key=key)
            bot.send_message(uid, f"⚙️ {prompt}", reply_markup=cancel_kb())
            set_state(uid, "admin_set_val", get_data(uid)); return

    if state == "admin_set_val":
        key = data.get("setting_key")
        val = text.strip()
        try:    float(val)
        except: bot.send_message(uid, "❌ Enter a valid number."); return
        set_setting(key, val)
        bot.send_message(uid, f"✅ *{key}* = `{val}`",
                         reply_markup=admin_settings_kb(), parse_mode="Markdown")
        set_state(uid, "admin_settings"); return

# ============================================================
#  🛠️  ADMIN SUB-FUNCTIONS
# ============================================================
def show_task_preview(uid):
    """
    Task create করার সময় preview দেখানো।
    Admin ৩টা জিনিস বদলাতে পারবে: Review Time, Task Title, Description headline।
    বাকি সব fixed।
    """
    d            = get_data(uid)
    review_hours = d.get("review_hours",  DEFAULT_REVIEW_TIME)
    disp_title   = d.get("display_title", DEFAULT_TASK_TITLE)
    desc_headline= d.get("desc_headline", DEFAULT_DESC_HEADLINE)
    preview      = build_task_display(review_hours, disp_title, desc_headline)

    bot.send_message(uid,
        f"👁️ *Task Preview (as users will see it):*\n\n"
        f"{preview}\n\n"
        f"━━━━━━━━━━━━━━━━━━━━━\n"
        f"💰 Reward: ${d.get('reward', 0):.4f}\n"
        f"📂 Category: {d.get('category', 'N/A')}\n"
        f"🔐 2FA: {'Yes' if d.get('has_2fa') else 'No'}\n\n"
        f"Press *💾 Save Task* to save as-is.\n"
        f"Or press any edit button to change that field.",
        reply_markup=task_preview_kb(),
        parse_mode="Markdown"
    )
    set_state(uid, "atask_preview", get_data(uid))

def finalize_create_task(uid):
    d = get_data(uid)
    with get_db() as conn:
        conn.execute("""
            INSERT INTO tasks
            (category, title, display_title, desc_headline, review_hours, reward,
             first_name, last_name, username_cred, password_cred, has_2fa, totp_key)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
        """, (
            d.get("category",     "General"),
            d.get("title",        "Untitled"),
            d.get("display_title", DEFAULT_TASK_TITLE),
            d.get("desc_headline", DEFAULT_DESC_HEADLINE),
            d.get("review_hours",  DEFAULT_REVIEW_TIME),
            d.get("reward",        0.0),
            d.get("first_name",    ""),
            d.get("last_name",     ""),
            d.get("username_cred", ""),
            d.get("password_cred", ""),
            d.get("has_2fa",       0),
            d.get("totp_key",      ""),
        ))
    bot.send_message(uid,
        f"✅ *Task Created Successfully!*\n\n"
        f"📋 Title: {d.get('title')}\n"
        f"📂 Category: {d.get('category')}\n"
        f"💰 Reward: ${d.get('reward', 0):.4f}\n"
        f"⏳ Review: {d.get('review_hours', DEFAULT_REVIEW_TIME)} hours\n"
        f"🔐 2FA: {'Yes' if d.get('has_2fa') else 'No'}",
        reply_markup=admin_task_kb(),
        parse_mode="Markdown"
    )
    set_state(uid, "admin_tasks")

def show_task_list(uid):
    with get_db() as conn:
        tasks = conn.execute(
            "SELECT * FROM tasks WHERE is_active=1 ORDER BY category, task_id"
        ).fetchall()
    if not tasks:
        bot.send_message(uid, "📂 No tasks.", reply_markup=admin_task_kb()); return
    lines = [
        f"🆔 `{t['task_id']}` | {t['title']} | 📂 {t['category']} | 💰 ${t['reward']}"
        for t in tasks
    ]
    text = "📂 *Task List:*\n\n" + "\n".join(lines)
    for chunk in [text[i:i+4000] for i in range(0, len(text), 4000)]:
        bot.send_message(uid, chunk, reply_markup=admin_task_kb(), parse_mode="Markdown")

def show_pending_withdrawals(uid):
    rows = get_pending_withdrawals()
    if not rows:
        bot.send_message(uid, "✅ No pending withdrawals.", reply_markup=admin_wd_kb()); return
    kb2 = ReplyKeyboardMarkup(resize_keyboard=True)
    for r in rows:
        kb2.row(
            KeyboardButton(f"✅ Approve WD#{r['wd_id']}"),
            KeyboardButton(f"❌ Reject WD#{r['wd_id']}")
        )
    kb2.row(KeyboardButton("🔙 Admin Menu"))
    lines = [
        f"🆔 `{r['wd_id']}` | 👤 `{r['user_id']}` ({r['full_name']})\n"
        f"   💳 {r['method']} | 👛 `{r['wallet']}`\n"
        f"   💵 ${r['amount']:.4f} → ${r['receive']:.4f}"
        for r in rows
    ]
    bot.send_message(uid,
        f"📥 *Pending Withdrawals ({len(rows)}):*\n\n" + "\n\n".join(lines),
        reply_markup=kb2, parse_mode="Markdown")
    set_state(uid, "admin_wd_list")

def show_all_users(uid):
    with get_db() as conn:
        users = conn.execute(
            "SELECT user_id, full_name, balance, total_earned, is_banned "
            "FROM users ORDER BY total_earned DESC LIMIT 50"
        ).fetchall()
    if not users:
        bot.send_message(uid, "👥 No users yet.", reply_markup=admin_users_kb()); return
    lines = [f"`{u['user_id']}` | {u['full_name']} | ${float(u['balance']):.2f}" for u in users]
    text  = "👥 *Users (top 50):*\n\n" + "\n".join(lines)
    bot.send_message(uid, text[:4000], reply_markup=admin_users_kb(), parse_mode="Markdown")

def show_admin_settings(uid):
    bot.send_message(uid,
        f"⚙️ *Current Settings:*\n\n"
        f"💸 Referral: {get_setting('referral_pct')}%\n"
        f"📉 Binance Fee: ${get_setting('binance_fee_flat')}\n"
        f"📊 bKash Fee: {get_setting('bkash_fee_pct')}%\n"
        f"📊 Nagad Fee: {get_setting('nagad_fee_pct')}%\n"
        f"🔢 Min bKash: ${get_setting('bkash_min')}\n"
        f"🔢 Min Nagad: ${get_setting('nagad_min')}\n"
        f"🔢 Min Binance: ${get_setting('binance_min')}\n"
        f"📡 Forward Channel: {get_setting('forward_channel')}",
        reply_markup=admin_settings_kb(), parse_mode="Markdown")
    set_state(uid, "admin_settings")

def show_statistics(uid):
    with get_db() as conn:
        tu  = conn.execute("SELECT COUNT(*) as c FROM users").fetchone()["c"]
        tt  = conn.execute("SELECT COUNT(*) as c FROM tasks WHERE is_active=1").fetchone()["c"]
        ts  = conn.execute("SELECT COUNT(*) as c FROM submissions WHERE status='approved'").fetchone()["c"]
        td  = conn.execute(
            "SELECT COUNT(*) as c FROM submissions WHERE status='approved' AND sub_date=date('now')"
        ).fetchone()["c"]
        twd = conn.execute(
            "SELECT COALESCE(SUM(amount),0) as s FROM withdrawals WHERE status='approved'"
        ).fetchone()["s"]
        pwd = conn.execute("SELECT COUNT(*) as c FROM withdrawals WHERE status='pending'").fetchone()["c"]
    bot.send_message(uid,
        f"📊 *Statistics:*\n\n"
        f"👥 Total Users: {tu}\n"
        f"📋 Active Tasks: {tt}\n"
        f"✅ Total Approved Submissions: {ts}\n"
        f"📈 Today's Completed Tasks: {td}\n"
        f"💰 Total Withdrawn: ${float(twd):.4f}\n"
        f"⏳ Pending Withdrawals: {pwd}",
        reply_markup=admin_main_kb(), parse_mode="Markdown")

# ============================================================
#  🚀  MAIN
# ============================================================
if __name__ == "__main__":
    init_db()
    print("✅ TasklyBot v3 is running...")
    bot.infinity_polling(timeout=30, long_polling_timeout=30, skip_pending=True)
