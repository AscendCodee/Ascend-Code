# migrate_fix.py — одноразовая авто-миграция недостающих колонок в tasks
from main import app, db  # импортирует твой Flask-приложение и сессию
from sqlalchemy import text

def ensure_sqlite_column(table: str, column: str, ddl: str):
    info = db.session.execute(text(f"PRAGMA table_info({table})")).mappings().all()
    if column not in {r['name'] for r in info}:
        db.session.execute(text(f"ALTER TABLE {table} ADD COLUMN {ddl}"))
        db.session.commit()
        print(f"[OK] {table}.{column} добавлен")
    else:
        print(f"[=] {table}.{column} уже есть")

if __name__ == "__main__":
    with app.app_context():
        # три новые колонки для «похожести кода»
        ensure_sqlite_column('tasks', 'solution_py',   'TEXT')
        ensure_sqlite_column('tasks', 'solution_cpp',  'TEXT')
        ensure_sqlite_column('tasks', 'solution_java', 'TEXT')
    print("Готово.")
