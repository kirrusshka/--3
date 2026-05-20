from flask import Flask, render_template, request, redirect, url_for, session, abort, flash, jsonify
import sqlite3
import hashlib
import io
from database import init_db, check_access
from auth import authenticate_user, login_required, role_required, resource_access_required

app = Flask(__name__)
app.secret_key = 'secret_key_2025'

init_db()

@app.route('/')
def index():
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
    return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        user = authenticate_user(username, password)
        if user:
            session['user_id'] = user['id']
            session['user_name'] = user['full_name']
            session['user_role'] = user['role']
            return redirect(url_for('dashboard'))
        else:
            return render_template('login.html', error='Неверный логин или пароль')
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

@app.route('/dashboard')
@login_required
def dashboard():
    available = []
    role = session.get('user_role')
    
    if role == 'student':
        resources = ['exam_schedule', 'debts']
    elif role == 'teacher':
        resources = ['attendance', 'exam_schedule', 'debts']
    elif role in ['admin', 'dean']:
        resources = ['scholarship', 'attendance', 'exam_schedule', 'debts']
    else:
        resources = []
    
    for res in resources:
        if check_access(session['user_id'], res, 'read'):
            available.append(res)
    
    return render_template('dashboard.html', available=available, role=role)

# ========== ЛП 1: НАЧИСЛЕНИЕ СТИПЕНДИИ (ДЛЯ ADMIN И DEAN) ==========
@app.route('/scholarship')
@login_required
@resource_access_required('scholarship', 'read')
def scholarship():
    conn = sqlite3.connect('deanery.db')
    cursor = conn.cursor()
    cursor.execute('''
        SELECT s.id, s.full_name, g.name, s.student_card,
               ROUND(AVG(gr.grade), 2) as avg_grade
        FROM students s
        JOIN groups g ON s.group_id = g.id
        JOIN grades gr ON s.id = gr.student_id
        JOIN sessions sess ON gr.session_id = sess.id
        WHERE sess.is_current = 1
        GROUP BY s.id
        HAVING MIN(gr.grade) >= 4
    ''')
    students = cursor.fetchall()
    conn.close()
    return render_template('scholarship.html', students=students)

@app.route('/scholarship/export')
@login_required
@resource_access_required('scholarship', 'read')
def scholarship_export():
    conn = sqlite3.connect('deanery.db')
    cursor = conn.cursor()
    cursor.execute('''
        SELECT s.full_name, g.name, s.student_card,
               ROUND(AVG(gr.grade), 2) as avg_grade
        FROM students s
        JOIN groups g ON s.group_id = g.id
        JOIN grades gr ON s.id = gr.student_id
        JOIN sessions sess ON gr.session_id = sess.id
        WHERE sess.is_current = 1
        GROUP BY s.id
        HAVING MIN(gr.grade) >= 4
    ''')
    students = cursor.fetchall()
    conn.close()
    
    output = io.StringIO()
    output.write('\uFEFFФИО;Группа;Номер зачётки;Средний балл\n')
    for s in students:
        output.write(f'{s[0]};{s[1]};{s[2]};{s[3]}\n')
    
    response = app.response_class(
        output.getvalue().encode('utf-8-sig'),
        mimetype='text/csv',
        headers={'Content-Disposition': 'attachment;filename=scholarship.csv'}
    )
    return response

# ========== ЛП 2: ВЕДОМОСТЬ ПОСЕЩАЕМОСТИ (ДЛЯ ADMIN, DEAN, TEACHER) ==========
@app.route('/attendance', methods=['GET', 'POST'])
@login_required
@resource_access_required('attendance', 'read')
def attendance():
    conn = sqlite3.connect('deanery.db')
    cursor = conn.cursor()
    
    user_role = session.get('user_role')
    user_name = session.get('user_name')
    
    if request.method == 'POST':
        if check_access(session['user_id'], 'attendance', 'write'):
            discipline_id = request.form.get('discipline_id')
            session_id = request.form.get('session_id')
            date = request.form.get('date')
            
            for key, value in request.form.items():
                if key.startswith('attendance_'):
                    student_id = key.split('_')[1]
                    grade_key = f'grade_{student_id}'
                    grade = request.form.get(grade_key, '')
                    
                    cursor.execute('''
                        INSERT OR REPLACE INTO attendance_records 
                        (student_id, discipline_id, session_id, date, status, grade)
                        VALUES (?, ?, ?, ?, ?, ?)
                    ''', (student_id, discipline_id, session_id, date, value, grade if grade else None))
            
            conn.commit()
            flash('Ведомость успешно сохранена', 'success')
        conn.close()
        return redirect(url_for('attendance'))
    
    # GET: получаем списки для выбора
    cursor.execute('SELECT id, name FROM groups ORDER BY name')
    groups = cursor.fetchall()
    
    # Для преподавателя - только его дисциплины
    if user_role == 'teacher':
        cursor.execute('''
            SELECT d.id, d.name FROM disciplines d
            JOIN teacher_discipline td ON d.id = td.discipline_id
            JOIN teachers t ON td.teacher_id = t.id
            WHERE t.full_name = ?
            ORDER BY d.name
        ''', (user_name,))
    else:
        cursor.execute('SELECT id, name FROM disciplines ORDER BY name')
    disciplines = cursor.fetchall()
    
    cursor.execute('SELECT id, name FROM sessions WHERE is_current = 1')
    sessions = cursor.fetchall()
    
    selected_group = request.args.get('group_id')
    selected_discipline = request.args.get('discipline_id')
    selected_session = request.args.get('session_id', '1')
    
    students = []
    if selected_group and selected_discipline:
        cursor.execute('SELECT id, full_name FROM students WHERE group_id = ? ORDER BY full_name', (selected_group,))
        students = cursor.fetchall()
    
    conn.close()
    return render_template('attendance.html', 
                         groups=groups, 
                         disciplines=disciplines,
                         sessions=sessions,
                         students=students,
                         selected_group=selected_group,
                         selected_discipline=selected_discipline,
                         selected_session=selected_session)

