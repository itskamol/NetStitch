from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, timezone
import json

db = SQLAlchemy()

class User(db.Model):
    __tablename__ = 'users'
    
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    # Parolni ASLO ochiq saqlamaymiz, faqat Hash saqlanadi
    password_hash = db.Column(db.String(256), nullable=False)
    
    # RBAC (Role-Based Access Control) uchun ustun
    role = db.Column(db.String(20), nullable=False, default='junior')
    
    def set_password(self, password):
        """Parolni Werkzeug orqali xavfsiz Hash qiladi"""
        self.password_hash = generate_password_hash(password)
        
    def check_password(self, password):
        """Kiritilgan parolni bazadagi Hash bilan solishtiradi"""
        return check_password_hash(self.password_hash, password)

class AuditLog(db.Model):
    __tablename__ = 'audit_logs'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    target_ip = db.Column(db.String(50), nullable=False)
    action = db.Column(db.String(200), nullable=False)
    
    # payload orqali Ansible'ga qanday parametrlar ketganini yozamiz
    payload = db.Column(db.Text, nullable=True)
    status = db.Column(db.String(50), nullable=False)
    timestamp = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    # Qidiruvni osonlashtirish uchun Relation
    user = db.relationship('User', backref=db.backref('audit_logs', lazy=True))


def create_initial_admin(app):
    """
    Tizim ilk bor ishga tushganda, agar admin yo'q bo'lsa, uni yaratib beradi.
    Shu orqali keyinchalik tizimga kirish mumkin bo'ladi.
    """
    with app.app_context():
        # Jadvallarni yaratish
        db.create_all()
        
        # Admin mavjudligini tekshirish
        admin_user = User.query.filter_by(username='admin').first()
        
        if not admin_user:
            admin_user = User(username='admin', role='admin')
            # Parolni xavfsiz Hash orqali o'rnatamiz
            admin_user.set_password('Admin123!')
            
            db.session.add(admin_user)
            db.session.commit()
            print("[\u2713] Dastlabki System Admin foydalanuvchisi muvaffaqiyatli yaratildi!")
