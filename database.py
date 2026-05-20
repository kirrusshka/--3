import sqlite3
import hashlib
import os

DB_NAME = 'deanery.db'

def init_db():
    if os.path.exists(DB_NAME):
        return
    
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    
    # ========== ТАБЛИЦЫ ==========
    
    cursor.execute('''
        CREATE TABLE users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            full_name TEXT NOT NULL,
            role TEXT NOT NULL
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE acl (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            resource TEXT NOT NULL,
            permission TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE groups (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL,
            course INTEGER DEFAULT 1
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE students (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL,
            student_card TEXT UNIQUE,
            group_id INTEGER,
            is_active BOOLEAN DEFAULT 1,
            FOREIGN KEY (group_id) REFERENCES groups(id)
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE disciplines (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL,
            hours INTEGER DEFAULT 72
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            start_date TEXT NOT NULL,
            end_date TEXT NOT NULL,
            is_current BOOLEAN DEFAULT 0
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE grades (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER,
            discipline_id INTEGER,
            session_id INTEGER,
            grade INTEGER,
            credit TEXT,
            date_recorded TEXT DEFAULT CURRENT_DATE,
            FOREIGN KEY (student_id) REFERENCES students(id),
            FOREIGN KEY (discipline_id) REFERENCES disciplines(id),
            FOREIGN KEY (session_id) REFERENCES sessions(id),
            UNIQUE(student_id, discipline_id, session_id)
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE exam_schedule (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            discipline_id INTEGER,
            session_id INTEGER,
            exam_date TEXT,
            exam_time TEXT,
            room TEXT,
            teacher_name TEXT,
            FOREIGN KEY (discipline_id) REFERENCES disciplines(id),
            FOREIGN KEY (session_id) REFERENCES sessions(id)
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE attendance_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER,
            discipline_id INTEGER,
            session_id INTEGER,
            date TEXT NOT NULL,
            status TEXT DEFAULT 'Был',
            grade INTEGER,
            FOREIGN KEY (student_id) REFERENCES students(id),
            FOREIGN KEY (discipline_id) REFERENCES disciplines(id),
            FOREIGN KEY (session_id) REFERENCES sessions(id)
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE teachers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL,
            department TEXT
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE teacher_discipline (
            teacher_id INTEGER,
            discipline_id INTEGER,
            FOREIGN KEY (teacher_id) REFERENCES teachers(id),
            FOREIGN KEY (discipline_id) REFERENCES disciplines(id),
            UNIQUE(teacher_id, discipline_id)
        )
    ''')
    
    # ========== ТЕСТОВЫЕ ДАННЫЕ ==========
    
    # 1. Пользователи (пароль 123)
    users_data = [
        ('admin', '123', 'Администратор', 'admin'),
        ('dean', '123', 'Декан Иванов И.И.', 'dean'),
        ('teacher', '123', 'Петрова М.А.', 'teacher'),
        ('student', '123', 'Сидоров Алексей Владимирович', 'student'),
    ]
    for username, pwd, name, role in users_data:
        pwd_hash = hashlib.sha256(pwd.encode()).hexdigest()
        cursor.execute('INSERT INTO users (username, password_hash, full_name, role) VALUES (?, ?, ?, ?)',
                       (username, pwd_hash, name, role))
    
    # 2. ACL права
    cursor.execute('SELECT id, role FROM users')
    for uid, role in cursor.fetchall():
        if role in ['admin', 'dean']:
            for res in ['scholarship', 'attendance', 'exam_schedule', 'debts']:
                cursor.execute('INSERT INTO acl (user_id, resource, permission) VALUES (?, ?, ?)', (uid, res, 'read'))
                cursor.execute('INSERT INTO acl (user_id, resource, permission) VALUES (?, ?, ?)', (uid, res, 'write'))
        elif role == 'teacher':
            cursor.execute('INSERT INTO acl (user_id, resource, permission) VALUES (?, ?, ?)', (uid, 'attendance', 'read'))
            cursor.execute('INSERT INTO acl (user_id, resource, permission) VALUES (?, ?, ?)', (uid, 'attendance', 'write'))
            cursor.execute('INSERT INTO acl (user_id, resource, permission) VALUES (?, ?, ?)', (uid, 'exam_schedule', 'read'))
            cursor.execute('INSERT INTO acl (user_id, resource, permission) VALUES (?, ?, ?)', (uid, 'debts', 'read'))
        elif role == 'student':
            cursor.execute('INSERT INTO acl (user_id, resource, permission) VALUES (?, ?, ?)', (uid, 'exam_schedule', 'read'))
            cursor.execute('INSERT INTO acl (user_id, resource, permission) VALUES (?, ?, ?)', (uid, 'debts', 'read'))
    
    # 3. Группы
    groups_data = [
        ('ИДБ-23-12', 3),
        ('ИДБ-23-13', 3),
        ('ИДБ-24-11', 2),
    ]
    for name, course in groups_data:
        cursor.execute('INSERT INTO groups (name, course) VALUES (?, ?)', (name, course))
    
    # 4. Студенты
    students_data = [
        ('Марков Георгий Павлович', '100001', 1),
        ('Наумов Александр Олегович', '100002', 1),
        ('Хан Кирилл Александрович', '100003', 2),
        ('Беликов Роман Сергеевич', '100004', 2),
        ('Иванова Анна Сергеевна', '100005', 3),
        ('Петров Дмитрий Алексеевич', '100006', 3),
        ('Сидоров Алексей Владимирович', '100007', 1),
        ('Козлова Екатерина Дмитриевна', '100008', 2),
    ]
    for name, card, gid in students_data:
        cursor.execute('INSERT INTO students (full_name, student_card, group_id) VALUES (?, ?, ?)', (name, card, gid))
    
    # 5. Дисциплины
    disciplines_data = [
        ('Базы данных', 72),
        ('Программирование', 108),
        ('Информационные системы', 72),
        ('Web-технологии', 54),
        ('Операционные системы', 72),
    ]
    for name, hours in disciplines_data:
        cursor.execute('INSERT INTO disciplines (name, hours) VALUES (?, ?)', (name, hours))
    
    # 6. Преподаватели
    teachers_data = [
        ('Петрова М.А.', 'Кафедра информационных систем'),
        ('Смирнов В.Н.', 'Кафедра информационных систем'),
        ('Иванова Е.А.', 'Кафедра информационных технологий'),
        ('Кузнецов А.И.', 'Кафедра вычислительной техники'),
    ]
    for name, dept in teachers_data:
        cursor.execute('INSERT INTO teachers (full_name, department) VALUES (?, ?)', (name, dept))
    
    # 7. Связь преподавателей с дисциплинами
    cursor.execute('INSERT INTO teacher_discipline (teacher_id, discipline_id) VALUES (1, 1)')  # Петрова - Базы данных
    cursor.execute('INSERT INTO teacher_discipline (teacher_id, discipline_id) VALUES (1, 2)')  # Петрова - Программирование
    cursor.execute('INSERT INTO teacher_discipline (teacher_id, discipline_id) VALUES (2, 3)')  # Смирнов - Информационные системы
    cursor.execute('INSERT INTO teacher_discipline (teacher_id, discipline_id) VALUES (3, 4)')  # Иванова - Web-технологии
    cursor.execute('INSERT INTO teacher_discipline (teacher_id, discipline_id) VALUES (4, 5)')  # Кузнецов - Операционные системы
    
    # 8. Сессии
    cursor.execute('INSERT INTO sessions (id, name, start_date, end_date, is_current) VALUES (1, "Зимняя сессия 2025", "2025-01-10", "2025-01-30", 1)')
    cursor.execute('INSERT INTO sessions (id, name, start_date, end_date, is_current) VALUES (2, "Летняя сессия 2025", "2025-06-05", "2025-06-25", 0)')
    
    # 9. Оценки
    # Марков Георгий (студент 1)
    cursor.execute('INSERT INTO grades (student_id, discipline_id, session_id, grade, credit) VALUES (1, 1, 1, 5, "сдано")')
    cursor.execute('INSERT INTO grades (student_id, discipline_id, session_id, grade, credit) VALUES (1, 2, 1, 4, "сдано")')
    cursor.execute('INSERT INTO grades (student_id, discipline_id, session_id, grade, credit) VALUES (1, 3, 1, 5, "сдано")')
    
    # Наумов Александр (студент 2)
    cursor.execute('INSERT INTO grades (student_id, discipline_id, session_id, grade, credit) VALUES (2, 1, 1, 5, "сдано")')
    cursor.execute('INSERT INTO grades (student_id, discipline_id, session_id, grade, credit) VALUES (2, 2, 1, 5, "сдано")')
    cursor.execute('INSERT INTO grades (student_id, discipline_id, session_id, grade, credit) VALUES (2, 3, 1, 5, "сдано")')
    
    # Хан Кирилл (студент 3)
    cursor.execute('INSERT INTO grades (student_id, discipline_id, session_id, grade, credit) VALUES (3, 1, 1, 4, "сдано")')
    cursor.execute('INSERT INTO grades (student_id, discipline_id, session_id, grade, credit) VALUES (3, 2, 1, 3, "сдано")')
    cursor.execute('INSERT INTO grades (student_id, discipline_id, session_id, grade, credit) VALUES (3, 3, 1, 4, "сдано")')
    
    # Беликов Роман (студент 4) - есть задолженность
    cursor.execute('INSERT INTO grades (student_id, discipline_id, session_id, grade, credit) VALUES (4, 1, 1, 2, "не сдано")')
    cursor.execute('INSERT INTO grades (student_id, discipline_id, session_id, grade, credit) VALUES (4, 2, 1, 3, "сдано")')
    cursor.execute('INSERT INTO grades (student_id, discipline_id, session_id, grade, credit) VALUES (4, 3, 1, 3, "сдано")')
    
    # Иванова Анна (студент 5)
    cursor.execute('INSERT INTO grades (student_id, discipline_id, session_id, grade, credit) VALUES (5, 1, 1, 5, "сдано")')
    cursor.execute('INSERT INTO grades (student_id, discipline_id, session_id, grade, credit) VALUES (5, 2, 1, 4, "сдано")')
    cursor.execute('INSERT INTO grades (student_id, discipline_id, session_id, grade, credit) VALUES (5, 3, 1, 5, "сдано")')
    
    # Петров Дмитрий (студент 6) - есть задолженность
    cursor.execute('INSERT INTO grades (student_id, discipline_id, session_id, grade, credit) VALUES (6, 1, 1, 3, "не сдано")')
    cursor.execute('INSERT INTO grades (student_id, discipline_id, session_id, grade, credit) VALUES (6, 2, 1, 4, "сдано")')
    cursor.execute('INSERT INTO grades (student_id, discipline_id, session_id, grade, credit) VALUES (6, 3, 1, 4, "сдано")')
    
    # Сидоров Алексей (студент 7) - студент с задолженностями
    cursor.execute('INSERT INTO grades (student_id, discipline_id, session_id, grade, credit) VALUES (7, 1, 1, 2, "не сдано")')
    cursor.execute('INSERT INTO grades (student_id, discipline_id, session_id, grade, credit) VALUES (7, 4, 1, NULL, "не сдано")')
    cursor.execute('INSERT INTO grades (student_id, discipline_id, session_id, grade, credit) VALUES (7, 2, 1, 3, "сдано")')
    
    # Козлова Екатерина (студент 8)
    cursor.execute('INSERT INTO grades (student_id, discipline_id, session_id, grade, credit) VALUES (8, 1, 1, 4, "сдано")')
    cursor.execute('INSERT INTO grades (student_id, discipline_id, session_id, grade, credit) VALUES (8, 2, 1, 5, "сдано")')
    cursor.execute('INSERT INTO grades (student_id, discipline_id, session_id, grade, credit) VALUES (8, 3, 1, 4, "сдано")')
    
    # 10. Расписание экзаменов
    exam_data = [
        (1, 1, '2025-01-15', '10:00', 'А-201', 'Петрова М.А.'),
        (2, 1, '2025-01-18', '12:00', 'Б-103', 'Петрова М.А.'),
        (3, 1, '2025-01-22', '14:00', 'В-305', 'Смирнов В.Н.'),
        (4, 1, '2025-01-25', '11:00', 'А-204', 'Иванова Е.А.'),
        (5, 1, '2025-01-28', '13:00', 'Б-101', 'Кузнецов А.И.'),
    ]
    for disc_id, sess_id, date, time, room, teacher in exam_data:
        cursor.execute('INSERT INTO exam_schedule (discipline_id, session_id, exam_date, exam_time, room, teacher_name) VALUES (?, ?, ?, ?, ?, ?)',
                       (disc_id, sess_id, date, time, room, teacher))
    
    # 11. Пример записей посещаемости
    attendance_data = [
        (1, 1, 1, '2025-01-20', 'Был', 5),
        (2, 1, 1, '2025-01-20', 'Был', 5),
        (3, 1, 1, '2025-01-20', 'Не был', None),
        (4, 1, 1, '2025-01-20', 'Был', 4),
        (1, 2, 1, '2025-01-22', 'Был', 4),
        (2, 2, 1, '2025-01-22', 'Был', 5),
        (3, 2, 1, '2025-01-22', 'Болел', None),
        (4, 2, 1, '2025-01-22', 'Был', 3),
    ]
    for student_id, discipline_id, session_id, date, status, grade in attendance_data:
        cursor.execute('''
            INSERT INTO attendance_records (student_id, discipline_id, session_id, date, status, grade)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (student_id, discipline_id, session_id, date, status, grade))
    
    conn.commit()
    conn.close()
    print("База данных успешно создана!")

def check_access(user_id, resource, permission='read'):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute('SELECT 1 FROM acl WHERE user_id=? AND resource=? AND permission=?', 
                   (user_id, resource, permission))
    result = cursor.fetchone()
    conn.close()
    return result is not None

def get_user_role(user_id):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute('SELECT role FROM users WHERE id=?', (user_id,))
    row = cursor.fetchone()
    conn.close()
    return row[0] if row else None