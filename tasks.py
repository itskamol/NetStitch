import subprocess
import json
from celery import Celery
import redis
from models import db, AuditLog
from dotenv import load_dotenv

load_dotenv()

# Redis configuration from environment variables (Defaults to localhost for local dev)
import os
REDIS_HOST = os.environ.get('REDIS_HOST', 'localhost')
REDIS_URL = os.environ.get('REDIS_URL', f'redis://{REDIS_HOST}:6379/0')

# Redis client for our Distributed Lock (Mutex)
redis_client = redis.Redis(host=REDIS_HOST, port=6379, db=1)

celery_app = Celery(
    'tasks',
    broker=REDIS_URL,
    backend=REDIS_URL
)

@celery_app.task(bind=True, max_retries=10, default_retry_delay=5)
def create_vlan_task(self, target_ip, vlan_id, vlan_name, user_id):
    """
    Asynchronous task to run Ansible Playbook for creating VLAN.
    """
    # Kechikishlarsiz Flask'ning Context'ini Celery bilan bog'lash uchun ichkaridan import (Circular Import oldini olish)
    import sys
    import os
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    if BASE_DIR not in sys.path:
        sys.path.append(BASE_DIR)
        
    from app import app
    
    # 1. Define Lock Key specific to target Switch IP
    lock_key = f"lock:cisco:{target_ip}"
    
    # 2. TTL (Time-To-Live). EX=60 seconds means if OS kills worker (OOM) 
    # or worker crashes, the lock will melt away after 60s, preventing DEADLOCK.
    lock_timeout = 60 

    # 3. Acquire Distributed Lock (SET NX EX)
    acquired = redis_client.set(lock_key, "LOCKED", nx=True, ex=lock_timeout)

    if not acquired:
        # 4. If locked, back off and retry later using Celery's built-in Retry Exception
        raise self.retry(exc=Exception(f"Device {target_ip} is currently busy (Config Lock). Retrying..."))

    try:
        # 5. OS-level Subprocess Execution with safety (List instead of shell=True)
        extra_vars = json.dumps({
            "target_ip": target_ip,
            "vlan_id": vlan_id,
            "vlan_name": vlan_name
        })

        ansible_command = [
            "/home/user/ansibale/venv/bin/ansible-playbook", 
            "-i", "inventory/hosts.ini", 
            "playbooks/create_vlan.yml",
            "--extra-vars", extra_vars
        ]
        
        import os
        env = os.environ.copy()
        env["ANSIBLE_DEPRECATION_WARNINGS"] = "False"
        env["ANSIBLE_HOST_KEY_CHECKING"] = "False"

        # Execute Ansible
        # Timeout is 50s. It MUST be smaller than the Lock TTL (60s) to guarantee
        # that the process doesn't outlive its lock window.
        process = subprocess.run(
            ansible_command,
            capture_output=True,
            text=True,
            timeout=50,
            env=env
        )

        # Har doim Ansible std-out'dan haqiqiy bajarilish (PLAY RECAP) statusini tekshiramiz
        output_text = process.stdout + (process.stderr or "")
        
        # Check for explicitly skipped hosts or target IP mismatch (False Positives)
        if "skipping: no hosts matched" in output_text or "Could not match supplied host pattern" in output_text:
            raise Exception(f"Playbook xatosi (Host Topilmadi): Ushbu IP manzil ({target_ip}) ro'yxatda yo'q yoki unga ulanib bo'lmaydi.\n{output_text}")

        if process.returncode != 0:
            is_fatal = any(not line.lstrip().startswith('[WARNING]') and line.strip() for line in output_text.splitlines())
            if is_fatal:
                raise Exception(f"Ansible Execution Failed: \n{output_text}")

        # Agar ReturnCode 0 bo'lsa ham, Unreachable (Ulanib bo'lmadi) yuz bersa xato deymiz
        import re
        if re.search(r'unreachable=[1-9]', output_text) or re.search(r'failed=[1-9]', output_text):
            raise Exception(f"Playbook xatosi (Unreachable or Failed): \n{output_text}")

        # ✅ Flask App kontektiga bog'lanib SQL Audit Logga yozamiz
        with app.app_context():
            success_log = AuditLog(
                user_id=user_id,
                target_ip=target_ip,
                action=f"CREATE_VLAN_{vlan_id}",
                payload=extra_vars,
                status="SUCCESS"
            )
            db.session.add(success_log)
            db.session.commit()

        # 🧹 CACHE INVALIDATION (Keshni tozalash qoidasi)
        # Baza bilan sinxronizatsiya: Tizim o'zgargach, zudlik bilan eskirgan keshni yirtib tashlaymiz
        redis_client.delete(f"cache:vlans:{target_ip}")

        return {
            "status": "VLAN Created",
            "device": target_ip, 
            "vlan_id": vlan_id, 
            "stdout": process.stdout
        }
        
    except subprocess.TimeoutExpired as e:
        with app.app_context():
            db.session.add(AuditLog(user_id=user_id, target_ip=target_ip, action=f"CREATE_VLAN_{vlan_id}", status="TIMEOUT"))
            db.session.commit()
        raise Exception(f"Ansible process timed out for {target_ip} after 50s.")
    except Exception as e:
        with app.app_context():
            db.session.add(AuditLog(user_id=user_id, target_ip=target_ip, action=f"CREATE_VLAN_{vlan_id}", status="FAILURE", payload=str(e)))
            db.session.commit()
        raise
    finally:
        # 6. Always release the lock when done, no matter if success or failure.
        redis_client.delete(lock_key)

