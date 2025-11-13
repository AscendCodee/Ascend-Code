# Ascend Code — учебная платформа: задачи, компиляция (Piston API),
# группы с чатом, друзья, лидерборд. Flask + SQLAlchemy + Flask-Login.
from __future__ import annotations

import os, json, random, datetime as dt, re
from difflib import SequenceMatcher
from typing import Optional

import requests
from flask import Flask, request, render_template, redirect, url_for, flash, jsonify, abort
from flask_sqlalchemy import SQLAlchemy
from flask_login import (
    LoginManager, login_user, logout_user, login_required, current_user, UserMixin
)
from werkzeug.security import generate_password_hash, check_password_hash
from sqlalchemy import text

app = Flask(__name__)
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'dev-secret-please-change')
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///app.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

# Внешний рантайм для запуска кода (если доступен)
PISTON_BASE = 'https://emkc.org/api/v2/piston'

THEME = {
    'brand': '#C6A545',
    'brandText': '#1c1c1c',
    'bg': '#0f1115',
    'card': '#141824',
    'muted': '#8f9bb3',
}

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'

# =======================
# Модели
# =======================
class User(db.Model, UserMixin):
    __tablename__ = 'users'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    is_admin = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=dt.datetime.utcnow)
    def set_password(self, raw): self.password_hash = generate_password_hash(raw)
    def check_password(self, raw): return check_password_hash(self.password_hash, raw)

class Task(db.Model):
    __tablename__ = 'tasks'
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    topic = db.Column(db.String(80), nullable=False)
    difficulty = db.Column(db.String(20), nullable=False)  # easy/medium/hard
    statement = db.Column(db.Text, nullable=False)
    input_fmt = db.Column(db.Text, default='')
    output_fmt = db.Column(db.Text, default='')
    samples_json = db.Column(db.Text, default='[]')  # [{"in":"..","out":".."}]

    # Эталонный код для «похожести»
    solution_py   = db.Column(db.Text, default='')
    solution_cpp  = db.Column(db.Text, default='')
    solution_java = db.Column(db.Text, default='')

    created_at = db.Column(db.DateTime, default=dt.datetime.utcnow)
    owner_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    owner = db.relationship('User')

class Submission(db.Model):
    __tablename__ = 'submissions'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    task_id = db.Column(db.Integer, db.ForeignKey('tasks.id'), nullable=False)
    lang = db.Column(db.String(20), nullable=False)  # python/cpp/java
    code = db.Column(db.Text, nullable=False)
    verdict = db.Column(db.String(50), default='Pending')  # OK/WA/RE/TLE
    stdout = db.Column(db.Text, default='')
    stderr = db.Column(db.Text, default='')
    time_ms = db.Column(db.Integer, default=0)
    created_at = db.Column(db.DateTime, default=dt.datetime.utcnow)
    user = db.relationship('User'); task = db.relationship('Task')

class Group(db.Model):
    __tablename__ = 'groups'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), unique=True, nullable=False)
    owner_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=dt.datetime.utcnow)
    owner = db.relationship('User')
    group_members = db.relationship('GroupMember', backref='group', lazy='select')

class GroupMember(db.Model):
    __tablename__ = 'group_members'
    id = db.Column(db.Integer, primary_key=True)
    group_id = db.Column(db.Integer, db.ForeignKey('groups.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    role = db.Column(db.String(20), default='member')  # owner/admin/member
    approved = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=dt.datetime.utcnow)
    user = db.relationship('User')

class FriendRequest(db.Model):
    __tablename__ = 'friend_requests'
    id = db.Column(db.Integer, primary_key=True)
    from_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    to_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    status = db.Column(db.String(20), default='pending')  # pending/accepted/declined
    created_at = db.Column(db.DateTime, default=dt.datetime.utcnow)
    from_user = db.relationship('User', foreign_keys=[from_id])
    to_user = db.relationship('User', foreign_keys=[to_id])

class Message(db.Model):
    __tablename__ = 'messages'
    id = db.Column(db.Integer, primary_key=True)
    group_id = db.Column(db.Integer, db.ForeignKey('groups.id'))
    from_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    to_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    text = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=dt.datetime.utcnow)

# =======================
# Вспомогательное
# =======================
@login_manager.user_loader
def load_user(user_id): return db.session.get(User, int(user_id))

@app.context_processor
def inject_globals(): return {'THEME': THEME, 'current_year': dt.datetime.now().year}

