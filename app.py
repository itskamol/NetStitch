import os
import jwt
from functools import wraps
from datetime import datetime, timedelta, timezone
from dotenv import load_dotenv

import ipaddress
import re
from flask import Flask, request, jsonify, render_template, make_response
from redis.exceptions import ConnectionError as RedisConnectionError
from tasks import create_vlan_task, celery_app
from kombu.exceptions import OperationalError
from models import db, User, create_initial_admin

# .env faylini o'qiymiz
load_dotenv()

app = Flask(__name__)

# Baza (SQLite) va Secret Key konfiguratsiyasi
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///network_automation.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

# QAT'IY QOIDA: SECRET_KEY ni .env dan olamiz! Hardcode QILMAYMIZ!
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY')
if not app.config['SECRET_KEY']:
    raise ValueError("FATAL ERROR: SECRET_KEY muhit o'zgaruvchisi topilmadi!")

db.init_app(app)

# Baza jadvallarini va bitta boshlang'ich adminni yaratib beruvchi chaqiruv
create_initial_admin(app)

# ================= MIDDLEWARE (Gatekeeper / Qorovul) =================
def token_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        # Header'dan emas, xavfsiz COOKIE qutisidan o'qiymiz
        token = request.cookies.get('access_token')

        if not token:
            return jsonify({'error': '401 Unauthorized: Ruxsatnoma (Cookie) topilmadi!'}), 401
            
        try:
            # Tokenni HM256 va SECRET_KEY orqali tekshiramiz. Payload olinadi.
            data = jwt.decode(token, app.config['SECRET_KEY'], algorithms=["HS256"])
            current_user = User.query.get(data['user_id'])
            
            if not current_user:
                return jsonify({'error': '401 Unauthorized: Bunday foydalanuvchi bazada yo\'q!'}), 401
                
        except jwt.ExpiredSignatureError:
            # Token muddati o'tgan
            return jsonify({'error': '401 Unauthorized: Token eskirgan (ExpiredSignatureError). Iltimos qayta login qiling!'}), 401
        except jwt.InvalidTokenError:
            # Tokenqalbakilashtirilgan yoki buzilgan
            return jsonify({'error': '401 Unauthorized: Yaroqsiz yoki qalbakilashtirilgan token (InvalidTokenError)!'}), 401
            
        # Hammasi joyida bo'lsa f ni chaqirib, current_user ni berib yuboramiz
        return f(current_user, *args, **kwargs)
    return decorated


def require_role(role_name):
    """
    Parametr qabul qiluvchi Custom Decorator.
    Tizimga kirgan userning ro'lini tekshiradi.
    """
    def decorator(f):
        @wraps(f) # Endpint ismlari (__name__) chalkashib ketmasligi uchun shart!
        def decorated_function(current_user, *args, **kwargs):
            # current_user bu @token_required dan kelgan obyekt
            if current_user.role != role_name:
                return jsonify({'error': f'403 Forbidden: Bu amalni bajarish uchun {role_name} huquqi talab qilinadi!'}), 403
            
            # Agar ro'li to'g'ri kelsa, asl funksiyani davom ettiramiz
            return f(current_user, *args, **kwargs)
        return decorated_function
    return decorator


# ================= LOGIN ENDPOINT =================
@app.route('/api/login', methods=['POST'])
def login():
    auth = request.json
    if not auth or not auth.get('username') or not auth.get('password'):
        return jsonify({'error': 'Username and password required'}), 400

    user = User.query.filter_by(username=auth.get('username')).first()

    # Hash qilingan parolni tekshiramiz
    if not user or not user.check_password(auth.get('password')):
        return jsonify({'error': 'Login yoki parol xato!'}), 401

    # Token yasaladi: Payload(user_id, role) + Expiration(1 soat)
    token = jwt.encode({
        'user_id': user.id,
        'role': user.role,
        'exp': datetime.now(timezone.utc) + timedelta(hours=1)
    }, app.config['SECRET_KEY'], algorithm="HS256")

    # Xavfsiz Cookie yaratamiz: CSRF va XSS himoyalari bilan
    resp = make_response(jsonify({'message': 'Muvaffaqiyatli kirdi!'}))
    is_production = os.environ.get('ENV') == 'production'
    resp.set_cookie(
        'access_token', token, 
        httponly=True,           # Javascript o'qiy olmaydi (XSS ga qarshi)
        secure=is_production,    # HTTPS talabi (Lokal development muhitida xato bermasligi uchun)
        samesite='Strict',       # Boshqa saytdan kelgan Requestga qo'shilmaydi (CSRF ga qarshi)
        max_age=3600             # Expiration (1 soat)
    )
    
    return resp, 200

# ================= FRONTEND ROUTES =================
@app.route('/')
def index():
    # Sahifa yangilanganda qayta login ekraniga tushmasligi uchun tekshiramiz
    token = request.cookies.get('access_token')
    
    if token:
        try:
            jwt.decode(token, app.config['SECRET_KEY'], algorithms=["HS256"])
            from flask import redirect, url_for
            return redirect(url_for('dashboard'))
        except:
            pass # Yaroqsiz token 
            
    return render_template('stitch/login.html')

