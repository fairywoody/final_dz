import os
import sys
import json
import sqlite3
import threading
import time
import hashlib
import secrets
import urllib.parse
import re
from http.server import HTTPServer, BaseHTTPRequestHandler
from datetime import datetime, timedelta
from http import cookies

sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from database import Database
from scraper import RateScraper


class CurrencyTrackerHandler(BaseHTTPRequestHandler):

    def __init__(self, *args, **kwargs):
        self.db = Database()
        self.scraper = RateScraper()
        super().__init__(*args, **kwargs)

    def do_GET(self):
        try:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            query = urllib.parse.parse_qs(parsed.query)

            if path.startswith('/api/'):
                self.handle_api(path, query)
                return

            self.serve_page(path)
        except Exception as e:
            print(f"❌ Error in do_GET: {e}")
            import traceback
            traceback.print_exc()
            self.send_response(500)
            self.end_headers()

    def do_POST(self):
        try:
            content_length = int(self.headers.get('Content-Length', 0))
            post_data = self.rfile.read(content_length)

            content_type = self.headers.get('Content-Type', '')

            print(f"📦 Content-Type: {content_type}")
            print(f"📦 Raw POST data length: {len(post_data)} bytes")

            data = {}

            if 'multipart/form-data' in content_type:
                boundary = content_type.split('boundary=')[1].strip()
                data = self.parse_multipart_data(post_data, boundary)
            elif 'application/x-www-form-urlencoded' in content_type:
                decoded = post_data.decode('utf-8')
                data = urllib.parse.parse_qs(decoded)
                for key in data:
                    if isinstance(data[key], list) and len(data[key]) == 1:
                        data[key] = data[key][0]
            else:
                try:
                    decoded = post_data.decode('utf-8')
                    data = json.loads(decoded)
                except:
                    try:
                        decoded = post_data.decode('utf-8')
                        data = urllib.parse.parse_qs(decoded)
                        for key in data:
                            if isinstance(data[key], list) and len(data[key]) == 1:
                                data[key] = data[key][0]
                    except:
                        pass

            print(f"📦 Parsed POST data: {data}")

            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path

            if path == '/api/alerts/create':
                self.handle_create_alert(data)
            elif path == '/api/alerts/delete':
                self.handle_delete_alert(data)
            elif path == '/api/notifications/read':
                self.handle_mark_notification_read(data)
            elif path == '/api/notifications/read-all':
                self.handle_mark_all_read()
            elif path == '/api/auth/login':
                self.handle_login(data)
            elif path == '/api/auth/register':
                self.handle_register(data)
            elif path == '/api/auth/logout':
                self.handle_logout()
            else:
                self.send_response(404)
                self.end_headers()
        except Exception as e:
            print(f"❌ Error in do_POST: {e}")
            import traceback
            traceback.print_exc()
            self.send_response(500)
            self.end_headers()

    def parse_multipart_data(self, data, boundary):
        result = {}
        try:
            boundary = boundary.strip('"').encode('utf-8')
            parts = data.split(b'--' + boundary)

            for part in parts:
                if part and part != b'--\r\n' and part != b'--':
                    headers_end = part.find(b'\r\n\r\n')
                    if headers_end != -1:
                        headers = part[:headers_end].decode('utf-8', errors='ignore')
                        content = part[headers_end + 4:-2]

                        name_match = re.search(r'name="([^"]+)"', headers)
                        if name_match:
                            field_name = name_match.group(1)
                            field_value = content.decode('utf-8', errors='ignore')
                            result[field_name] = field_value
        except Exception as e:
            print(f"❌ Error parsing multipart data: {e}")

        return result

    def handle_api(self, path, query):
        try:
            if path == '/api/current-rate':
                self.send_json(self.get_current_rate())
            elif path == '/api/history':
                hours = int(query.get('hours', [24])[0])
                self.send_json(self.get_rate_history(hours))
            elif path == '/api/historical':
                days = int(query.get('days', [7])[0])
                self.send_json(self.get_historical_statistics(days))
            elif path == '/api/alerts':
                self.send_json(self.get_alerts())
            elif path == '/api/notifications':
                unread_only = query.get('unread', ['false'])[0] == 'true'
                self.send_json(self.get_notifications(unread_only))
            elif path == '/api/user':
                self.send_json(self.get_current_user())
            elif path == '/api/statistics':
                self.send_json(self.get_statistics())
            else:
                self.send_response(404)
                self.end_headers()
        except Exception as e:
            print(f"❌ Error in handle_api: {e}")
            self.send_json({'success': False, 'error': str(e)})

    def serve_page(self, path):
        template_map = {
            '/': 'index.html',
            '/index.html': 'index.html',
            '/statistics': 'statistics.html',
            '/alerts': 'alerts.html',
            '/login': 'login.html',
            '/register': 'register.html'
        }

        template = template_map.get(path)
        if not template:
            self.send_response(404)
            self.end_headers()
            return

        try:
            if path in ['/login', '/register']:
                with open(f'templates/{template}', 'r', encoding='utf-8') as f:
                    content = f.read()

                self.send_response(200)
                self.send_header('Content-Type', 'text/html; charset=utf-8')
                self.end_headers()
                self.wfile.write(content.encode('utf-8'))
                return

            with open('templates/base.html', 'r', encoding='utf-8') as f:
                base_html = f.read()

            with open(f'templates/{template}', 'r', encoding='utf-8') as f:
                page_template = f.read()

            user = self.get_current_user_data()
            is_authenticated = user is not None

            page_data = self.parse_template(page_template)

            title = page_data.get('TITLE', ['Главная'])[0] if page_data.get('TITLE') else 'Главная'
            main_active = page_data.get('MAIN_ACTIVE', [''])[0] if page_data.get('MAIN_ACTIVE') else ''
            stats_active = page_data.get('STATS_ACTIVE', [''])[0] if page_data.get('STATS_ACTIVE') else ''

            alerts_link = ''
            if is_authenticated:
                alerts_link = page_data.get('ALERTS_LINK', [''])[0] if page_data.get(
                    'ALERTS_LINK') else '<a href="/alerts" class="nav-link">Мои оповещения</a>'

            if is_authenticated:
                auth_buttons = f'''
                <div class="user-menu">
                    <span class="username" style="margin-right: 10px;">{user[1]}</span>
                    <button onclick="logout()" class="btn btn-danger">Выйти</button>
                </div>
                '''
            else:
                auth_buttons = '''
                <div class="auth-buttons">
                    <a href="/login" class="btn btn-primary" style="margin-right: 10px;">Войти</a>
                    <a href="/register" class="btn btn-secondary">Регистрация</a>
                </div>
                '''

            content = page_data.get('CONTENT_PLACEHOLDER', [''])[0] if page_data.get('CONTENT_PLACEHOLDER') else ''
            if isinstance(content, list):
                content = content[0] if content else ''

            alert_form = ''
            alerts_section = ''
            alerts_script = ''
            alert_functions = ''

            if is_authenticated:
                alert_form = '''
                <div class="card" id="alert-form">
                    <h2>Создать оповещение</h2>
                    <form onsubmit="createAlert(event)">
                        <div class="form-group">
                            <label>Целевой курс</label>
                            <input type="number" step="0.01" id="target-rate" class="form-control" required>
                        </div>
                        <div class="form-group">
                            <label>Условие</label>
                            <select id="alert-condition" class="form-control">
                                <option value="above">Выше целевого</option>
                                <option value="below">Ниже целевого</option>
                            </select>
                        </div>
                        <button type="submit" class="btn btn-primary" style="width: 100%;">Создать</button>
                    </form>
                </div>
                '''

                alerts_section = '''
                <div class="card" id="alerts-section">
                    <h2>Активные оповещения</h2>
                    <div id="alerts-list"></div>
                </div>
                '''

                alerts_script = 'await loadAlerts();'

                alert_functions = '''
                async function createAlert(event) {
                    event.preventDefault();

                    const targetRate = document.getElementById('target-rate').value;
                    const condition = document.getElementById('alert-condition').value;

                    if (!targetRate || targetRate <= 0) {
                        showFlash('Введите корректный курс', 'error');
                        return;
                    }

                    const formData = new FormData();
                    formData.append('target_rate', targetRate);
                    formData.append('condition', condition);

                    try {
                        const response = await fetch('/api/alerts/create', {
                            method: 'POST',
                            body: formData
                        });

                        const data = await response.json();

                        if (data.success) {
                            document.getElementById('target-rate').value = '';
                            await loadAlerts();
                            showFlash('Оповещение создано!', 'success');
                        } else {
                            showFlash(data.error || 'Ошибка при создании', 'error');
                        }
                    } catch (error) {
                        console.error('Error creating alert:', error);
                        showFlash('Ошибка при создании оповещения', 'error');
                    }
                }

                async function loadAlerts() {
                    try {
                        const response = await fetch('/api/alerts');
                        const data = await response.json();

                        const alertsList = document.getElementById('alerts-list');

                        if (data.success) {
                            if (data.data.length === 0) {
                                alertsList.innerHTML = '<p style="text-align: center; color: #999; padding: 20px;">Нет активных оповещений</p>';
                                return;
                            }

                            alertsList.innerHTML = data.data.map(alert => `
                                <div class="alert-item">
                                    <div class="alert-info">
                                        <div class="alert-condition">
                                            ${alert.condition === 'above' ? 'Выше' : 'Ниже'}
                                        </div>
                                        <div class="alert-target">
                                            ${alert.target_rate} ₽
                                        </div>
                                    </div>
                                    <button onclick="deleteAlert(${alert.id})" class="btn btn-danger btn-sm">
                                        ✕
                                    </button>
                                </div>
                            `).join('');
                        }
                    } catch (error) {
                        console.error('Error loading alerts:', error);
                    }
                }

                async function deleteAlert(alertId) {
                    if (!confirm('Удалить оповещение?')) return;

                    const formData = new FormData();
                    formData.append('alert_id', alertId);

                    try {
                        const response = await fetch('/api/alerts/delete', {
                            method: 'POST',
                            body: formData
                        });

                        const data = await response.json();

                        if (data.success) {
                            await loadAlerts();
                            showFlash('Оповещение удалено', 'success');
                        }
                    } catch (error) {
                        console.error('Error deleting alert:', error);
                    }
                }
                '''

            content = content.replace('ALERT_FORM_PLACEHOLDER', alert_form)
            content = content.replace('ALERTS_SECTION_PLACEHOLDER', alerts_section)

            scripts = page_data.get('SCRIPTS_PLACEHOLDER', [''])[0] if page_data.get('SCRIPTS_PLACEHOLDER') else ''
            if isinstance(scripts, list):
                scripts = scripts[0] if scripts else ''

            scripts = scripts.replace('ALERTS_SCRIPT_PLACEHOLDER', alerts_script)
            scripts = scripts.replace('ALERT_FUNCTIONS_PLACEHOLDER', alert_functions)

            replacements = {
                'TITLE_PLACEHOLDER': title,
                'MAIN_ACTIVE': main_active,
                'STATS_ACTIVE': stats_active,
                'ALERTS_LINK': alerts_link,
                'AUTH_BUTTONS': auth_buttons,
                'CONTENT_PLACEHOLDER': content,
                'SCRIPTS_PLACEHOLDER': scripts
            }

            for key, value in replacements.items():
                base_html = base_html.replace(key, str(value))

            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.end_headers()
            self.wfile.write(base_html.encode('utf-8'))

        except FileNotFoundError as e:
            print(f"❌ File not found: {e}")
            self.send_response(404)
            self.end_headers()
        except Exception as e:
            print(f"❌ Error serving page: {e}")
            import traceback
            traceback.print_exc()
            self.send_response(500)
            self.end_headers()

    def parse_template(self, template_content):
        result = {}
        lines = template_content.split('\n')
        current_key = None
        current_value = []

        for line in lines:
            if ':' in line and not line.startswith(' ') and not line.startswith('\t'):
                if current_key:
                    result[current_key] = ['\n'.join(current_value).strip()]

                parts = line.split(':', 1)
                current_key = parts[0].strip()
                current_value = [parts[1].strip()] if len(parts) > 1 else []
            else:
                if current_key:
                    current_value.append(line)

        if current_key:
            result[current_key] = ['\n'.join(current_value).strip()]

        return result

    def send_json(self, data):
        try:
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Access-Control-Allow-Origin', '*')
            self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
            self.send_header('Access-Control-Allow-Headers', 'Content-Type')

            if isinstance(data, dict):
                if data.get('success') and isinstance(data.get('data'), dict) and data['data'].get('session_id'):
                    session_id = data['data']['session_id']
                    cookie = f"session_id={session_id}; Path=/; HttpOnly; Max-Age=604800"
                    self.send_header('Set-Cookie', cookie)
                    print(f"🍪 Setting cookie: {cookie}")
            else:
                print(f"⚠️ Warning: send_json received a list, wrapping it: {data[:2]}...")
                data = {'success': True, 'data': data}

            self.end_headers()

            json_str = json.dumps(data, ensure_ascii=False, default=str)
            self.wfile.write(json_str.encode('utf-8'))

        except Exception as e:
            print(f"❌ Error in send_json: {e}")
            import traceback
            traceback.print_exc()

    def get_session_id(self):
        cookie_string = self.headers.get('Cookie', '')
        if not cookie_string:
            return None

        cookie = cookies.SimpleCookie()
        cookie.load(cookie_string)
        if 'session_id' in cookie:
            return cookie['session_id'].value
        return None

    def get_current_user_data(self):
        session_id = self.get_session_id()
        if not session_id:
            return None
        return self.db.get_user_by_session(session_id)

    def get_current_user(self):
        user = self.get_current_user_data()
        if user:
            return {
                'success': True,
                'data': {
                    'id': user[0],
                    'username': user[1],
                    'email': user[2]
                }
            }
        return {'success': False, 'error': 'Not authenticated'}

    def get_current_rate(self):
        rate = self.db.get_latest_rate()
        if rate:
            return {
                'success': True,
                'data': {
                    'rate': rate[2],
                    'timestamp': rate[3]
                }
            }
        return {'success': False, 'error': 'Rate not found'}

    def get_rate_history(self, hours=24):
        try:
            since = (datetime.now() - timedelta(hours=hours)).isoformat()
            rates = self.db.get_rate_history(since=since)

            data = []
            for r in rates:
                data.append({
                    'rate': r[2],
                    'timestamp': r[3]
                })

            return {'success': True, 'data': data}
        except Exception as e:
            print(f"❌ Error in get_rate_history: {e}")
            return {'success': False, 'error': str(e), 'data': []}

    def get_statistics(self):
        try:
            since = (datetime.now() - timedelta(hours=24)).isoformat()
            rates = self.db.get_rate_history(since=since)

            if rates and len(rates) > 0:
                values = [r[2] for r in rates]
                return {
                    'success': True,
                    'data': {
                        'min': round(min(values), 2),
                        'max': round(max(values), 2),
                        'avg': round(sum(values) / len(values), 2),
                        'count': len(values)
                    }
                }
            return {'success': False, 'error': 'No data', 'data': {}}
        except Exception as e:
            print(f"❌ Error in get_statistics: {e}")
            return {'success': False, 'error': str(e), 'data': {}}

    def get_alerts(self):
        user = self.get_current_user_data()
        if not user:
            return {'success': False, 'error': 'Not authenticated', 'data': []}

        alerts = self.db.get_user_alerts(user[0], active_only=False)
        data = []
        for a in alerts:
            data.append({
                'id': a[0],
                'target_rate': a[2],
                'condition': a[3],
                'is_active': bool(a[4]),
                'created_at': a[5],
                'triggered_at': a[6]
            })

        return {'success': True, 'data': data}

    def get_notifications(self, unread_only=False):
        user = self.get_current_user_data()
        if not user:
            return {'success': False, 'error': 'Not authenticated', 'data': []}

        notifications = self.db.get_user_notifications(user[0], unread_only)
        data = []
        for n in notifications:
            data.append({
                'id': n[0],
                'alert_id': n[2],
                'message': n[3],
                'is_read': bool(n[4]),
                'created_at': n[5]
            })

        return {'success': True, 'data': data}

    def handle_create_alert(self, data):
        user = self.get_current_user_data()
        if not user:
            self.send_json({'success': False, 'error': 'Not authenticated'})
            return

        try:
            target_rate_val = data.get('target_rate', 0)
            condition_val = data.get('condition', 'above')

            target_rate = float(target_rate_val)
            condition = condition_val

            if condition not in ['above', 'below']:
                self.send_json({'success': False, 'error': 'Invalid condition'})
                return

            if target_rate <= 0:
                self.send_json({'success': False, 'error': 'Rate must be positive'})
                return

            alert_id = self.db.create_alert(user[0], target_rate, condition)

            self.send_json({
                'success': True,
                'data': {'id': alert_id}
            })
        except ValueError as e:
            self.send_json({'success': False, 'error': 'Invalid target rate'})
        except Exception as e:
            self.send_json({'success': False, 'error': str(e)})

    def handle_delete_alert(self, data):
        user = self.get_current_user_data()
        if not user:
            self.send_json({'success': False, 'error': 'Not authenticated'})
            return

        try:
            alert_id_val = data.get('alert_id', 0)
            alert_id = int(alert_id_val)

            self.db.delete_alert(alert_id, user[0])
            self.send_json({'success': True})
        except ValueError:
            self.send_json({'success': False, 'error': 'Invalid alert ID'})

    def handle_mark_notification_read(self, data):
        user = self.get_current_user_data()
        if not user:
            self.send_json({'success': False, 'error': 'Not authenticated'})
            return

        try:
            notification_id_val = data.get('notification_id', 0)
            notification_id = int(notification_id_val)

            self.db.mark_notification_read(notification_id, user[0])
            self.send_json({'success': True})
        except ValueError:
            self.send_json({'success': False, 'error': 'Invalid notification ID'})

    def handle_mark_all_read(self):
        user = self.get_current_user_data()
        if not user:
            self.send_json({'success': False, 'error': 'Not authenticated'})
            return

        self.db.mark_all_notifications_read(user[0])
        self.send_json({'success': True})

    def handle_login(self, data):
        try:
            print(f"🔐 handle_login called with data: {data}")

            username = data.get('username', '')
            password = data.get('password', '')

            print(f"🔐 Login attempt: username='{username}', password='{'*' * len(password)}'")

            if not username or not password:
                print("❌ Empty username or password")
                self.send_json({
                    'success': False,
                    'error': 'Введите имя пользователя и пароль'
                })
                return

            user = self.db.authenticate_user(username, password)

            if user:
                session_id = self.db.create_session(user[0])
                print(f"✅ Login successful for {username}, session: {session_id[:10]}...")

                response_data = {
                    'success': True,
                    'data': {
                        'session_id': session_id,
                        'username': user[1]
                    }
                }
                self.send_json(response_data)
            else:
                print(f"❌ Login failed for {username}")
                self.send_json({
                    'success': False,
                    'error': 'Неверное имя пользователя или пароль'
                })
        except Exception as e:
            print(f"❌ Error in handle_login: {e}")
            import traceback
            traceback.print_exc()
            self.send_json({
                'success': False,
                'error': 'Ошибка при входе'
            })

    def handle_register(self, data):
        try:
            username = data.get('username', '')
            email = data.get('email', '')
            password = data.get('password', '')

            if self.db.get_user_by_username(username):
                self.send_json({
                    'success': False,
                    'error': 'Имя пользователя уже занято'
                })
                return

            if self.db.get_user_by_email(email):
                self.send_json({
                    'success': False,
                    'error': 'Email уже зарегистрирован'
                })
                return

            user_id = self.db.create_user(username, email, password)
            session_id = self.db.create_session(user_id)

            self.send_json({
                'success': True,
                'data': {
                    'session_id': session_id,
                    'username': username
                }
            })
        except Exception as e:
            print(f"❌ Error in handle_register: {e}")
            self.send_json({
                'success': False,
                'error': 'Ошибка при регистрации'
            })

    def handle_logout(self):
        session_id = self.get_session_id()
        if session_id:
            self.db.delete_session(session_id)

        self.send_json({'success': True})

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        self.send_header('Access-Control-Allow-Credentials', 'true')
        self.end_headers()

    def log_message(self, format, *args):
        pass


    def get_historical_statistics(self, days=7):
        try:
            historical_data = self.scraper.get_historical_rates(days)

            if historical_data:
                rates = [item['rate'] for item in historical_data]
                min_rate = min(rates)
                max_rate = max(rates)
                avg_rate = sum(rates) / len(rates)
                first_rate = rates[0]
                last_rate = rates[-1]
                change = last_rate - first_rate
                change_percent = (change / first_rate * 100) if first_rate else 0

                return {
                    'success': True,
                    'data': {
                        'history': historical_data,
                        'statistics': {
                            'min': round(min_rate, 2),
                            'max': round(max_rate, 2),
                            'avg': round(avg_rate, 2),
                            'first': round(first_rate, 2),
                            'last': round(last_rate, 2),
                            'change': round(change, 2),
                            'change_percent': round(change_percent, 2),
                            'count': len(historical_data)
                        }
                    }
                }
            return {'success': False, 'error': 'No historical data available'}
        except Exception as e:
            print(f"❌ Error in get_historical_statistics: {e}")
            return {'success': False, 'error': str(e)}