def ensure_sqlite_column(table: str, column: str, ddl: str):
    info = db.session.execute(text(f"PRAGMA table_info({table})")).mappings().all()
    if column not in {r['name'] for r in info}:
        db.session.execute(text(f"ALTER TABLE {table} ADD COLUMN {ddl}"))
        db.session.commit()

_RUNTIMES = None
def piston_runtimes():
    global _RUNTIMES
    if _RUNTIMES is None:
        r = requests.get(f"{PISTON_BASE}/runtimes", timeout=10)
        r.raise_for_status()
        _RUNTIMES = r.json()
    return _RUNTIMES

LANG_ALIASES = {'python':['python','py','python3'],'cpp':['cpp','c++','g++'],'java':['java']}
def pick_runtime(lang_key: str):
    for rt in piston_runtimes():
        if rt['language'] in LANG_ALIASES.get(lang_key, []):
            return {'language': rt['language'], 'version': rt['version']}
    for rt in piston_runtimes():
        if rt['language'].startswith(lang_key):
            return {'language': rt['language'], 'version': rt['version']}
    raise RuntimeError(f'Runtime not found for {lang_key}')

def run_code(lang_key: str, code: str, stdin: str='') -> dict:
    rt = pick_runtime(lang_key)
    payload = {
        'language': rt['language'], 'version': rt['version'],
        'files': [{'name': f'main.{lang_key}', 'content': code}],
        'stdin': stdin, 'args': [],
        'compile_timeout': 10000, 'run_timeout': 3000,
        'compile_memory_limit': -1, 'run_memory_limit': -1,
    }
    r = requests.post(f"{PISTON_BASE}/execute", json=payload, timeout=20)
    r.raise_for_status()
    return r.json()

# ---------- Fallback «похожесть» ----------
COMMENT_PATTERNS = {
    'python': [r'#.*?$'],
    'cpp'   : [r'//.*?$', r'/\*.*?\*/'],
    'java'  : [r'//.*?$', r'/\*.*?\*/'],
}
def _strip_comments(code: str, lang: str) -> str:
    flags = re.MULTILINE | re.DOTALL
    for pat in COMMENT_PATTERNS.get(lang, []):
        code = re.sub(pat, '', code, flags=flags)
    return code

def _normalize(code: str, lang: str) -> str:
    code = _strip_comments(code, lang)
    code = code.replace('\r', '\n')
    code = '\n'.join(line.strip() for line in code.splitlines() if line.strip())
    code = re.sub(r'\s+', ' ', code)
    code = re.sub(r'\s*([=+\-*/%<>!&|^:,;(){}])\s*', r'\1', code)
    return code.lower()

def similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b).ratio()

def analyze_common_mistakes(lang: str, code: str, samples: list[dict]) -> list[str]:
    tips = []
    low = code.lower()
    if lang.startswith('py'):
        if 'input(' in low and 'split' not in low and any(' ' in (s.get('in') or '') for s in samples):
            tips.append('В Python для входа вида "2 3" используйте: a,b = map(int, input().split())')
        if 'print(' not in low:
            tips.append('Нет вывода: добавьте print(...)')
    elif 'cpp' in lang or 'c++' in lang:
        if 'cin>>' not in low and any(' ' in (s.get('in') or '') for s in samples):
            tips.append('В C++ используйте cin >> a >> b; для ввода через пробел.')
        if 'cout<<' not in low:
            tips.append('Нет вывода: добавьте cout << ...;')
    elif 'java' in lang:
        if 'scanner' not in low and any(' ' in (s.get('in') or '') for s in samples):
            tips.append('В Java удобно читать через Scanner: Scanner sc = new Scanner(System.in);')
        if 'system.out.print' not in low:
            tips.append('Нет вывода: добавьте System.out.println(...)')
    return tips

# =======================
# Аутентификация
# =======================
@app.route('/register', methods=['GET','POST'])
def register():
    if request.method == 'POST':
        name = request.form['name'].strip()
        email = request.form['email'].strip().lower()
        pwd = request.form['password']
        if not name or not email or not pwd:
            flash('Заполните все поля', 'err')
        elif db.session.scalar(db.select(User).filter_by(email=email)):
            flash('Email уже используется', 'err')
        else:
            u = User(name=name, email=email); u.set_password(pwd)
            db.session.add(u); db.session.commit(); login_user(u)
            return redirect(url_for('dashboard'))
    return render_template('auth.html', mode='register', title='Регистрация')