@app.route('/dashboard')
@token_required
def dashboard(current_user):
    return render_template('stitch/dashboard.html', user=current_user)

@app.route('/management')
@token_required
def management(current_user):
    return render_template('stitch/manage.html', user=current_user)

@app.route('/logout')
def logout():
    from flask import redirect, url_for
    resp = make_response(redirect(url_for('index')))
    resp.delete_cookie('access_token')
    return resp

@app.route('/api/create-vlan', methods=['POST'])
@token_required # 1-ishlaydi: Pasport tekshiriladi
@require_role('admin') # 2-ishlaydi: Viza ro'li tekshiriladi
def create_vlan(current_user): # Current_user middleware dan keladi
    data = request.json
    if not data:
        return jsonify({"error": "No JSON data provided"}), 400

    target_ip = data.get('target_ip')
    vlan_id = data.get('vlan_id')
    vlan_name = data.get('vlan_name')

    # ========== Input Validation ==========
    try:
        ipaddress.ip_address(target_ip)
    except ValueError:
        return jsonify({"error": "Invalid IP address"}), 400

    try:
        vlan_id = int(vlan_id)
        if not (1 <= vlan_id <= 4094):
            raise ValueError
    except (ValueError, TypeError):
        return jsonify({"error": "VLAN ID must be an integer between 1 and 4094"}), 400

    if not vlan_name or not re.match(r'^[a-zA-Z0-9_-]+$', vlan_name):
        return jsonify({"error": "Invalid VLAN name. Use only alphanumeric characters, dashes, and underscores."}), 400

    # ========== Task Dispatching & Broker Failure Handling ==========
    try:
        # User ID ni Celery ga Serialization uchun faqat SODDA INT holida uzatamiz (ORM Obyektmas!!)
        task = create_vlan_task.delay(target_ip, vlan_id, vlan_name, current_user.id)
        return jsonify({
            "message": "Task accepted", 
            "task_id": task.id, 
            "initiated_by": current_user.username
        }), 202
    
    except (RedisConnectionError, OperationalError, ConnectionRefusedError) as e:
        return jsonify({
            "error": "503 Service Unavailable: Navbat tizimi hozirda ishlamayapti",
            "details": str(e)
        }), 503
    except Exception as e:
        return jsonify({"error": "Internal Server Error", "details": str(e)}), 500


@app.route('/api/vlans', methods=['GET'])
@token_required
def get_vlans(current_user):
    target_ip = request.args.get('target_ip', '192.168.1.10')
    if not target_ip:
        return jsonify({"error": "target_ip parameter is required"}), 400
        
    import json
    from tasks import redis_client, get_vlans_task
    
    # 1. Keshdan o'qishga harakat qilamiz
    cached_data = redis_client.get(f"cache:vlans:{target_ip}")
    if cached_data:
        return jsonify({
            "status": "SUCCESS", 
            "source": "cache", 
            "data": json.loads(cached_data)
        }), 200
        
    # 2. Agar keshda yo'q bo'lsa (yoki invalidation bo'lgan bo'lsa), Task'ga beramiz
    try:
        task = get_vlans_task.delay(target_ip, current_user.id)
        return jsonify({"status": "PENDING", "task_id": task.id}), 202
    except Exception as e:
        return jsonify({"error": str(e)}), 503

@app.route('/api/ping', methods=['GET'])
@token_required
def ping_device(current_user):
    target_ip = request.args.get('target_ip', '192.168.1.10')
    import subprocess
    from tasks import redis_client
    
    # Keshlashtirish orqali tarmoqni ICMP to'fonidan qutqaramiz
    cached_status = redis_client.get(f"ping:{target_ip}")
    if cached_status:
        return jsonify({"status": cached_status.decode('utf-8')}), 200
        
    try:
        # Ping: 1 ta paket (-c 1), maksimal 1 soniya kutish (-W 1)
        result = subprocess.run(["ping", "-c", "1", "-W", "1", target_ip], capture_output=True)
        status = "online" if result.returncode == 0 else "offline"
    except Exception:
        status = "offline"
        
    # Natijani 10 soniya ushlab turamiz
    redis_client.setex(f"ping:{target_ip}", 10, status)
    return jsonify({"status": status}), 200


@app.route('/api/task-status/<task_id>', methods=['GET'])
def task_status(task_id):
    try:
        # Get celery async result
        result = celery_app.AsyncResult(task_id)
        response = {
            "state": result.state,
        }
        
        if result.state == 'SUCCESS':
            response['result'] = result.result
        elif result.state == 'FAILURE':
            response['error'] = str(result.info)
            
        return jsonify(response), 200
        
    except Exception as e:
         return jsonify({"error": "Failed to fetch task status", "details": str(e)}), 500

if __name__ == '__main__':
    # Debug mode is for development only
    # DB yaratilishiga xatolik bo'lmasligi uchun context ichida olamiz
    with app.app_context():
        pass
    app.run(host='0.0.0.0', port=5000, debug=True)
