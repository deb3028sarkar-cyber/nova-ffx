import os, sqlite3, secrets
from functools import wraps
from flask import Flask, request, redirect, url_for, session, render_template, jsonify, flash

APP_SECRET = os.environ.get('APP_SECRET', 'change-this-before-deploying')
ADMIN_PASSWORD = os.environ.get('ADMIN_PASSWORD', '')
OWNER_TELEGRAM_ID = '7337423042'
CHANNEL_URL = 'https://t.me/+FkIP1xuSN944NTVl'
DB_PATH = os.environ.get('DB_PATH', 'nova_ffx.db')
app = Flask(__name__)
app.secret_key = APP_SECRET


def db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con


def init_db():
    with db() as con:
        con.execute('CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY AUTOINCREMENT, telegram_id TEXT UNIQUE NOT NULL, label TEXT DEFAULT "", active INTEGER DEFAULT 1)')
        con.execute('CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)')
        con.execute("INSERT OR IGNORE INTO settings(key,value) VALUES ('service_enabled','0')")
        con.execute("INSERT OR IGNORE INTO settings(key,value) VALUES ('maintenance_mode','0')")


def setting(key):
    with db() as con:
        row = con.execute('SELECT value FROM settings WHERE key=?', (key,)).fetchone()
        return row['value'] if row else '0'


def set_setting(key, value):
    with db() as con:
        con.execute('INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value', (key, str(value)))


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get('admin_ok'):
            return redirect(url_for('login'))
        return fn(*args, **kwargs)
    return wrapper


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        if not ADMIN_PASSWORD:
            flash('Server admin password is not configured. Set ADMIN_PASSWORD first.', 'error')
        elif secrets.compare_digest(request.form.get('password', ''), ADMIN_PASSWORD):
            session.clear(); session['admin_ok'] = True
            return redirect(url_for('dashboard'))
        else:
            flash('Incorrect password.', 'error')
    return render_template('login.html')


@app.post('/logout')
def logout():
    session.clear(); return redirect(url_for('login'))


@app.route('/')
@login_required
def dashboard():
    with db() as con:
        users = con.execute('SELECT * FROM users ORDER BY id DESC').fetchall()
    return render_template('dashboard.html', users=users,
        service_enabled=setting('service_enabled') == '1',
        maintenance=setting('maintenance_mode') == '1',
        owner_id=OWNER_TELEGRAM_ID, channel=CHANNEL_URL)


@app.post('/control/<name>')
@login_required
def control(name):
    if name not in ('service_enabled', 'maintenance_mode'):
        return ('Unknown control', 404)
    current = setting(name) == '1'
    set_setting(name, '0' if current else '1')
    flash(('Enabled' if not current else 'Disabled') + ' ' + name.replace('_', ' '), 'success')
    return redirect(url_for('dashboard'))


@app.post('/users/add')
@login_required
def add_user():
    telegram_id = request.form.get('telegram_id', '').strip()
    label = request.form.get('label', '').strip()[:80]
    if not telegram_id.isdigit():
        flash('Enter a numeric Telegram user ID.', 'error')
    else:
        try:
            with db() as con:
                con.execute('INSERT INTO users(telegram_id,label) VALUES(?,?)', (telegram_id, label))
            flash('User added.', 'success')
        except sqlite3.IntegrityError:
            flash('That Telegram ID already exists.', 'error')
    return redirect(url_for('dashboard'))


@app.post('/users/<int:user_id>/toggle')
@login_required
def toggle_user(user_id):
    with db() as con:
        con.execute('UPDATE users SET active=CASE active WHEN 1 THEN 0 ELSE 1 END WHERE id=?', (user_id,))
    return redirect(url_for('dashboard'))


@app.post('/users/<int:user_id>/delete')
@login_required
def delete_user(user_id):
    with db() as con: con.execute('DELETE FROM users WHERE id=?', (user_id,))
    return redirect(url_for('dashboard'))


@app.get('/api/status')
@login_required
def api_status():
    with db() as con: count = con.execute('SELECT COUNT(*) FROM users').fetchone()[0]
    return jsonify(service_enabled=setting('service_enabled') == '1', maintenance=setting('maintenance_mode') == '1', users=count)


# Initialize the database when imported by Gunicorn as well as when run directly.
init_db()

if __name__ == '__main__':
    if APP_SECRET == 'change-this-before-deploying' or not ADMIN_PASSWORD:
        print('WARNING: Set APP_SECRET and ADMIN_PASSWORD environment variables before public deployment.')
    app.run(host='0.0.0.0', port=int(os.environ.get('PORT', '5000')), debug=False)
