# migrate_sqlite.py
import sqlite3, os, datetime as dt

DB = "app.db"
assert os.path.exists(DB), "Нет файла app.db рядом с main.py"

con = sqlite3.connect(DB)
cur = con.cursor()
cur.execute("PRAGMA foreign_keys=OFF")

def has_table(t):
    return cur.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (t,)).fetchone() is not None

def cols(t):
    try:
        return [r[1] for r in cur.execute(f"PRAGMA table_info({t})")]
    except sqlite3.OperationalError:
        return []

def recreate_messages():
    if not has_table("messages"):
        cur.execute("""
        CREATE TABLE messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            group_id INTEGER,
            from_id INTEGER NOT NULL,
            to_id INTEGER,
            text TEXT NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )""")
        print("создана: messages (новая)")
        return

    c = cols("messages")
    need = ("from_id" not in c) or ("text" not in c) or ("sender_id" in c)
    if not need:
        print("ok: messages")
        return

    cur.execute("ALTER TABLE messages RENAME TO messages_old")
    cur.execute("""
    CREATE TABLE messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        group_id INTEGER,
        from_id INTEGER NOT NULL,
        to_id INTEGER,
        text TEXT NOT NULL,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP
    )""")

    # переносим строки руками (разные старые имена колонок)
    c_old = [r[1] for r in cur.execute("PRAGMA table_info(messages_old)")]
    sel = con.cursor()
    sel.execute("SELECT * FROM messages_old")
    names = [d[0] for d in sel.description]
    rows = sel.fetchall()

    to_ins = []
    for r in rows:
        row = dict(zip(names, r))
        group_id = row.get("group_id")
        from_id  = row.get("from_id", row.get("sender_id"))
        to_id    = row.get("to_id")
        text     = row.get("text", row.get("content",""))
        created  = row.get("created_at") or dt.datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
        if not from_id:
            # без отправителя смысла нет — пропустим такую строку
            continue
        to_ins.append((group_id, from_id, to_id, text, created))

    if to_ins:
        cur.executemany("INSERT INTO messages (group_id, from_id, to_id, text, created_at) VALUES (?,?,?,?,?)", to_ins)

    cur.execute("DROP TABLE messages_old")
    print(f"мигрирована: messages ({len(to_ins)} строк)")

def recreate_submissions():
    if not has_table("submissions"):
        cur.execute("""
        CREATE TABLE submissions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            task_id INTEGER NOT NULL,
            lang TEXT NOT NULL,
            code TEXT NOT NULL,
            verdict TEXT DEFAULT 'Pending',
            stdout TEXT DEFAULT '',
            stderr TEXT DEFAULT '',
            time_ms INTEGER DEFAULT 0,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )""")
        print("создана: submissions (новая)")
        return

    c = cols("submissions")
    need = ("code" not in c) or ("lang" not in c) or ("source" in c)
    if not need:
        print("ok: submissions")
        return

    cur.execute("ALTER TABLE submissions RENAME TO submissions_old")
    cur.execute("""
    CREATE TABLE submissions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        task_id INTEGER NOT NULL,
        lang TEXT NOT NULL,
        code TEXT NOT NULL,
        verdict TEXT DEFAULT 'Pending',
        stdout TEXT DEFAULT '',
        stderr TEXT DEFAULT '',
        time_ms INTEGER DEFAULT 0,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP
    )""")

    sel = con.cursor()
    sel.execute("SELECT * FROM submissions_old")
    names = [d[0] for d in sel.description]
    rows = sel.fetchall()

    to_ins = []
    for r in rows:
        row = dict(zip(names, r))
        uid = row.get("user_id")
        tid = row.get("task_id")
        lang = row.get("lang") or "python"
        code = row.get("code", row.get("source", "")) or ""
        verdict = row.get("verdict") or "Pending"
        stdout = row.get("stdout") or ""
        stderr = row.get("stderr") or ""
        time_ms = row.get("time_ms") or 0
        created = row.get("created_at") or dt.datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
        if not uid or not tid:
            continue
        to_ins.append((uid, tid, lang, code, verdict, stdout, stderr, time_ms, created))

    if to_ins:
        cur.executemany("""
        INSERT INTO submissions (user_id,task_id,lang,code,verdict,stdout,stderr,time_ms,created_at)
        VALUES (?,?,?,?,?,?,?,?,?)
        """, to_ins)

    cur.execute("DROP TABLE submissions_old")
    print(f"мигрирована: submissions ({len(to_ins)} строк)")

def recreate_friend_requests():
    if not has_table("friend_requests"):
        cur.execute("""
        CREATE TABLE friend_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            from_id INTEGER NOT NULL,
            to_id INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )""")
        print("создана: friend_requests (новая)")
        return

    c = cols("friend_requests")
    need = ("from_id" not in c) or ("to_id" not in c) or ("from_user_id" in c) or ("to_user_id" in c)
    if not need:
        print("ok: friend_requests")
        return

    cur.execute("ALTER TABLE friend_requests RENAME TO friend_requests_old")
    cur.execute("""
    CREATE TABLE friend_requests (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        from_id INTEGER NOT NULL,
        to_id INTEGER NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending',
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP
    )""")

    sel = con.cursor()
    sel.execute("SELECT * FROM friend_requests_old")
    names = [d[0] for d in sel.description]
    rows = sel.fetchall()

    to_ins = []
    for r in rows:
        row = dict(zip(names, r))
        from_id = row.get("from_id", row.get("from_user_id"))
        to_id   = row.get("to_id", row.get("to_user_id"))
        status  = row.get("status") or "pending"
        created = row.get("created_at") or dt.datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
        if not from_id or not to_id:
            continue
        to_ins.append((from_id, to_id, status, created))

    if to_ins:
        cur.executemany("INSERT INTO friend_requests (from_id,to_id,status,created_at) VALUES (?,?,?,?)", to_ins)

    cur.execute("DROP TABLE friend_requests_old")
    print(f"мигрирована: friend_requests ({len(to_ins)} строк)")

def touch_group_members():
    if not has_table("group_members"):
        cur.execute("""
        CREATE TABLE group_members (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            group_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            role TEXT NOT NULL DEFAULT 'member',
            approved INTEGER DEFAULT 0,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )""")
        print("создана: group_members (новая)")
        return
    c = cols("group_members")
    if "approved" not in c:
        cur.execute("ALTER TABLE group_members ADD COLUMN approved INTEGER DEFAULT 0")
        print("добавлен столбец group_members.approved")
    if "created_at" not in c:
        cur.execute("ALTER TABLE group_members ADD COLUMN created_at DATETIME DEFAULT CURRENT_TIMESTAMP")
        print("добавлен столбец group_members.created_at")

def touch_tasks():
    if not has_table("tasks"):
        return
    c = cols("tasks")
    if "owner_id" not in c:
        cur.execute("ALTER TABLE tasks ADD COLUMN owner_id INTEGER")
        print("добавлен столбец tasks.owner_id")

recreate_messages()
recreate_submissions()
recreate_friend_requests()
touch_group_members()
touch_tasks()

con.commit()
con.close()
print("OK: миграция завершена.")