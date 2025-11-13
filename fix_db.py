# fix_db.py — одноразовый патч схемы app.db
import sqlite3, os

DB = "app.db"
assert os.path.exists(DB), f"Не найден {DB} рядом с main.py"

con = sqlite3.connect(DB)
cur = con.cursor()

def cols(t):
    return {r[1] for r in cur.execute(f"PRAGMA table_info({t})")}

def has_table(t):
    return cur.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (t,)).fetchone() is not None

def add_col(t, name, ddl):
    if name not in cols(t):
        cur.execute(f"ALTER TABLE {t} ADD COLUMN {name} {ddl}")
        print(f"[OK] {t}.{name} добавлен")

# --- submissions: добавим explain (и на всякий случай базовые поля) ---
if has_table("submissions"):
    add_col("submissions", "explain", "TEXT DEFAULT ''")
    add_col("submissions", "lang", "TEXT")
    add_col("submissions", "code", "TEXT")
    add_col("submissions", "verdict", "TEXT DEFAULT 'Pending'")
    add_col("submissions", "stdout", "TEXT DEFAULT ''")
    add_col("submissions", "stderr", "TEXT DEFAULT ''")
    add_col("submissions", "time_ms", "INTEGER DEFAULT 0")

# --- messages: новые имена столбцов ---
if has_table("messages"):
    # нужные нам поля
    add_col("messages", "from_id", "INTEGER")
    add_col("messages", "text", "TEXT DEFAULT ''")
    add_col("messages", "created_at", "DATETIME DEFAULT CURRENT_TIMESTAMP")
    # если есть старые — скопируем значения
    old_cols = cols("messages")
    if "sender_id" in old_cols:
        cur.execute("UPDATE messages SET from_id = COALESCE(from_id, sender_id)")
        print("[OK] messages.from_id заполнен из sender_id")
    if "content" in old_cols:
        cur.execute("UPDATE messages SET text = COALESCE(text, content, '')")
        print("[OK] messages.text заполнен из content")

# --- group_members: чтобы заявки/время не падали ---
if has_table("group_members"):
    add_col("group_members", "approved", "INTEGER DEFAULT 0")
    add_col("group_members", "created_at", "DATETIME DEFAULT CURRENT_TIMESTAMP")

con.commit(); con.close()
print("\nГотово: схема обновлена. Перезапустите сервер и проверьте страницы.")