@app.route('/login', methods=['GET','POST'])
def login():
    if request.method == 'POST':
        email = request.form['email'].strip().lower()
        pwd = request.form['password']
        u = db.session.scalar(db.select(User).filter_by(email=email))
        if not u or not u.check_password(pwd): flash('Неверный email или пароль', 'err')
        else:
            login_user(u)
            return redirect(request.args.get('next') or url_for('dashboard'))
    return render_template('auth.html', mode='login', title='Вход')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))

# =======================
# Дашборд
# =======================
@app.route('/')
def index():
    return redirect(url_for('dashboard')) if current_user.is_authenticated else redirect(url_for('login'))

@app.route('/dashboard')
@login_required
def dashboard():
    recent_tasks = db.session.execute(
        db.select(Task).order_by(Task.created_at.desc()).limit(8)
    ).scalars().all()
    my_groups = db.session.execute(
        db.select(Group).join(GroupMember, GroupMember.group_id==Group.id)
        .filter(GroupMember.user_id==current_user.id, GroupMember.approved==True)
    ).scalars().all()
    return render_template('dashboard.html', tasks=recent_tasks, groups=my_groups, title='Дашборд')

#ХЗ че это гпт сказал добавить
@app.route('/tasks/generator')
@login_required
def tasks_generator():
    # пока генератора нет — ведём на создание задачи
    return redirect(url_for('tasks_create'))
# =======================
# Задачи
# =======================
@app.route('/tasks')
@login_required
def tasks_list():
    topic = request.args.get('topic'); diff = request.args.get('difficulty')
    q = db.select(Task)
    if topic: q = q.filter(Task.topic==topic)
    if diff: q = q.filter(Task.difficulty==diff)
    tasks = db.session.execute(q.order_by(Task.created_at.desc())).scalars().all()
    return render_template('tasks.html', tasks=tasks, title='Задачи')

@app.route('/tasks/create', methods=['GET','POST'])
@login_required
def tasks_create():
    if request.method == 'POST':
        title = request.form['title'].strip()
        topic = request.form['topic'].strip() or 'misc'
        difficulty = request.form['difficulty']
        statement = request.form['statement']
        input_fmt = request.form.get('input_fmt','')
        output_fmt = request.form.get('output_fmt','')

        # Эталонный код (для «похожести»)
        sol_py   = request.form.get('solution_py','')
        sol_cpp  = request.form.get('solution_cpp','')
        sol_java = request.form.get('solution_java','')

        samples_raw = request.form.get('samples','').strip()
        samples=[]
        if samples_raw:
            try:
                samples = json.loads(samples_raw)
            except:
                for line in samples_raw.splitlines():
                    if '|' in line:
                        a,b = line.split('|',1); samples.append({'in':a.strip(),'out':b.strip()})

        t = Task(
            title=title, topic=topic, difficulty=difficulty,
            statement=statement, input_fmt=input_fmt, output_fmt=output_fmt,
            samples_json=json.dumps(samples, ensure_ascii=False),
            solution_py=sol_py, solution_cpp=sol_cpp, solution_java=sol_java,
            owner_id=current_user.id
        )
        db.session.add(t); db.session.commit()
        return redirect(url_for('task_view', task_id=t.id))
    return render_template('task_create.html', title='Новая задача')

@app.route('/task/<int:task_id>')
@login_required
def task_view(task_id):
    t = db.session.get(Task, task_id) or abort(404)
    samples = json.loads(t.samples_json or '[]')
    return render_template('task_view.html', task=t, samples=samples, title=t.title)