def start_background_tasks():
    db = Database()
    scraper = RateScraper()

    def update_rate():
        while True:
            try:
                rate = scraper.get_usd_rate()
                if rate:
                    db.add_rate(rate)
                    print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] Курс обновлен: {rate}")

                    alerts = db.get_active_alerts()
                    for alert in alerts:
                        if (alert[3] == 'above' and rate >= alert[2]) or \
                                (alert[3] == 'below' and rate <= alert[2]):
                            db.create_notification(
                                alert[1],
                                alert[0],
                                f"Курс достиг {alert[2]}! Текущий курс: {rate}"
                            )
                            db.deactivate_alert(alert[0])
                            print(f"  → Оповещение {alert[0]} сработало для пользователя {alert[1]}")
            except Exception as e:
                print(f"Ошибка при обновлении курса: {e}")

            time.sleep(300)

    thread = threading.Thread(target=update_rate, daemon=True)
    thread.start()


def create_test_user(db):
    try:
        existing = db.get_user_by_username('demo')
        if existing:
            print("✅ Тестовый пользователь уже существует")
            return

        db.create_user('demo', 'demo@example.com', 'demo123')
        print("✅ Тестовый пользователь создан: demo / demo123")

        user = db.get_user_by_username('demo')
        if user:
            print(f"   ID: {user[0]}, Username: {user[1]}, Email: {user[2]}")

        add_test_rates(db)
    except Exception as e:
        print(f"❌ Ошибка при создании тестового пользователя: {e}")


