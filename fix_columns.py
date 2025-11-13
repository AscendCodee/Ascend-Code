# fix_columns.py — корректная одноразовая миграция для таблицы tasks
from main import app, db
from sqlalchemy import text

def table_cols(table: str):
    rows = db.session.execute(text(f"PRAGMA table_info({table})")).mappings().all()
    return [r["name"] for r in rows]

def ensure_col(table: str, col: str, type_sql: str):
    cols = set(table_cols(table))
    if col in cols:
        print(f"[=] {table}.{col} уже существует")
        return
    # ВАЖНО: здесь колонка указывается ИМЕНЕМ + ТИПОМ
    db.session.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {type_sql}"))
    db.session.commit()
    print(f"[OK] {table}.{col} добавлен ({type_sql})")

if __name__ == "__main__":
    with app.app_context():
        print("[i] Текущие колонки перед миграцией:", table_cols("tasks"))
        ensure_col("tasks", "solution_py",   "TEXT")
        ensure_col("tasks", "solution_cpp",  "TEXT")
        ensure_col("tasks", "solution_java", "TEXT")
        print("[i] Колонки после миграции:", table_cols("tasks"))
        print("Готово.")