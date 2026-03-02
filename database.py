import sqlite3
import hashlib
from datetime import datetime, timedelta
import secrets


class Database:

    def __init__(self, db_path='data/currency.db'):
        self.db_path = db_path

    def get_connection(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def init_db(self):
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                email TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                last_seen TIMESTAMP
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                expires_at TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS rates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                pair TEXT NOT NULL,
                rate REAL NOT NULL,
                timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                target_rate REAL NOT NULL,
                condition TEXT NOT NULL,
                is_active BOOLEAN DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                triggered_at TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS notifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                alert_id INTEGER,
                message TEXT NOT NULL,
                is_read BOOLEAN DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
                FOREIGN KEY (alert_id) REFERENCES alerts (id) ON DELETE CASCADE
            )
        ''')

        cursor.execute('CREATE INDEX IF NOT EXISTS idx_rates_timestamp ON rates(timestamp)')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_alerts_user ON alerts(user_id)')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_alerts_active ON alerts(is_active)')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_notifications_user ON notifications(user_id, is_read)')

        conn.commit()
        conn.close()

        print("✅ База данных инициализирована")

    def hash_password(self, password):
        return hashlib.sha256(password.encode()).hexdigest()

    def create_user(self, username, email, password):
        conn = self.get_connection()
        cursor = conn.cursor()
        password_hash = self.hash_password(password)
        cursor.execute('''
            INSERT INTO users (username, email, password_hash)
            VALUES (?, ?, ?)
        ''', (username, email, password_hash))

        user_id = cursor.lastrowid
        conn.commit()
        conn.close()

        return user_id

    def authenticate_user(self, username, password):
        conn = self.get_connection()
        cursor = conn.cursor()

        password_hash = self.hash_password(password)

        cursor.execute('''
            SELECT id, username, email FROM users
            WHERE username = ? AND password_hash = ?
        ''', (username, password_hash))

        user = cursor.fetchone()
        conn.close()

        return user

    def get_user_by_username(self, username):
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute('SELECT * FROM users WHERE username = ?', (username,))
        user = cursor.fetchone()
        conn.close()

        return user

    def get_user_by_email(self, email):
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute('SELECT * FROM users WHERE email = ?', (email,))
        user = cursor.fetchone()
        conn.close()

        return user

    def get_user_by_session(self, session_id):
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute('''
            SELECT u.* FROM users u
            JOIN sessions s ON u.id = s.user_id
            WHERE s.id = ? AND s.expires_at > CURRENT_TIMESTAMP
        ''', (session_id,))

        user = cursor.fetchone()
        conn.close()

        return user

    def update_last_seen(self, user_id):
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute('''
            UPDATE users SET last_seen = CURRENT_TIMESTAMP
            WHERE id = ?
        ''', (user_id,))

        conn.commit()
        conn.close()

    def create_session(self, user_id, days=7):
        conn = self.get_connection()
        cursor = conn.cursor()

        session_id = secrets.token_urlsafe(32)
        expires_at = (datetime.now() + timedelta(days=days)).isoformat()

        cursor.execute('''
            INSERT INTO sessions (id, user_id, expires_at)
            VALUES (?, ?, ?)
        ''', (session_id, user_id, expires_at))

        conn.commit()
        conn.close()

        return session_id

    def delete_session(self, session_id):
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute('DELETE FROM sessions WHERE id = ?', (session_id,))

        conn.commit()
        conn.close()

    def cleanup_sessions(self):
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute('DELETE FROM sessions WHERE expires_at <= CURRENT_TIMESTAMP')

        conn.commit()
        conn.close()

    def add_rate(self, rate, pair='USD/RUB'):
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute('''
            INSERT INTO rates (pair, rate)
            VALUES (?, ?)
        ''', (pair, rate))

        conn.commit()
        conn.close()

    def get_latest_rate(self, pair='USD/RUB'):
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute('''
            SELECT * FROM rates
            WHERE pair = ?
            ORDER BY timestamp DESC
            LIMIT 1
        ''', (pair,))

        rate = cursor.fetchone()
        conn.close()

        return rate

    def get_rate_history(self, since=None, pair='USD/RUB'):
        conn = self.get_connection()
        cursor = conn.cursor()

        if since:
            cursor.execute('''
                SELECT * FROM rates
                WHERE pair = ? AND timestamp >= ?
                ORDER BY timestamp ASC
            ''', (pair, since))
        else:
            cursor.execute('''
                SELECT * FROM rates
                WHERE pair = ?
                ORDER BY timestamp DESC
                LIMIT 168
            ''', (pair,))

        rates = cursor.fetchall()
        conn.close()

        return rates

    def create_alert(self, user_id, target_rate, condition):
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute('''
            INSERT INTO alerts (user_id, target_rate, condition)
            VALUES (?, ?, ?)
        ''', (user_id, target_rate, condition))

        alert_id = cursor.lastrowid
        conn.commit()
        conn.close()

        return alert_id

    def get_user_alerts(self, user_id, active_only=True):
        conn = self.get_connection()
        cursor = conn.cursor()

        if active_only:
            cursor.execute('''
                SELECT * FROM alerts
                WHERE user_id = ? AND is_active = 1
                ORDER BY created_at DESC
            ''', (user_id,))
        else:
            cursor.execute('''
                SELECT * FROM alerts
                WHERE user_id = ?
                ORDER BY created_at DESC
            ''', (user_id,))

        alerts = cursor.fetchall()
        conn.close()

        return alerts

    def get_active_alerts(self):
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute('''
            SELECT * FROM alerts
            WHERE is_active = 1
        ''')

        alerts = cursor.fetchall()
        conn.close()

        return alerts

    def delete_alert(self, alert_id, user_id):
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute('''
            DELETE FROM alerts
            WHERE id = ? AND user_id = ?
        ''', (alert_id, user_id))

        conn.commit()
        conn.close()

    def deactivate_alert(self, alert_id):
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute('''
            UPDATE alerts
            SET is_active = 0, triggered_at = CURRENT_TIMESTAMP
            WHERE id = ?
        ''', (alert_id,))

        conn.commit()
        conn.close()


    def create_notification(self, user_id, alert_id, message):
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute('''
            INSERT INTO notifications (user_id, alert_id, message)
            VALUES (?, ?, ?)
        ''', (user_id, alert_id, message))

        notification_id = cursor.lastrowid
        conn.commit()
        conn.close()

        return notification_id

    def get_user_notifications(self, user_id, unread_only=False):
        conn = self.get_connection()
        cursor = conn.cursor()

        if unread_only:
            cursor.execute('''
                SELECT * FROM notifications
                WHERE user_id = ? AND is_read = 0
                ORDER BY created_at DESC
                LIMIT 20
            ''', (user_id,))
        else:
            cursor.execute('''
                SELECT * FROM notifications
                WHERE user_id = ?
                ORDER BY created_at DESC
                LIMIT 50
            ''', (user_id,))

        notifications = cursor.fetchall()
        conn.close()

        return notifications

    def mark_notification_read(self, notification_id, user_id):
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute('''
            UPDATE notifications
            SET is_read = 1
            WHERE id = ? AND user_id = ?
        ''', (notification_id, user_id))

        conn.commit()
        conn.close()

    def mark_all_notifications_read(self, user_id):
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute('''
            UPDATE notifications
            SET is_read = 1
            WHERE user_id = ? AND is_read = 0
        ''', (user_id,))

        conn.commit()
        conn.close()

    def get_unread_count(self, user_id):
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute('''
            SELECT COUNT(*) FROM notifications
            WHERE user_id = ? AND is_read = 0
        ''', (user_id,))

        count = cursor.fetchone()[0]
        conn.close()

        return count