@app.route('/task/<int:task_id>/submit', methods=['POST'])
@login_required
def task_submit(task_id):
    t = db.session.get(Task, task_id) or abort(404)
    lang = request.form['lang'].strip().lower()
    code = request.form['code']
    samples = json.loads(t.samples_json or '[]')

    verdict = 'OK'
    all_stdout, all_stderr = [], []
    start = dt.datetime.now()

    # 1) Основная попытка — через Piston
    piston_ok = False
    try:
        for s in (samples or [{'in':'','out':''}]):
            result = run_code(lang, code, stdin=(s.get('in') or ''))
            run = result.get('run', {})
            out = (run.get('stdout') or '').strip()
            err = (run.get('stderr') or '').strip()
            all_stdout.append(out)
            if err:
                all_stderr.append(err)
                verdict = 'RE'
                piston_ok = False
                break
            expected = (s.get('out') or '').strip()
            if expected and out != expected:
                verdict = 'WA'
                piston_ok = False
                break
        else:
            piston_ok = True
    except Exception as e:
        all_stderr.append(f'ENGINE: {e}')
        verdict = 'RE'
        piston_ok = False

    # 2) Fallback — сравнение с эталоном, если рантайм не помог
    hint_msgs = []
    accepted_by_template = False
    if not piston_ok:
        ref_map = {
            'python': t.solution_py or '',
            'py'    : t.solution_py or '',
            'cpp'   : t.solution_cpp or '',
            'c++'   : t.solution_cpp or '',
            'java'  : t.solution_java or '',
        }
        ref_code = ref_map.get(lang, '').strip()
        if ref_code:
            lang_norm = 'python' if lang.startswith('py') else ('cpp' if ('cpp' in lang or 'c++' in lang) else 'java')
            norm_user = _normalize(code, lang_norm)
            norm_ref  = _normalize(ref_code, lang_norm)
            score = similarity(norm_user, norm_ref)

            if score >= 0.82:
                verdict = 'OK'
                accepted_by_template = True
                hint_msgs.append(f'Принято по шаблону (похожесть {score:.0%}). Молодец!')
            elif score >= 0.72:
                verdict = 'WA'
                hint_msgs.append(f'Почти! Похожесть {score:.0%}. Проверь формат ввода/вывода и крайние случаи.')
            else:
                verdict = 'WA'
                hint_msgs.append(f'Похожесть низкая ({score:.0%}). Упростите решение и следуйте условию.')

        hint_msgs += analyze_common_mistakes(lang, code, samples)

    time_ms = int((dt.datetime.now()-start).total_seconds()*1000)

    sub = Submission(
        user_id=current_user.id, task_id=t.id, lang=lang, code=code,
        verdict=verdict, stdout='\n\n'.join(all_stdout + hint_msgs), stderr='\n\n'.join(all_stderr),
        time_ms=time_ms
    )
    db.session.add(sub); db.session.commit()

    if verdict == 'OK':
        flash('✅ Принято! ' + ('(по шаблону)' if accepted_by_template and not piston_ok else ''), 'info')
    else:
        flash('❌ Неверно. ' + (hint_msgs[0] if hint_msgs else 'Попробуй ещё раз.'), 'err')

    return redirect(url_for('task_view', task_id=t.id))

# =======================
# Группы и чат
# =======================
@app.route('/groups')
@login_required
def groups_list():
    groups = db.session.execute(db.select(Group).order_by(Group.created_at.desc())).scalars().all()
    return render_template('groups.html', groups=groups, title='Группы')

@app.route('/groups/create', methods=['GET','POST'])
@login_required
def groups_create():
    if request.method=='POST':
        name = request.form['name'].strip()
        if not name: flash('Введите название', 'err')
        elif db.session.scalar(db.select(Group).filter_by(name=name)): flash('Такая группа уже есть', 'err')
        else:
            g = Group(name=name, owner_id=current_user.id); db.session.add(g); db.session.commit()
            db.session.add(GroupMember(group_id=g.id, user_id=current_user.id, role='owner', approved=True)); db.session.commit()
            return redirect(url_for('group_view', group_id=g.id))
    return render_template('group_create.html', title='Новая группа')

@app.route('/group/<int:group_id>')
@login_required
def group_view(group_id):
    g = db.session.get(Group, group_id) or abort(404)
    membership = db.session.scalar(db.select(GroupMember).filter_by(group_id=g.id, user_id=current_user.id))
    members = db.session.execute(db.select(GroupMember).filter_by(group_id=g.id, approved=True)).scalars().all()
    tasks = db.session.execute(db.select(Task).order_by(Task.created_at.desc()).limit(50)).scalars().all()
    msgs = db.session.execute(db.select(Message).filter_by(group_id=g.id).order_by(Message.created_at.asc())).scalars().all()
    return render_template('group_view.html', g=g, membership=membership, members=members, tasks=tasks, msgs=msgs, title=g.name)

@app.route('/group/<int:group_id>/join', methods=['POST'])
@login_required
def group_join(group_id):
    g = db.session.get(Group, group_id) or abort(404)
    if db.session.scalar(db.select(GroupMember).filter_by(group_id=g.id, user_id=current_user.id)):
        flash('Заявка уже есть или вы участник', 'info')
    else:
        db.session.add(GroupMember(group_id=g.id, user_id=current_user.id, role='member', approved=False)); db.session.commit()
        flash('Заявка отправлена. Ждите одобрения владельца.', 'info')
    return redirect(url_for('group_view', group_id=g.id))

