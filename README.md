# NetStitch Automation Platform

NetStitch is an enterprise-grade Network Automation and Observability platform built to bridge the gap between complex network infrastructure and modern, user-friendly web interfaces. It leverages **Ansible** for declarative configuration management and provides a sleek, asynchronous web dashboard.

## Key Features

1. **VLAN Management & Automation (No-Code):** Configure VLANs directly from a web UI without touching the CLI. Uses Ansible's idempotent modules (`cisco.ios.ios_vlans`) to ensure safe state convergence.
2. **Real-Time Observability (Dashboard):** Polling mechanism dynamically pulls the real-time active VLAN states directly from the switch's running-config.
3. **Enterprise Architecture:**
   - **Backend:** Flask API using JWT token authentication and RBAC authorization.
   - **Task Queue:** Asynchronous Celery workers powered by a Redis broker, enabling non-blocking execution.
   - **Safety Limits:** Redis Mutex Distributed Locks prevent dangerous concurrency (e.g., executing changes on the same switch simultaneously).
4. **Interactive Terminal Console:** Streams execution logs live to the UI with functionality to refresh, expand to fullscreen, and download execution traces as `.txt` files.
5. **Modern Frontend UX:** Built with TailwindCSS and Jinja2 templates, featuring a dark-mode "Glassmorphism" aesthetic, real-time Ping validation on target IPs, and resilient state rehydration using LocalStorage.

---

## 🚀 Getting Started

Below are the instructions to set up and run the NetStitch platform using Docker Compose (Recommended) or as standalone services natively on a Linux machine.

### Prerequisites
- Docker and Docker Compose (if using containers).
- Redis server, Python 3.12, and Ansible (if running natively).
- A valid network target (e.g., a Cisco IOS switch configured in GNS3 or a physical sandbox) accessible via SSH from the host.

### Option A: Running with Docker Compose (Recommended)

Docker Compose abstracts away the complexity of managing Redis, Celery, and Flask simultaneously.

1. **Clone the repository and enter the directory.**
2. **Configure your inventory:** Edit the `inventory/hosts.ini` to point to your actual Switch IP address and update the SSH credentials (`ansible_user`, `ansible_password`).
3. **Start the environment:**
   ```bash
   docker-compose up -d --build
   ```
4. **Access the application:** Open your browser and navigate to `http://localhost:5000`. Wait for the Celery container to finish provisioning.

To monitor the background execution logs:
```bash
docker-compose logs -f celery
docker-compose logs -f web
```

### Option B: Running Natively on Linux

If you prefer to run the services without Docker, follow these steps:

1. **Install and start Redis:**
   ```bash
   sudo apt update && sudo apt install redis-server -y
   sudo systemctl start redis-server
   ```
2. **Create a Python Virtual Environment:**
   ```bash
   python3 -m venv venv
   source venv/bin/activate
   pip install -r requirements.txt
   ```
3. **Use the Start Script:**
   The repository includes a helper script `start.sh` which cleanly boots the Flask and Celery tasks in the background using `nohup`.
   ```bash
   chmod +x start.sh
   ./start.sh
   ```
   *Logs will be written to `flask.log` and `celery.log` in the root directory.*

---

## 🛠 Project Structure

- `app.py`: Flask entry point handling routes, JWT middlewares, database initialization, and API logic.
- `tasks.py`: Celery tasks managing Ansible execution subprocesses and parsing terminal `stdout` status.
- `models.py`: SQLAlchemy database models (User roles and AuditLogs).
- `playbooks/`: Ansible YAML playbooks dictating the actual configuration scripts pushed to Cisco IOS.
- `inventory/hosts.ini`: The Ansible static inventory holding target host IP definitions and connection variables.
- `templates/stitch/`: Contains Jinja2 HTML templates (`base.html`, `dashboard.html`, `manage.html`, `login.html`) structured with TailwindCSS.

## Security Warning
This projected is configured to operate in a lab/educational context. **DO NOT** use the hardcoded `hosts.ini` SSH passwords or default JWT Secret Keys in a production environment. Please integrate with Ansible Automation Platform Credentials (or Vault) and store secrets in environment variables appropriately.