@celery_app.task(bind=True, max_retries=3, default_retry_delay=5)
def get_vlans_task(self, target_ip, user_id):
    """
    Switch'dan VLANlar ro'yxatini yengil buyruq bilan o'qib kelish
    """
    from app import app
    import json
    import re
    import subprocess
    
    try:
        import os
        env = os.environ.copy()
        env["ANSIBLE_DEPRECATION_WARNINGS"] = "False"
        env["ANSIBLE_HOST_KEY_CHECKING"] = "False"

        # Haqiqiy Ansible buyrug'i (ad-hoc command), venv ichidan chaqiramiz
        process = subprocess.run(
            [
                "/home/user/ansibale/venv/bin/ansible", "all", "-i", f"{target_ip},", 
                "-c", "network_cli", "-u", "admin", "-m", "cisco.ios.ios_command", 
                "-a", 'commands="show vlan brief"', "-e", "ansible_network_os=ios"
            ],
            capture_output=True, text=True, timeout=30, env=env
        )
        
        # Switch o'chgan bo'lsa yoki xato (Faqatgina [WARNING] bo'lmasa)
        if process.returncode != 0:
            error_output = process.stderr if process.stderr else process.stdout
            # Agar output faqat [WARNING] lardan iborat bo'lmasa, uni haqiqiy xato deymiz
            is_fatal = any(not line.startswith('[WARNING]') and line.strip() for line in error_output.splitlines())
            if is_fatal:
                raise Exception(f"Failed to fetch VLANs: {error_output}")

        # STDOUT'dan ma'lumotlarni Regex yordamida tozalash va ajratib olish
        vlans = []
        for line in process.stdout.splitlines():
            # Agar qator warning bilan boshlansa, uni garangsib o'qiymiz
            if line.strip().startswith('[WARNING]'):
                continue
                
            # Standard Cisco IOS show vlan brief qatorini ushlash: <id> <name> <status> [ports]
            match = re.match(r'^(\d+)\s+(.+?)\s+(active|act/unsup|suspended)\s*(.*)', line)
            if match:
                vlans.append({
                    'vid': match.group(1),
                    'name': match.group(2).strip(),
                    'status': match.group(3).strip(),
                    'ports': match.group(4).strip()
                })
        
        # Muvaffaqiyatli ma'lumotni keshga (Redis) 30 soniyaga saqlaymiz!
        redis_client.setex(f"cache:vlans:{target_ip}", 30, json.dumps(vlans))
        
        with app.app_context():
            db.session.add(AuditLog(user_id=user_id, target_ip=target_ip, action="READ_VLANS", status="SUCCESS"))
            db.session.commit()
            
        return {
            "status": "SUCCESS",
            "data": vlans
        }
        
    except Exception as e:
        with app.app_context():
            db.session.add(AuditLog(user_id=user_id, target_ip=target_ip, action="READ_VLANS", status="FAILURE", payload=str(e)))
            db.session.commit()
        raise