@app.route('/group/<int:group_id>/approve/<int:member_id>', methods=['POST'])
@login_required
def group_approve(group_id, member_id):
    g = db.session.get(Group, group_id) or abort(404)
    owner = db.session.scalar(db.select(GroupMember).filter_by(group_id=g.id, user_id=current_user.id, role='owner'))
    if not owner: abort(403)
    m = db.session.get(GroupMember, member_id) or abort(404); m.approved=True; db.session.commit()
    return redirect(url_for('group_view', group_id=g.id))

@app.route('/group/<int:group_id>/message', methods=['POST'])
@login_required
def group_message(group_id):
    g = db.session.get(Group, group_id) or abort(404)
    if not db.session.scalar(db.select(GroupMember).filter_by(group_id=g.id, user_id=current_user.id, approved=True)): abort(403)
    text_msg = request.form['text'].strip()
    if text_msg: db.session.add(Message(group_id=g.id, from_id=current_user.id, text=text_msg)); db.session.commit()
    return redirect(url_for('group_view', group_id=g.id))

# =======================
# Друзья
# =======================
@app.route('/friends')
@login_required
def friends_page():
    users = db.session.execute(db.select(User).filter(User.id != current_user.id)).scalars().all()
    incoming = db.session.execute(db.select(FriendRequest).filter_by(to_id=current_user.id, status='pending')).scalars().all()
    outgoing = db.session.execute(db.select(FriendRequest).filter_by(from_id=current_user.id, status='pending')).scalars().all()
    accepted = db.session.execute(db.select(FriendRequest).filter(
        ((FriendRequest.from_id==current_user.id)|(FriendRequest.to_id==current_user.id)) & (FriendRequest.status=='accepted')
    )).scalars().all()
    return render_template('friends.html', users=users, incoming=incoming, outgoing=outgoing, accepted=accepted, title='Друзья')

@app.route('/friends/request/<int:user_id>', methods=['POST'])
@login_required
def friends_request(user_id):
    if user_id == current_user.id: abort(400)
    exists = db.session.scalar(db.select(FriendRequest).filter(
        ((FriendRequest.from_id==current_user.id) & (FriendRequest.to_id==user_id)) |
        ((FriendRequest.from_id==user_id) & (FriendRequest.to_id==current_user.id))
    ))
    if exists: flash('Заявка уже существует', 'info')
    else:
        db.session.add(FriendRequest(from_id=current_user.id, to_id=user_id)); db.session.commit()
        flash('Заявка отправлена', 'info')
    return redirect(url_for('friends_page'))

@app.route('/friends/accept/<int:req_id>', methods=['POST'])
@login_required
def friends_accept(req_id):
    fr = db.session.get(FriendRequest, req_id) or abort(404)
    if fr.to_id != current_user.id: abort(403)
    fr.status='accepted'; db.session.commit()
    return redirect(url_for('friends_page'))

@app.route('/friends/decline/<int:req_id>', methods=['POST'])
@login_required
def friends_decline(req_id):
    fr = db.session.get(FriendRequest, req_id) or abort(404)
    if fr.to_id != current_user.id: abort(403)
    fr.status='declined'; db.session.commit()
    return redirect(url_for('friends_page'))

# =======================
# Лидерборд и профиль
# =======================
@app.route('/leaderboard')
@login_required
def leaderboard():
    rows = db.session.execute(text("""
        SELECT u.id, u.name,
               COUNT(CASE WHEN s.verdict='OK' THEN 1 END) AS ok_count,
               COUNT(*) as total
        FROM users u LEFT JOIN submissions s ON s.user_id=u.id
        GROUP BY u.id, u.name
        ORDER BY ok_count DESC, total DESC
        LIMIT 50
    """)).mappings().all()
    return render_template('leaderboard.html', rows=rows, title='Лидерборд')

@app.route('/profile/<int:user_id>')
@login_required
def profile(user_id):
    u = db.session.get(User, user_id) or abort(404)
    my = (u.id == current_user.id)
    subs = db.session.execute(
        db.select(Submission).filter_by(user_id=u.id).order_by(Submission.created_at.desc()).limit(20)
    ).scalars().all()
    return render_template('profile.html', u=u, my=my, subs=subs, title=f'Профиль {u.name}')

# =======================
# Служебное API
# =======================
@app.route('/api/runtimes')
@login_required
def api_runtimes(): return jsonify(piston_runtimes())

