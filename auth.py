import hashlib
import sqlite3
from functools import wraps
from flask import session, redirect, url_for, abort

def authenticate_user(username, password):
    password_hash = hashlib.sha256(password.encode()).hexdigest()
    conn = sqlite3.connect('deanery.db')
    cursor = conn.cursor()
    cursor.execute('SELECT id, full_name, role FROM users WHERE username=? AND password_hash=?', 
                   (username, password_hash))
    user = cursor.fetchone()
    conn.close()
    
    if user:
        return {
            'id': user[0],
            'full_name': user[1],
            'role': user[2]
        }
    return None

def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

def role_required(allowed_roles):
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if 'user_role' not in session:
                return redirect(url_for('login'))
            if session['user_role'] not in allowed_roles:
                abort(403)
            return f(*args, **kwargs)
        return decorated_function
    return decorator

def resource_access_required(resource, permission='read'):
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if 'user_id' not in session:
                return redirect(url_for('login'))
            from database import check_access
            if not check_access(session['user_id'], resource, permission):
                abort(403)
            return f(*args, **kwargs)
        return decorated_function
    return decorator