def add_test_rates(db):
    try:
        rates = db.get_rate_history()
        if rates and len(rates) > 10:
            print("✅ Тестовые данные курсов уже существуют")
            return

        print("📊 Добавление тестовых данных курсов...")

        base_rate = 77.5
        for i in range(168):
            timestamp = datetime.now() - timedelta(hours=168 - i)
            import random
            rate = base_rate + (random.random() - 0.5) * 2
            db.add_rate(round(rate, 2))

        print("✅ Тестовые данные курсов добавлены")
    except Exception as e:
        print(f"❌ Ошибка при добавлении тестовых данных: {e}")


def run_server(port=8000):
    server_address = ('', port)
    httpd = HTTPServer(server_address, CurrencyTrackerHandler)

    print("=" * 60)
    print("           CURRENCY TRACKER SERVER")
    print("=" * 60)
    print(f"🌐 Сервер запущен на http://localhost:{port}")
    print(f"📊 Отслеживание курса USD/RUB")
    print(f"👤 Тестовый пользователь: demo / demo123")
    print(f"📁 База данных: data/currency.db")
    print(f"⌨️  Для остановки нажмите Ctrl+C")
    print("=" * 60)

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n" + "=" * 60)
        print("🛑 Сервер остановлен")
        print("=" * 60)


if __name__ == '__main__':
    os.makedirs('templates', exist_ok=True)
    os.makedirs('data', exist_ok=True)

    db = Database()
    db.init_db()

    create_test_user(db)

    start_background_tasks()

    run_server()