# =======================
# Загрузка демо-данных
# =======================
def generate_task_pool(topic: str, difficulty: str):
    return [
        {'title':'Сумма двух чисел','statement':'Даны два целых a и b. Выведите их сумму.','input':'Два целых a и b','output':'Одно целое — a+b','samples':[{'in':'2 3','out':'5'},{'in':'-5 10','out':'5'}]},
        {'title':'Чётность числа','statement':'По данному n выведите YES, если n чётное, иначе NO.','input':'Одно целое n','output':'YES или NO','samples':[{'in':'8','out':'YES'},{'in':'7','out':'NO'}]},
        {'title':'Максимум из трёх','statement':'Даны три числа. Выведите наибольшее из них.','input':'Три целых','output':'Одно целое — максимум','samples':[{'in':'1 2 3','out':'3'},{'in':'9 0 5','out':'9'}]},
        {'title':'Реверс строки','statement':'Дана строка s. Выведите её в обратном порядке.','input':'Строка s','output':'Перевёрнутая строка','samples':[{'in':'abc','out':'cba'},{'in':'kazak','out':'kazak'}]},
        {'title':'Fibonacci N','statement':'Выведите n-е число Фибоначчи (F0=0,F1=1).','input':'Одно целое n (0<=n<=40)','output':'Fn','samples':[{'in':'7','out':'13'},{'in':'0','out':'0'}]},
        {'title':'НОД','statement':'Даны два числа. Выведите их наибольший общий делитель.','input':'Два целых a,b','output':'gcd(a,b)','samples':[{'in':'12 18','out':'6'},{'in':'17 31','out':'1'}]},
    ]

def bootstrap():
    with app.app_context():
        db.create_all()
        # мягкие патчи БД
        for col, ddl in [('approved','INTEGER DEFAULT 0'), ('created_at','DATETIME')]:
            try: ensure_sqlite_column('group_members', col, ddl)
            except: pass
        # новые поля для эталонного кода
        try: ensure_sqlite_column('tasks', 'solution_py', 'TEXT')
        except: pass
        try: ensure_sqlite_column('tasks', 'solution_cpp', 'TEXT')
        except: pass
        try: ensure_sqlite_column('tasks', 'solution_java', 'TEXT')
        except: pass

        # пользователи
        admin = db.session.scalar(db.select(User).filter_by(email='admin@example.com'))
        if not admin:
            admin = User(name='Admin', email='admin@example.com', is_admin=True); admin.set_password('admin123')
            db.session.add(admin); db.session.commit()
        demo = db.session.scalar(db.select(User).filter_by(email='student@example.com'))
        if not demo:
            demo = User(name='Student', email='student@example.com'); demo.set_password('student123')
            db.session.add(demo); db.session.commit()

        # задачи
        if not db.session.scalar(db.select(Task.id)):
            for spec in generate_task_pool('intro','easy'):
                t = Task(title=spec['title'], topic='intro', difficulty='easy',
                         statement=spec['statement'], input_fmt=spec['input'], output_fmt=spec['output'],
                         samples_json=json.dumps(spec['samples'], ensure_ascii=False),
                         # эталон только для первой (пример)
                         solution_py="a,b=map(int,input().split());print(a+b)" if spec['title']=='Сумма двух чисел' else "",
                         solution_cpp="#include <bits/stdc++.h>\nusing namespace std;int main(){ios::sync_with_stdio(false);cin.tie(nullptr);int a,b; if(!(cin>>a>>b)) return 0; cout<<a+b;}" if spec['title']=='Сумма двух чисел' else "",
                         solution_java="import java.util.*;public class Main{public static void main(String[]a){Scanner sc=new Scanner(System.in);int x=sc.nextInt(),y=sc.nextInt();System.out.println(x+y);}}" if spec['title']=='Сумма двух чисел' else "",
                         owner_id=admin.id)
                db.session.add(t)
            db.session.commit()

        # пример группы
        g = db.session.scalar(db.select(Group).filter_by(name='Олимп-9А'))
        if not g:
            g = Group(name='Олимп-9А', owner_id=admin.id); db.session.add(g); db.session.commit()
            db.session.add(GroupMember(group_id=g.id, user_id=admin.id, role='owner', approved=True)); db.session.commit()

# =======================
# Запуск
# =======================
if __name__ == '__main__':
    bootstrap()
    port = int(os.environ.get('PORT', '5000'))  # хочешь 7777: PORT=7777 python3 main.py
    app.run(debug=True, port=port)