# ========== ИСТОРИЯ ВЕДОМОСТЕЙ ==========
@app.route('/attendance_history')
@login_required
@resource_access_required('attendance', 'read')
def attendance_history():
    conn = sqlite3.connect('deanery.db')
    cursor = conn.cursor()
    
    date_filter = request.args.get('date_filter', '')
    discipline_filter = request.args.get('discipline_filter', '')
    
    query = '''
        SELECT ar.date, s.full_name, d.name, ar.status, ar.grade
        FROM attendance_records ar
        JOIN students s ON ar.student_id = s.id
        JOIN disciplines d ON ar.discipline_id = d.id
        WHERE 1=1
    '''
    params = []
    if date_filter:
        query += ' AND ar.date = ?'
        params.append(date_filter)
    if discipline_filter:
        query += ' AND d.id = ?'
        params.append(discipline_filter)
    query += ' ORDER BY ar.date DESC, s.full_name'
    
    cursor.execute(query, params)
    records = cursor.fetchall()
    
    cursor.execute('SELECT id, name FROM disciplines')
    disciplines = cursor.fetchall()
    conn.close()
    
    return render_template('attendance_history.html', records=records, disciplines=disciplines,
                         date_filter=date_filter, discipline_filter=discipline_filter)

# ========== ЛП 3: РАСПИСАНИЕ ЭКЗАМЕНОВ (ДЛЯ ВСЕХ) ==========
@app.route('/exam_schedule')
@login_required
@resource_access_required('exam_schedule', 'read')
def exam_schedule():
    conn = sqlite3.connect('deanery.db')
    cursor = conn.cursor()
    
    user_role = session.get('user_role')
    user_name = session.get('user_name')
    
    # Для преподавателя - только экзамены по его дисциплинам
    if user_role == 'teacher':
        cursor.execute('''
            SELECT d.name, es.exam_date, es.exam_time, es.room, es.teacher_name
            FROM exam_schedule es
            JOIN disciplines d ON es.discipline_id = d.id
            JOIN sessions sess ON es.session_id = sess.id
            JOIN teacher_discipline td ON d.id = td.discipline_id
            JOIN teachers t ON td.teacher_id = t.id
            WHERE sess.is_current = 1 AND t.full_name = ?
            ORDER BY es.exam_date
        ''', (user_name,))
    else:
        cursor.execute('''
            SELECT d.name, es.exam_date, es.exam_time, es.room, es.teacher_name
            FROM exam_schedule es
            JOIN disciplines d ON es.discipline_id = d.id
            JOIN sessions sess ON es.session_id = sess.id
            WHERE sess.is_current = 1
            ORDER BY es.exam_date
        ''')
    exams = cursor.fetchall()
    conn.close()
    return render_template('exam_schedule.html', exams=exams)

