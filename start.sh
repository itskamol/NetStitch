#!/bin/bash

# ==============================================================================
# Enterprise Network Automation - Startup Script
# ==============================================================================
# Ushbu skript loyihani izolyatsiyalangan mantiq (Virtual Environment) orqali
# xavfsiz ishlatish uchun barcha kerakli xizmatlarni (Redis, Celery, Flask)
# tartibli tarzda ishga tushiradi.

echo ">>> Tizimni tozalash va eski jarayonlarni to'xtatish..."
pkill -f 'celery worker' || true
pkill -f 'flask run' || true
redis-cli flushall || echo "Redis bilan aloqa yo'q, lekin skript davom etadi."
echo ">>> Eski xizmatlar to'xtatildi."

echo ""
echo ">>> Muhit o'zgaruvchilarini (Virtual Environment) yuklash..."
source venv/bin/activate
export PYTHONPATH=$PYTHONPATH:$(pwd)
echo ">>> PYTHONPATH sozlangan o'rnashuv: $PYTHONPATH"

echo ""
echo ">>> Xizmatlarni orqa fonda (Background) ishga tushirish..."

# 1. Celery Network Worker
echo ">>> 1) Celery Dvigotelini ishga tushirish (logs: celery.log)"
nohup celery -A tasks.celery_app worker --loglevel=info > celery.log 2>&1 &

# 2. Flask API & Web UI Server
echo ">>> 2) Flask Web API ni ishga tushirish (0.0.0.0:5000, logs: flask.log)"
nohup flask run --host=0.0.0.0 > flask.log 2>&1 &

echo ""
echo "=============================================================================="
echo "✅ Tizim faol! Barcha xizmatlar orqa fonda ishga tushirildi."
echo "🌐 URL: http://localhost:5000 (yoki tarmoq IP)"
echo ""
echo "Zarurat bo'lsa durnallarni (logs) kuzatish uchun quyidagi buyruqlarni ishlating:"
echo "   tail -f flask.log"
echo "   tail -f celery.log"
echo "=============================================================================="
