import telebot
from telebot import types
from config import bot_token, logs, channel
import sqlite3
import random
import string
import uptime
from flask import Flask, request, jsonify, render_template, send_from_directory, session, redirect, url_for
from flask_socketio import SocketIO
import threading
import os
from werkzeug.utils import secure_filename
from functools import wraps
from cachelib import SimpleCache
import time
from telebot.apihelper import ApiTelegramException

app = Flask(__name__, template_folder='templates', static_folder='static')
app.secret_key = 'hk8os^am@qm@*0ub5s-$f=o)vrh&%d55h7xw(==x)=d*kj$(dm'
socketio = SocketIO(app, cors_allowed_origins="*")
cache = SimpleCache()

UPLOAD_FOLDER = 'static/uploads'
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}

app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

if not os.path.exists(UPLOAD_FOLDER):
    os.makedirs(UPLOAD_FOLDER)

bot = telebot.TeleBot(bot_token)

def get_db_connection(db_name='films.db'):
    conn = sqlite3.connect(db_name, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn_films = get_db_connection('films.db')
    cursor_films = conn_films.cursor()
    cursor_films.execute("""CREATE TABLE IF NOT EXISTS films(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT,
        description TEXT,
        photo_status INTEGER,
        photo_id TEXT,
        activate INTEGER,
        genre TEXT,
        site TEXT
    )""")
    conn_films.commit()
    conn_films.close()

    conn_users = get_db_connection('users.db')
    cursor_users = conn_users.cursor()
    cursor_users.execute("""CREATE TABLE IF NOT EXISTS users(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT,
        tg_id INTEGER UNIQUE,
        admin INTEGER,
        referral_code TEXT UNIQUE,
        referred_by TEXT,
        banned INTEGER DEFAULT 0
    )""")
    cursor_users.execute("""CREATE TABLE IF NOT EXISTS referrals(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        referrer_id INTEGER,
        referred_id INTEGER,
        date_referred TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (referrer_id) REFERENCES users(tg_id),
        FOREIGN KEY (referred_id) REFERENCES users(tg_id)
    )""")
    conn_users.commit()
    conn_users.close()

init_db()

def is_user_banned(user_id):
    conn = get_db_connection('users.db')
    cursor = conn.cursor()
    cursor.execute("SELECT banned FROM users WHERE tg_id = ?", (user_id,))
    user = cursor.fetchone()
    conn.close()
    return user and user['banned'] == 1

def ban_check(func):
    def wrapper(message):
        if is_user_banned(message.from_user.id):
            return
        return func(message)
    return wrapper

def generate_referral_code():
    return ''.join(random.choices(string.ascii_uppercase + string.digits, k=6))

def register_user(user):
    conn = get_db_connection('users.db')
    cursor = conn.cursor()
    referral_code = generate_referral_code()
    cursor.execute("INSERT OR IGNORE INTO users (name, tg_id, admin, referral_code) VALUES (?, ?, ?, ?)",
                   (user.first_name, user.id, 0, referral_code))
    conn.commit()
    conn.close()

def check_referral(message):
    if len(message.text.split()) > 1:
        referral_code = message.text.split()[1].upper()
        conn = get_db_connection('users.db')
        cursor = conn.cursor()
        
        cursor.execute("SELECT referral_code, referred_by FROM users WHERE tg_id = ?", (message.from_user.id,))
        user = cursor.fetchone()
        
        if user and user['referred_by']:
            bot.reply_to(message, "Вы уже были приглашены по реферальной ссылке.")
            conn.close()
            return
        
        if user and user['referral_code'] == referral_code:
            bot.reply_to(message, "Вы не можете использовать свою собственную реферальную ссылку.")
            conn.close()
            return
        
        cursor.execute("SELECT tg_id FROM users WHERE referral_code = ?", (referral_code,))
        referrer = cursor.fetchone()
        
        if referrer:
            referrer_id = referrer['tg_id']
            cursor.execute("UPDATE users SET referred_by = ? WHERE tg_id = ?", (referral_code, message.from_user.id))
            cursor.execute("INSERT OR IGNORE INTO referrals (referrer_id, referred_id) VALUES (?, ?)", (referrer_id, message.from_user.id))
            conn.commit()
            bot.reply_to(message, "Вы успешно присоединились по реферальной ссылке!")
        else:
            bot.reply_to(message, "Неверный реферальный код.")
        
        conn.close()

def check_subscription(user_id):
    for ch in channel:
        try:
            member = bot.get_chat_member(ch[2], user_id)
            if member.status in ['left', 'kicked']:
                return False
        except:
            return False
    return True

def subscription_check(func):
    def wrapper(message):
        if not check_subscription(message.from_user.id):
            markup = types.InlineKeyboardMarkup()
            for ch in channel:
                markup.add(types.InlineKeyboardButton(text=ch[0], url=ch[1]))
            markup.add(types.InlineKeyboardButton(text="Проверить подписку", callback_data="check_subscription"))
            bot.send_message(message.chat.id, "Для использования бота необходимо подписаться на каналы:", reply_markup=markup)
            return
        return func(message)
    return wrapper

@bot.callback_query_handler(func=lambda call: call.data == "check_subscription")
def callback_check_subscription(call):
    if check_subscription(call.from_user.id):
        bot.answer_callback_query(call.id, "Вы успешно подписались на все каналы!")
        bot.delete_message(call.message.chat.id, call.message.message_id)
        start(call.message)
    else:
        bot.answer_callback_query(call.id, "Вы подписались не на все каналы. Проверьте еще раз.")

@bot.message_handler(commands=['start'])
@ban_check
@subscription_check
def start(message):
    register_user(message.from_user)
    check_referral(message)
    bot.send_sticker(message.chat.id, "CAACAgIAAxkBAAEGoyhjiMNBrIScwUeaIPWGgs_OjOhi0gAChwIAAladvQpC7XQrQFfQkCsE")
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    item1 = types.KeyboardButton("🎬 Поиск фильмов")
    item2 = types.KeyboardButton("🎲 Подобрать фильм")
    item3 = types.KeyboardButton("👤 Профиль")
    markup.add(item1)
    markup.add(item2)
    markup.add(item3)
    bot.send_message(message.chat.id, "Привет! Я бот для поиска фильмов. Чем могу помочь?", reply_markup=markup)

@bot.message_handler(func=lambda message: message.text == "🎬 Поиск фильмов")
@ban_check
@subscription_check
def search_films(message):
    bot.reply_to(message, "Введите код фильма:")

@bot.message_handler(func=lambda message: message.text == "🎲 Подобрать фильм")
@ban_check
@subscription_check
def random_film(message):
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    genres = ["Драма", "Боевик", "Комедия", "Ужасы", "Фантастика", "Мелодрама"]
    buttons = [types.KeyboardButton(genre) for genre in genres]
    markup.add(*buttons)
    back_button = types.KeyboardButton("Назад")
    markup.add(back_button)
    bot.reply_to(message, "Выберите жанр:", reply_markup=markup)

@bot.message_handler(func=lambda message: message.text in ["Драма", "Боевик", "Комедия", "Ужасы", "Фантастика", "Мелодрама"])
@ban_check
@subscription_check
def genre_selected(message):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM films WHERE genre = ? AND activate = 1 ORDER BY RANDOM() LIMIT 1", (message.text,))
    film = cursor.fetchone()
    conn.close()

    if film:
        send_film_info(message.chat.id, film)
    else:
        bot.reply_to(message, "К сожалению, фильмов этого жанра пока нет.")

@bot.message_handler(func=lambda message: message.text == "👤 Профиль")
@ban_check
@subscription_check
def profile(message):
    conn = get_db_connection('users.db')
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM users WHERE tg_id = ?", (message.from_user.id,))
    user = cursor.fetchone()
    
    if user:
        referral_code = user['referral_code']
        cursor.execute("SELECT COUNT(*) FROM referrals WHERE referrer_id = ?", (message.from_user.id,))
        referral_count = cursor.fetchone()[0]
        
        profile_text = f"*👤 Ваш профиль:*\n\n"
        profile_text += f"*ID:* {user['tg_id']}\n"
        profile_text += f"*Реферальный код:* {referral_code}\n"
        profile_text += f"*Количество приглашенных:* {referral_count}\n\n"
        profile_text += f"*Ваша реферальная ссылка:*\n"
        profile_text += f"https://t.me/{bot.get_me().username}?start={referral_code}"
        
        bot.reply_to(message, profile_text, parse_mode="Markdown", disable_web_page_preview=True)
    else:
        bot.reply_to(message, "Произошла ошибка при получении данных профиля.")
    
    conn.close()

@bot.message_handler(func=lambda message: message.text == "Назад")
@ban_check
@subscription_check
def go_back(message):
    start(message)

@bot.message_handler(func=lambda message: True)
@ban_check
@subscription_check
def handle_message(message):
    if message.text.isdigit():
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM films WHERE id = ? AND activate = 1", (message.text,))
        film = cursor.fetchone()
        conn.close()

        if film:
            send_film_info(message.chat.id, film)
        else:
            bot.reply_to(message, "Фильм с таким кодом не найден.")
    else:
        bot.reply_to(message, "Извините, я не понимаю этой команды. Пожалуйста, используйте кнопки меню для навигации.")

def send_film_info(chat_id, film):
    try:
        markup = types.InlineKeyboardMarkup()
        watch_button = types.InlineKeyboardButton(text="Смотреть", url=film['site'] if film['site'] else "https://t.me/your_channel")
        markup.add(watch_button)

        caption = f"🎬 Название: {film['name']}\n"
        caption += f"🎭 Жанр: {film['genre']}\n"
        caption += f"📝 Описание: {film['description']}\n\n"
        caption += f"🔢 Код фильма: {film['id']}"

        if film['photo_id']:
            with open(os.path.join(app.config['UPLOAD_FOLDER'], film['photo_id']), 'rb') as photo:
                bot.send_photo(chat_id, photo, caption=caption, reply_markup=markup)
        else:
            bot.send_message(chat_id, caption, reply_markup=markup)
    except Exception as e:
        print(f"Error in send_film_info: {e}")
        try:
            bot.send_message(chat_id, caption, reply_markup=markup)
        except Exception as e:
            print(f"Error sending message: {e}")
            bot.send_message(chat_id, "Произошла ошибка при отправке информации о фильме.")

def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'logged_in' not in session:
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        if username == 'root' and password == 'root':
            session['logged_in'] = True
            return redirect(url_for('index'))
        else:
            return render_template('login.html', error='Неверный логин или пароль')
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.pop('logged_in', None)
    return redirect(url_for('login'))

@app.route('/')
@login_required
def index():
    return render_template('index.html')

def get_cached_data(key, fetch_function, expiry=300):
    cached = cache.get(key)
    if cached is None:
        data = fetch_function()
        cache.set(key, data, timeout=expiry)
        return data
    return cached

@app.route('/api/films', methods=['GET'])
@login_required
def get_films_api():
    def fetch_films():
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM films ORDER BY id DESC")
        films = [dict(row) for row in cursor.fetchall()]
        conn.close()
        return films
    
    films = get_cached_data('films', fetch_films)
    return jsonify(films)

@app.route('/api/films/search', methods=['GET'])
@login_required
def search_films():
    query = request.args.get('query', '')
    genre = request.args.get('genre', '')
    
    conn = get_db_connection()
    cursor = conn.cursor()
    
    sql = "SELECT * FROM films WHERE name LIKE ? OR id LIKE ?"
    params = [f'%{query}%', f'%{query}%']
    
    if genre and genre != 'all':
        sql += " AND genre = ?"
        params.append(genre)
    
    cursor.execute(sql, params)
    films = [dict(row) for row in cursor.fetchall()]
    conn.close()
    
    return jsonify(films)

@app.route('/api/film', methods=['POST'])
@login_required
def add_film():
    name = request.form.get('name')
    genre = request.form.get('genre')
    description = request.form.get('description')
    site = request.form.get('site')
    image = request.files.get('image')

    conn = get_db_connection()
    try:
        with conn:
            cursor = conn.cursor()
            if image and allowed_file(image.filename):
                filename = secure_filename(image.filename)
                image_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
                image.save(image_path)
                photo_id = filename
            else:
                photo_id = None

            cursor.execute("""
                INSERT INTO films (name, description, photo_status, photo_id, activate, genre, site)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (name, description, 1 if photo_id else 0, photo_id, 1, genre, site))
            film_id = cursor.lastrowid

        # Отправка уведомления в канал логов
        bot.send_message(logs, f"Добавлен новый фильм:\nНазвание: {name}\nЖанр: {genre}\nКод: {film_id}")

        socketio.emit('notification', {'message': f'Фильм "{name}" добавлен. Код: {film_id}', 'type': 'success'})
        return jsonify({'id': film_id, 'name': name, 'message': 'Фильм успешно добавлен'}), 201
    except Exception as e:
        conn.rollback()
        print(f"Error adding film: {e}")
        return jsonify({'error': 'Произошла ошибка при добавлении фильма'}), 500
    finally:
        conn.close()

@app.route('/api/film/<int:id>', methods=['GET', 'PUT'])
@login_required
def manage_film(id):
    if request.method == 'GET':
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM films WHERE id = ?", (id,))
        film = cursor.fetchone()
        conn.close()

        if film:
            return jsonify(dict(film))
        else:
            return jsonify({'error': 'Фильм не найден'}), 404
    elif request.method == 'PUT':
        name = request.form.get('name')
        genre = request.form.get('genre')
        description = request.form.get('description')
        site = request.form.get('site')
        image = request.files.get('image')

        conn = get_db_connection()
        cursor = conn.cursor()

        if image and allowed_file(image.filename):
            filename = secure_filename(image.filename)
            image_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
            image.save(image_path)
            cursor.execute("""
                UPDATE films
                SET name = ?, description = ?, photo_status = 1, photo_id = ?, activate = 1, genre = ?, site = ?
                WHERE id = ?
            """, (name, description, filename, genre, site, id))
        else:
            cursor.execute("""
                UPDATE films
                SET name = ?, description = ?, activate = 1, genre = ?, site = ?
                WHERE id = ?
            """, (name, description, genre, site, id))

        conn.commit()
        conn.close()

        # Отправка уведомления в канал логов
        bot.send_message(logs, f"Обновлен фильм:\nНазвание: {name}\nЖанр: {genre}\nКод: {id}")

        socketio.emit('notification', {'message': f'Фильм "{name}" обновлен. Код: {id}', 'type': 'success'})
        return jsonify({'message': 'Фильм успешно обновлен'})

@socketio.on('connect')
def handle_connect():
    get_films()
    get_users()

@socketio.on('delete_film')
def delete_film(id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT name FROM films WHERE id = ?", (id,))
    film = cursor.fetchone()
    if film:
        film_name = film['name']
        cursor.execute("DELETE FROM films WHERE id = ?", (id,))
        conn.commit()
        conn.close()
        
        # Отправка уведомления в канал логов
        bot.send_message(logs, f"Удален фильм:\nНазвание: {film_name}\nКод: {id}")
        
        socketio.emit('notification', {'message': f'Фильм "{film_name}" удален. Код: {id}', 'type': 'info'})
        get_films()
    else:
        conn.close()
        socketio.emit('notification', {'message': f'Фильм с кодом {id} не найден', 'type': 'error'})

@socketio.on('get_films')
def get_films():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM films ORDER BY id DESC")
    films = [dict(row) for row in cursor.fetchall()]
    conn.close()
    socketio.emit('update_films', films)

@socketio.on('get_users')
def get_users():
    conn = get_db_connection('users.db')
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM users ORDER BY id DESC")
    users = [dict(row) for row in cursor.fetchall()]
    conn.close()
    socketio.emit('update_users', users)

@app.route('/api/users', methods=['GET'])
@login_required
def get_users_api():
    conn = get_db_connection('users.db')
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM users ORDER BY id DESC")
    users = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return jsonify(users)

@app.route('/api/user/<int:id>/toggle-admin', methods=['POST'])
@login_required
def toggle_admin(id):
    conn = get_db_connection('users.db')
    cursor = conn.cursor()
    cursor.execute("SELECT admin, name FROM users WHERE id = ?", (id,))
    user = cursor.fetchone()
    if user:
        new_status = 0 if user['admin'] else 1
        cursor.execute("UPDATE users SET admin = ? WHERE id = ?", (new_status, id))
        conn.commit()
        conn.close()
        
        # Отправка уведомления в канал логов
        status_text = "выдан статус админа" if new_status else "снят статус админа"
        bot.send_message(logs, f"Пользователю {user['name']} (ID: {id}) {status_text}")
        
        socketio.emit('notification', {'message': f'Статус пользователя {user["name"]} изменен на {"админ" if new_status else "пользователь"}', 'type': 'success'})
        return jsonify({'message': f'Статус пользователя изменен на {"админ" if new_status else "пользователь"}'})
    else:
        conn.close()
        return jsonify({'error': 'Пользователь не найден'}), 404

@app.route('/api/user/<int:id>/ban', methods=['POST'])
@login_required
def ban_user(id):
    conn = get_db_connection('users.db')
    cursor = conn.cursor()
    cursor.execute("SELECT name FROM users WHERE id = ?", (id,))
    user = cursor.fetchone()
    if user:
        cursor.execute("UPDATE users SET banned = 1 WHERE id = ?", (id,))
        conn.commit()
        conn.close()
        
        # Отправка уведомления в канал логов
        bot.send_message(logs, f"Пользователь {user['name']} (ID: {id}) забанен")
        
        socketio.emit('notification', {'message': f'Пользователь {user["name"]} забанен', 'type': 'warning'})
        return jsonify({'message': 'Пользователь забанен'})
    else:
        conn.close()
        return jsonify({'error': 'Пользователь не найден'}), 404

def allowed_file(filename):
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

@app.route('/static/uploads/<filename>')
def uploaded_file(filename):
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)

def run_flask():
    socketio.run(app, host='0.0.0.0', port=5000, debug=False, use_reloader=False)

if __name__ == '__main__':
    flask_thread = threading.Thread(target=run_flask)
    flask_thread.start()
    
    while True:
        try:
            bot.polling(none_stop=True, interval=1)
        except ApiTelegramException as e:
            print(f"Telegram API error: {e}")
            time.sleep(10)
        except Exception as e:
            print(f"Error in bot polling: {e}")
            time.sleep(10)