# ========== УПРАВЛЕНИЕ РАСПИСАНИЕМ (ДЛЯ ДЕКАНА И АДМИНА) ==========
@app.route('/exam_schedule/manage', methods=['GET', 'POST'])
@login_required
@role_required(['dean', 'admin'])
def exam_schedule_manage():
    conn = sqlite3.connect('deanery.db')
    cursor = conn.cursor()
    
    if request.method == 'POST':
        if 'delete' in request.form:
            cursor.execute('DELETE FROM exam_schedule WHERE id = ?', (request.form['delete'],))
            flash('Экзамен удалён', 'success')
        elif 'add' in request.form:
            cursor.execute('''
                INSERT INTO exam_schedule (discipline_id, session_id, exam_date, exam_time, room, teacher_name)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', (request.form['discipline_id'], request.form['session_id'], 
                  request.form['exam_date'], request.form['exam_time'],
                  request.form['room'], request.form['teacher_name']))
            flash('Экзамен добавлен', 'success')
        elif 'edit' in request.form:
            cursor.execute('''
                UPDATE exam_schedule 
                SET discipline_id=?, session_id=?, exam_date=?, exam_time=?, room=?, teacher_name=?
                WHERE id=?
            ''', (request.form['discipline_id'], request.form['session_id'],
                  request.form['exam_date'], request.form['exam_time'],
                  request.form['room'], request.form['teacher_name'], request.form['edit']))
            flash('Экзамен обновлён', 'success')
        conn.commit()
        return redirect(url_for('exam_schedule_manage'))
    
    cursor.execute('''
        SELECT es.id, d.name, sess.name, es.exam_date, es.exam_time, es.room, es.teacher_name,
               d.id as discipline_id, sess.id as session_id
        FROM exam_schedule es
        JOIN disciplines d ON es.discipline_id = d.id
        JOIN sessions sess ON es.session_id = sess.id
        ORDER BY es.exam_date
    ''')
    exams = cursor.fetchall()
    
    cursor.execute('SELECT id, name FROM disciplines ORDER BY name')
    disciplines = cursor.fetchall()
    cursor.execute('SELECT id, name FROM sessions ORDER BY start_date DESC')
    sessions = cursor.fetchall()
    
    conn.close()
    return render_template('exam_schedule_manage.html', exams=exams, disciplines=disciplines, sessions=sessions)

# ========== ЛП 4: АКАДЕМИЧЕСКИЕ ЗАДОЛЖЕННОСТИ ==========
@app.route('/debts')
@login_required
@resource_access_required('debts', 'read')
def debts():
    conn = sqlite3.connect('deanery.db')
    cursor = conn.cursor()
    
    user_role = session.get('user_role')
    user_name = session.get('user_name')
    
    # Для преподавателя - только задолженности по его дисциплинам
    if user_role == 'teacher':
        cursor.execute('''
            SELECT s.full_name, g.name, d.name,
                   CASE 
                       WHEN gr.grade < 3 THEN 'Экзамен (оценка ' || gr.grade || ')'
                       WHEN gr.credit = 'не сдано' THEN 'Зачёт'
                       ELSE ''
                   END as debt_type
            FROM students s
            JOIN groups g ON s.group_id = g.id
            JOIN grades gr ON s.id = gr.student_id
            JOIN disciplines d ON gr.discipline_id = d.id
            JOIN sessions sess ON gr.session_id = sess.id
            JOIN teacher_discipline td ON d.id = td.discipline_id
            JOIN teachers t ON td.teacher_id = t.id
            WHERE (gr.grade < 3 OR gr.credit = 'не сдано') AND sess.is_current = 1 AND t.full_name = ?
            ORDER BY g.name, s.full_name
        ''', (user_name,))
    else:
        cursor.execute('''
            SELECT s.full_name, g.name, d.name,
                   CASE 
                       WHEN gr.grade < 3 THEN 'Экзамен (оценка ' || gr.grade || ')'
                       WHEN gr.credit = 'не сдано' THEN 'Зачёт'
                       ELSE ''
                   END as debt_type
            FROM students s
            JOIN groups g ON s.group_id = g.id
            JOIN grades gr ON s.id = gr.student_id
            JOIN disciplines d ON gr.discipline_id = d.id
            JOIN sessions sess ON gr.session_id = sess.id
            WHERE (gr.grade < 3 OR gr.credit = 'не сдано') AND sess.is_current = 1
            ORDER BY g.name, s.full_name
        ''')
    debts_list = cursor.fetchall()
    conn.close()
    return render_template('debts.html', debts=debts_list, role=user_role)

# ========== СТУДЕНТ: АКАДЕМИЧЕСКИЕ ЗАДОЛЖЕННОСТИ (ТОЛЬКО СВОИ) ==========
@app.route('/student/debts')
@login_required
@resource_access_required('debts', 'read')
def student_debts():
    conn = sqlite3.connect('deanery.db')
    cursor = conn.cursor()
    
    student_name = session.get('user_name')
    
    cursor.execute('SELECT id FROM students WHERE full_name = ?', (student_name,))
    student = cursor.fetchone()
    
    debts_list = []
    if student:
        cursor.execute('''
            SELECT d.name,
                   CASE 
                       WHEN gr.grade < 3 THEN 'Экзамен (оценка ' || gr.grade || ')'
                       WHEN gr.credit = 'не сдано' THEN 'Зачёт не сдан'
                       ELSE ''
                   END as debt_type,
                   sess.name as session_name,
                   gr.grade,
                   gr.credit
            FROM grades gr
            JOIN disciplines d ON gr.discipline_id = d.id
            JOIN sessions sess ON gr.session_id = sess.id
            WHERE gr.student_id = ? AND (gr.grade < 3 OR gr.credit = 'не сдано')
            ORDER BY sess.name, d.name
        ''', (student[0],))
        debts_list = cursor.fetchall()
    
    conn.close()
    return render_template('student_debts.html', debts=debts_list)

# ========== УПРАВЛЕНИЕ ЗАДОЛЖЕННОСТЯМИ (ДЛЯ ДЕКАНА И АДМИНА) ==========
@app.route('/debts/manage')
@login_required
@role_required(['dean', 'admin'])
def debts_manage():
    conn = sqlite3.connect('deanery.db')
    cursor = conn.cursor()
    
    group_filter = request.args.get('group_filter', '')
    discipline_filter = request.args.get('discipline_filter', '')
    
    query = '''
        SELECT s.id, s.full_name, g.name, d.name, d.id as discipline_id,
               CASE 
                   WHEN gr.grade < 3 THEN 'Экзамен (оценка ' || gr.grade || ')'
                   WHEN gr.credit = 'не сдано' THEN 'Зачёт'
                   ELSE ''
               END as debt_type,
               sess.name as session_name,
               gr.id as grade_id
        FROM students s
        JOIN groups g ON s.group_id = g.id
        JOIN grades gr ON s.id = gr.student_id
        JOIN disciplines d ON gr.discipline_id = d.id
        JOIN sessions sess ON gr.session_id = sess.id
        WHERE (gr.grade < 3 OR gr.credit = 'не сдано') AND sess.is_current = 1
    '''
    params = []
    if group_filter:
        query += ' AND g.id = ?'
        params.append(group_filter)
    if discipline_filter:
        query += ' AND d.id = ?'
        params.append(discipline_filter)
    query += ' ORDER BY g.name, s.full_name'
    
    cursor.execute(query, params)
    debts_list = cursor.fetchall()
    
    cursor.execute('SELECT id, name FROM groups ORDER BY name')
    groups = cursor.fetchall()
    cursor.execute('SELECT id, name FROM disciplines ORDER BY name')
    disciplines = cursor.fetchall()
    
    conn.close()
    return render_template('debts_manage.html', debts=debts_list, groups=groups, 
                         disciplines=disciplines, group_filter=group_filter, discipline_filter=discipline_filter)

# ========== ФОРМИРОВАНИЕ СПИСКА НА ПЕРЕСДАЧУ ==========
@app.route('/debts/retake')
@login_required
@role_required(['dean', 'admin'])
def debts_retake():
    conn = sqlite3.connect('deanery.db')
    cursor = conn.cursor()
    
    group_filter = request.args.get('group_filter', '')
    discipline_filter = request.args.get('discipline_filter', '')
    
    query = '''
        SELECT s.full_name, g.name, d.name,
               CASE 
                   WHEN gr.grade < 3 THEN 'Экзамен (оценка ' || gr.grade || ')'
                   WHEN gr.credit = 'не сдано' THEN 'Зачёт'
               END as debt_type
        FROM students s
        JOIN groups g ON s.group_id = g.id
        JOIN grades gr ON s.id = gr.student_id
        JOIN disciplines d ON gr.discipline_id = d.id
        JOIN sessions sess ON gr.session_id = sess.id
        WHERE (gr.grade < 3 OR gr.credit = 'не сдано') AND sess.is_current = 1
    '''
    params = []
    if group_filter:
        query += ' AND g.id = ?'
        params.append(group_filter)
    if discipline_filter:
        query += ' AND d.id = ?'
        params.append(discipline_filter)
    query += ' ORDER BY g.name, s.full_name'
    
    cursor.execute(query, params)
    debts_list = cursor.fetchall()
    conn.close()
    
    output = io.StringIO()
    output.write('\uFEFFФИО;Группа;Дисциплина;Тип задолженности\n')
    for d in debts_list:
        output.write(f'{d[0]};{d[1]};{d[2]};{d[3]}\n')
    
    response = app.response_class(
        output.getvalue().encode('utf-8-sig'),
        mimetype='text/csv',
        headers={'Content-Disposition': 'attachment;filename=retake_list.csv'}
    )
    return response

# ========== ПАНЕЛЬ УПРАВЛЕНИЯ ДЕКАНА ==========
@app.route('/dean/dashboard')
@login_required
@role_required(['dean', 'admin'])
def dean_dashboard():
    conn = sqlite3.connect('deanery.db')
    cursor = conn.cursor()
    
    cursor.execute('SELECT COUNT(*) FROM students')
    students_count = cursor.fetchone()[0]
    cursor.execute('SELECT COUNT(*) FROM groups')
    groups_count = cursor.fetchone()[0]
    cursor.execute('SELECT COUNT(*) FROM disciplines')
    disciplines_count = cursor.fetchone()[0]
    cursor.execute('SELECT COUNT(*) FROM attendance_records')
    records_count = cursor.fetchone()[0]
    
    cursor.execute('''
        SELECT COUNT(DISTINCT s.id) FROM students s
        JOIN grades gr ON s.id = gr.student_id
        JOIN sessions sess ON gr.session_id = sess.id
        WHERE (gr.grade < 3 OR gr.credit = 'не сдано') AND sess.is_current = 1
    ''')
    debtors_count = cursor.fetchone()[0]
    
    cursor.execute('''
        SELECT COUNT(*) FROM grades gr
        JOIN sessions sess ON gr.session_id = sess.id
        WHERE (gr.grade >= 3 OR gr.credit = 'сдано') AND sess.is_current = 1
    ''')
    passed = cursor.fetchone()[0]
    cursor.execute('''
        SELECT COUNT(*) FROM grades gr
        JOIN sessions sess ON gr.session_id = sess.id
        WHERE sess.is_current = 1
    ''')
    total = cursor.fetchone()[0]
    success_rate = round(passed / total * 100, 2) if total > 0 else 0
    
    conn.close()
    return render_template('dean/dashboard.html', 
                         students_count=students_count,
                         groups_count=groups_count,
                         disciplines_count=disciplines_count,
                         records_count=records_count,
                         debtors_count=debtors_count,
                         success_rate=success_rate)

# ========== СТАТИСТИКА УСПЕВАЕМОСТИ ==========
@app.route('/reports/progress')
@login_required
@role_required(['admin', 'dean'])
def reports_progress():
    conn = sqlite3.connect('deanery.db')
    cursor = conn.cursor()
    
    cursor.execute('''
        SELECT g.name, ROUND(AVG(gr.grade), 2) as avg_grade
        FROM grades gr
        JOIN students s ON gr.student_id = s.id
        JOIN groups g ON s.group_id = g.id
        WHERE gr.grade IS NOT NULL
        GROUP BY g.id
        ORDER BY avg_grade DESC
    ''')
    groups_avg = cursor.fetchall()
    
    cursor.execute('''
        SELECT d.name, ROUND(AVG(gr.grade), 2) as avg_grade
        FROM grades gr
        JOIN disciplines d ON gr.discipline_id = d.id
        WHERE gr.grade IS NOT NULL
        GROUP BY d.id
        ORDER BY avg_grade DESC
    ''')
    disciplines_avg = cursor.fetchall()
    
    cursor.execute('SELECT COUNT(*) FROM grades WHERE grade < 3 OR credit = "не сдано"')
    debt_count = cursor.fetchone()[0]
    cursor.execute('SELECT COUNT(*) FROM grades')
    total_grades = cursor.fetchone()[0]
    debt_percent = round(debt_count / total_grades * 100, 2) if total_grades > 0 else 0
    
    conn.close()
    return render_template('reports/progress.html', 
                         groups_avg=groups_avg,
                         disciplines_avg=disciplines_avg,
                         debt_percent=debt_percent)

# ========== СТАТИСТИКА ПОСЕЩАЕМОСТИ ==========
@app.route('/reports/attendance_stats')
@login_required
@role_required(['admin', 'dean'])
def reports_attendance_stats():
    conn = sqlite3.connect('deanery.db')
    cursor = conn.cursor()
    
    group_id = request.args.get('group_id', '')
    
    if group_id:
        cursor.execute('''
            SELECT s.full_name,
                   SUM(CASE WHEN ar.status = 'Был' THEN 1 ELSE 0 END) as present,
                   COUNT(ar.id) as total,
                   ROUND(100.0 * SUM(CASE WHEN ar.status = 'Был' THEN 1 ELSE 0 END) / COUNT(ar.id), 2) as percent
            FROM attendance_records ar
            JOIN students s ON ar.student_id = s.id
            WHERE s.group_id = ?
            GROUP BY s.id
            ORDER BY percent DESC
        ''', (group_id,))
        stats = cursor.fetchall()
    else:
        cursor.execute('''
            SELECT g.name,
                   ROUND(100.0 * SUM(CASE WHEN ar.status = 'Был' THEN 1 ELSE 0 END) / COUNT(ar.id), 2) as percent
            FROM attendance_records ar
            JOIN students s ON ar.student_id = s.id
            JOIN groups g ON s.group_id = g.id
            GROUP BY g.id
            ORDER BY percent DESC
        ''')
        stats = cursor.fetchall()
    
    cursor.execute('SELECT id, name FROM groups')
    groups = cursor.fetchall()
    conn.close()
    
    return render_template('reports/attendance_stats.html', stats=stats, groups=groups, group_id=group_id)

# ========== АДМИНКА (ТОЛЬКО ДЛЯ ADMIN) ==========
@app.route('/admin')
@login_required
@role_required(['admin'])
def admin():
    conn = sqlite3.connect('deanery.db')
    cursor = conn.cursor()
    
    cursor.execute('SELECT COUNT(*) FROM students')
    students_count = cursor.fetchone()[0]
    cursor.execute('SELECT COUNT(*) FROM groups')
    groups_count = cursor.fetchone()[0]
    cursor.execute('SELECT COUNT(*) FROM disciplines')
    disciplines_count = cursor.fetchone()[0]
    cursor.execute('SELECT COUNT(*) FROM users')
    users_count = cursor.fetchone()[0]
    cursor.execute('SELECT COUNT(*) FROM attendance_records')
    records_count = cursor.fetchone()[0]
    
    conn.close()
    return render_template('admin/index.html', 
                         students_count=students_count,
                         groups_count=groups_count,
                         disciplines_count=disciplines_count,
                         users_count=users_count,
                         records_count=records_count)

@app.route('/admin/users', methods=['GET', 'POST'])
@login_required
@role_required(['admin'])
def admin_users():
    conn = sqlite3.connect('deanery.db')
    cursor = conn.cursor()
    
    if request.method == 'POST':
        if 'delete' in request.form:
            cursor.execute('DELETE FROM users WHERE id = ?', (request.form['delete'],))
            cursor.execute('DELETE FROM acl WHERE user_id = ?', (request.form['delete'],))
            flash('Пользователь удалён', 'success')
        elif 'add' in request.form:
            pwd_hash = hashlib.sha256(request.form['password'].encode()).hexdigest()
            cursor.execute('INSERT INTO users (username, password_hash, full_name, role) VALUES (?, ?, ?, ?)',
                         (request.form['username'], pwd_hash, request.form['full_name'], request.form['role']))
            user_id = cursor.lastrowid
            role = request.form['role']
            if role in ['admin', 'dean']:
                for res in ['scholarship', 'attendance', 'exam_schedule', 'debts']:
                    cursor.execute('INSERT INTO acl (user_id, resource, permission) VALUES (?, ?, ?)', (user_id, res, 'read'))
                    cursor.execute('INSERT INTO acl (user_id, resource, permission) VALUES (?, ?, ?)', (user_id, res, 'write'))
            elif role == 'teacher':
                cursor.execute('INSERT INTO acl (user_id, resource, permission) VALUES (?, ?, ?)', (user_id, 'attendance', 'read'))
                cursor.execute('INSERT INTO acl (user_id, resource, permission) VALUES (?, ?, ?)', (user_id, 'attendance', 'write'))
                cursor.execute('INSERT INTO acl (user_id, resource, permission) VALUES (?, ?, ?)', (user_id, 'exam_schedule', 'read'))
                cursor.execute('INSERT INTO acl (user_id, resource, permission) VALUES (?, ?, ?)', (user_id, 'debts', 'read'))
            elif role == 'student':
                cursor.execute('INSERT INTO acl (user_id, resource, permission) VALUES (?, ?, ?)', (user_id, 'exam_schedule', 'read'))
                cursor.execute('INSERT INTO acl (user_id, resource, permission) VALUES (?, ?, ?)', (user_id, 'debts', 'read'))
            flash('Пользователь добавлен', 'success')
        elif 'change_role' in request.form:
            cursor.execute('UPDATE users SET role = ? WHERE id = ?',
                         (request.form['new_role'], request.form['user_id']))
            cursor.execute('DELETE FROM acl WHERE user_id = ?', (request.form['user_id'],))
            role = request.form['new_role']
            if role in ['admin', 'dean']:
                for res in ['scholarship', 'attendance', 'exam_schedule', 'debts']:
                    cursor.execute('INSERT INTO acl (user_id, resource, permission) VALUES (?, ?, ?)', (request.form['user_id'], res, 'read'))
                    cursor.execute('INSERT INTO acl (user_id, resource, permission) VALUES (?, ?, ?)', (request.form['user_id'], res, 'write'))
            elif role == 'teacher':
                cursor.execute('INSERT INTO acl (user_id, resource, permission) VALUES (?, ?, ?)', (request.form['user_id'], 'attendance', 'read'))
                cursor.execute('INSERT INTO acl (user_id, resource, permission) VALUES (?, ?, ?)', (request.form['user_id'], 'attendance', 'write'))
                cursor.execute('INSERT INTO acl (user_id, resource, permission) VALUES (?, ?, ?)', (request.form['user_id'], 'exam_schedule', 'read'))
                cursor.execute('INSERT INTO acl (user_id, resource, permission) VALUES (?, ?, ?)', (request.form['user_id'], 'debts', 'read'))
            elif role == 'student':
                cursor.execute('INSERT INTO acl (user_id, resource, permission) VALUES (?, ?, ?)', (request.form['user_id'], 'exam_schedule', 'read'))
                cursor.execute('INSERT INTO acl (user_id, resource, permission) VALUES (?, ?, ?)', (request.form['user_id'], 'debts', 'read'))
            flash('Роль пользователя изменена', 'success')
        conn.commit()
        return redirect(url_for('admin_users'))
    
    cursor.execute('SELECT id, username, full_name, role FROM users ORDER BY username')
    users = cursor.fetchall()
    conn.close()
    return render_template('admin/users.html', users=users)

@app.route('/admin/students', methods=['GET', 'POST'])
@login_required
@role_required(['admin'])
def admin_students():
    conn = sqlite3.connect('deanery.db')
    cursor = conn.cursor()
    
    if request.method == 'POST':
        if 'delete' in request.form:
            cursor.execute('DELETE FROM students WHERE id = ?', (request.form['delete'],))
            flash('Студент удалён', 'success')
        elif 'add' in request.form:
            cursor.execute('INSERT INTO students (full_name, student_card, group_id) VALUES (?, ?, ?)',
                         (request.form['full_name'], request.form['student_card'], request.form['group_id'] or None))
            flash('Студент добавлен', 'success')
        elif 'edit' in request.form:
            cursor.execute('UPDATE students SET full_name=?, student_card=?, group_id=? WHERE id=?',
                         (request.form['full_name'], request.form['student_card'], request.form['group_id'] or None, request.form['edit']))
            flash('Студент обновлён', 'success')
        conn.commit()
        return redirect(url_for('admin_students'))
    
    cursor.execute('''
        SELECT s.id, s.full_name, s.student_card, g.name as group_name, s.group_id 
        FROM students s 
        LEFT JOIN groups g ON s.group_id = g.id 
        ORDER BY s.full_name
    ''')
    students = cursor.fetchall()
    cursor.execute('SELECT id, name FROM groups ORDER BY name')
    groups = cursor.fetchall()
    conn.close()
    return render_template('admin/students.html', students=students, groups=groups)

@app.route('/admin/groups', methods=['GET', 'POST'])
@login_required
@role_required(['admin'])
def admin_groups():
    conn = sqlite3.connect('deanery.db')
    cursor = conn.cursor()
    
    if request.method == 'POST':
        if 'delete' in request.form:
            cursor.execute('DELETE FROM groups WHERE id = ?', (request.form['delete'],))
            flash('Группа удалена', 'success')
        elif 'add' in request.form:
            cursor.execute('INSERT INTO groups (name, course) VALUES (?, ?)',
                         (request.form['name'], request.form['course']))
            flash('Группа добавлена', 'success')
        elif 'edit' in request.form:
            cursor.execute('UPDATE groups SET name=?, course=? WHERE id=?',
                         (request.form['name'], request.form['course'], request.form['edit']))
            flash('Группа обновлена', 'success')
        conn.commit()
        return redirect(url_for('admin_groups'))
    
    cursor.execute('SELECT id, name, course FROM groups ORDER BY name')
    groups = cursor.fetchall()
    conn.close()
    return render_template('admin/groups.html', groups=groups)

@app.route('/admin/disciplines', methods=['GET', 'POST'])
@login_required
@role_required(['admin'])
def admin_disciplines():
    conn = sqlite3.connect('deanery.db')
    cursor = conn.cursor()
    
    if request.method == 'POST':
        if 'delete' in request.form:
            cursor.execute('DELETE FROM disciplines WHERE id = ?', (request.form['delete'],))
            flash('Дисциплина удалена', 'success')
        elif 'add' in request.form:
            cursor.execute('INSERT INTO disciplines (name, hours) VALUES (?, ?)',
                         (request.form['name'], request.form['hours']))
            flash('Дисциплина добавлена', 'success')
        elif 'edit' in request.form:
            cursor.execute('UPDATE disciplines SET name=?, hours=? WHERE id=?',
                         (request.form['name'], request.form['hours'], request.form['edit']))
            flash('Дисциплина обновлена', 'success')
        conn.commit()
        return redirect(url_for('admin_disciplines'))
    
    cursor.execute('SELECT id, name, hours FROM disciplines ORDER BY name')
    disciplines = cursor.fetchall()
    conn.close()
    return render_template('admin/disciplines.html', disciplines=disciplines)

@app.route('/admin/grades', methods=['GET', 'POST'])
@login_required
@role_required(['admin'])
def admin_grades():
    conn = sqlite3.connect('deanery.db')
    cursor = conn.cursor()
    
    if request.method == 'POST':
        if 'delete' in request.form:
            cursor.execute('DELETE FROM grades WHERE id = ?', (request.form['delete'],))
            flash('Оценка удалена', 'success')
        elif 'add' in request.form:
            cursor.execute('INSERT INTO grades (student_id, discipline_id, session_id, grade, credit) VALUES (?, ?, ?, ?, ?)',
                         (request.form['student_id'], request.form['discipline_id'], request.form['session_id'], 
                          request.form['grade'] if request.form['grade'] else None, request.form['credit']))
            flash('Оценка добавлена', 'success')
        elif 'edit' in request.form:
            cursor.execute('UPDATE grades SET student_id=?, discipline_id=?, session_id=?, grade=?, credit=? WHERE id=?',
                         (request.form['student_id'], request.form['discipline_id'], request.form['session_id'],
                          request.form['grade'] if request.form['grade'] else None, request.form['credit'], request.form['edit']))
            flash('Оценка обновлена', 'success')
        conn.commit()
        return redirect(url_for('admin_grades'))
    
    cursor.execute('''
        SELECT g.id, s.full_name, d.name, sess.name, g.grade, g.credit, g.student_id, g.discipline_id, g.session_id
        FROM grades g
        JOIN students s ON g.student_id = s.id
        JOIN disciplines d ON g.discipline_id = d.id
        JOIN sessions sess ON g.session_id = sess.id
        ORDER BY s.full_name
    ''')
    grades = cursor.fetchall()
    
    cursor.execute('SELECT id, full_name FROM students ORDER BY full_name')
    students = cursor.fetchall()
    cursor.execute('SELECT id, name FROM disciplines ORDER BY name')
    disciplines = cursor.fetchall()
    cursor.execute('SELECT id, name FROM sessions ORDER BY name')
    sessions = cursor.fetchall()
    
    conn.close()
    return render_template('admin/grades.html', grades=grades, students=students, 
                         disciplines=disciplines, sessions=sessions)

@app.route('/admin/acl', methods=['GET', 'POST'])
@login_required
@role_required(['admin'])
def admin_acl():
    conn = sqlite3.connect('deanery.db')
    cursor = conn.cursor()
    
    if request.method == 'POST':
        if 'add_acl' in request.form:
            cursor.execute('INSERT INTO acl (user_id, resource, permission) VALUES (?, ?, ?)',
                         (request.form['user_id'], request.form['resource'], request.form['permission']))
            flash('Право добавлено', 'success')
        elif 'delete_acl' in request.form:
            cursor.execute('DELETE FROM acl WHERE id = ?', (request.form['delete_acl'],))
            flash('Право удалено', 'success')
        conn.commit()
        return redirect(url_for('admin_acl'))
    
    cursor.execute('''
        SELECT a.id, u.username, u.full_name, a.resource, a.permission
        FROM acl a
        JOIN users u ON a.user_id = u.id
        ORDER BY u.username, a.resource
    ''')
    acl_list = cursor.fetchall()
    
    cursor.execute('SELECT id, username, full_name, role FROM users ORDER BY username')
    users = cursor.fetchall()
    
    resources = ['scholarship', 'attendance', 'exam_schedule', 'debts']
    permissions = ['read', 'write']
    
    conn.close()
    return render_template('admin/acl.html', acl_list=acl_list, users=users,
                         resources=resources, permissions=permissions)

@app.route('/admin/sessions')
@login_required
@role_required(['admin'])
def admin_sessions():
    conn = sqlite3.connect('deanery.db')
    cursor = conn.cursor()
    cursor.execute('SELECT id, name, start_date, end_date, is_current FROM sessions ORDER BY start_date DESC')
    sessions = cursor.fetchall()
    conn.close()
    return render_template('admin/sessions.html', sessions=sessions)

@app.route('/admin/sessions/set_current/<int:session_id>')
@login_required
@role_required(['admin'])
def admin_sessions_set_current(session_id):
    conn = sqlite3.connect('deanery.db')
    cursor = conn.cursor()
    cursor.execute('UPDATE sessions SET is_current = 0')
    cursor.execute('UPDATE sessions SET is_current = 1 WHERE id = ?', (session_id,))
    conn.commit()
    conn.close()
    flash('Текущая сессия изменена', 'success')
    return redirect(url_for('admin_sessions'))

@app.route('/admin/sessions/add', methods=['POST'])
@login_required
@role_required(['admin'])
def admin_sessions_add():
    conn = sqlite3.connect('deanery.db')
    cursor = conn.cursor()
    cursor.execute('INSERT INTO sessions (name, start_date, end_date, is_current) VALUES (?, ?, ?, ?)',
                 (request.form['name'], request.form['start_date'], request.form['end_date'], 0))
    conn.commit()
    conn.close()
    flash('Сессия добавлена', 'success')
    return redirect(url_for('admin_sessions'))

@app.route('/admin/sessions/delete/<int:session_id>')
@login_required
@role_required(['admin'])
def admin_sessions_delete(session_id):
    conn = sqlite3.connect('deanery.db')
    cursor = conn.cursor()
    cursor.execute('DELETE FROM sessions WHERE id = ?', (session_id,))
    conn.commit()
    conn.close()
    flash('Сессия удалена', 'success')
    return redirect(url_for('admin_sessions'))

if __name__ == '__main__':
    app.run(debug=True, port=5000)