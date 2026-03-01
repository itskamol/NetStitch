document.addEventListener('DOMContentLoaded', () => {
    // DOM Elements - Login
    const loginForm = document.getElementById('login-form');
    const loginSection = document.getElementById('login-section');
    const loginBtn = document.getElementById('login-btn');
    const appTitle = document.getElementById('app-title');
    const appDesc = document.getElementById('app-desc');

    // DOM Elements - VLAN & Dashboard
    const vlanSection = document.getElementById('vlan-section');
    const form = document.getElementById('vlan-form');
    const submitBtn = document.getElementById('submit-btn');

    // Terminal
    const terminal = document.getElementById('fake-terminal');
    const logStatus = document.getElementById('log-status');

    // Ping
    const pingDot = document.getElementById('ping-dot');
    const deviceStatus = document.getElementById('device-status');

    // ---------------- LOGIC: INIT SPA STATE ----------------
    if (document.body.dataset.loggedIn === 'true') {
        loginSection.style.display = 'none';
        vlanSection.style.display = 'block';
        document.querySelector('.container').classList.add('wide');
        appTitle.textContent = 'Network Operations Center';
        appDesc.textContent = 'Command and Control Dashboard';
        
        setTimeout(() => {
            const targetIp = document.getElementById('target_ip')?.value;
            if(targetIp) {
                fetchVlans(targetIp);
                startPingLoop(targetIp);
            }
        }, 100);
    }

    // ---------------- LOGIC: LOGIN POST ----------------
    if (loginForm) {
        loginForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            
            loginBtn.disabled = true;
            loginBtn.innerHTML = '<div class="spinner-small" style="display:inline-block;"></div> Kirilmoqda...';

            const payload = {
                username: document.getElementById('username').value,
                password: document.getElementById('password').value
            };

            try {
                const response = await fetch('/api/login', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(payload)
                });

                const data = await response.json();

                if (!response.ok) {
                    throw new Error(data.error || 'Server error');
                }

                // Muvaffaqiyatli kirdi! UI ni o'zgartiramiz
                loginSection.style.display = 'none';
                vlanSection.style.display = 'block';
                document.querySelector('.container').classList.add('wide');
                appTitle.textContent = 'Network Operations Center';
                appDesc.textContent = 'Command and Control Dashboard';
                
                // Dastlabki yuklashlar (Ping va VLANlar)
                setTimeout(() => {
                    const targetIp = document.getElementById('target_ip')?.value;
                    if(targetIp) {
                        fetchVlans(targetIp);
                        startPingLoop(targetIp);
                    }
                }, 300);

            } catch (error) {
                alert(`Xatolik: ${error.message}`);
                loginBtn.disabled = false;
                loginBtn.innerHTML = 'TIZIMGA KIRISH';
            }
        });
    }

    // ---------------- LOGIC: PING LOOP ----------------
    let pingInterval;
    function startPingLoop(ip) {
        checkPing(ip); // Invoke immediately
        if(pingInterval) clearInterval(pingInterval);
        pingInterval = setInterval(() => checkPing(ip), 10000); // 10 seconds background ping
    }

    async function checkPing(ip) {
        try {
            const response = await fetch(`/api/ping?target_ip=${ip}`, { credentials: 'include' });
            if (response.ok) {
                const data = await response.json();
                if (data.status === 'online') {
                    pingDot.className = 'dot green';
                    deviceStatus.textContent = `Connected: ${ip}`;
                    deviceStatus.style.color = '#10b981';
                    submitBtn.disabled = false;
                } else {
                    pingDot.className = 'dot red';
                    deviceStatus.textContent = `Offline/Unreachable: ${ip}`;
                    deviceStatus.style.color = '#ef4444';
                    submitBtn.disabled = true;
                }
            } else {
                 throw new Error("HTTP Error");
            }
        } catch(e) {
            pingDot.className = 'dot red';
            deviceStatus.textContent = 'Connection Error Check Console';
            deviceStatus.style.color = '#ef4444';
            submitBtn.disabled = true;
        }
    }

    // ---------------- LOGIC: TERMINAL STREAMING ----------------
    let terminalQueue = [];
    let isTyping = false;

    function streamToTerminal(text) {
        terminalQueue.push(text);
        if (!isTyping) {
            processTerminalQueue();
        }
    }

    function processTerminalQueue() {
        if (terminalQueue.length === 0) {
            isTyping = false;
            return;
        }
        isTyping = true;
        const text = terminalQueue.shift();
        terminal.innerHTML += '<br><span style="color:#64748b;">></span> ';
        
        let i = 0;
        function typeWriter() {
            if (i < text.length) {
                terminal.innerHTML += text.charAt(i);
                i++;
                // Hacker scroll effect (keep terminal anchored to bottom)
                terminal.parentElement.scrollTop = terminal.parentElement.scrollHeight;
                setTimeout(typeWriter, 15); // Typewriter speed
            } else {
                setTimeout(processTerminalQueue, 50); // Keyingi so'zga o'tish
            }
        }
        typeWriter();
    }

    function updateLogStatus(status, color) {
        if (logStatus) {
            logStatus.textContent = status;
            logStatus.style.color = color || '#64748b';
        }
    }

    // ---------------- LOGIC: VLAN FORM (WRITE) ----------------
    if (form) {
        form.addEventListener('submit', async (e) => {
            e.preventDefault();
            
            // LIFT MANTIQI (To'sib qo'yish v greceful block)
            submitBtn.disabled = true;
            submitBtn.innerHTML = '⏳ Bajarilmoqda...';
            updateLogStatus('RUNNING', '#f59e0b');
            terminal.innerHTML = '<span style="color:#10b981;">--- NEW TASK INITIALIZED ---</span>';
            streamToTerminal('Initializing Ansible Playbook for VLAN Configuration...');

            const payload = {
                target_ip: document.getElementById('target_ip').value,
                vlan_id: document.getElementById('vlan_id').value,
                vlan_name: document.getElementById('vlan_name').value
            };

            try {
                // 1. Initial POST request
                const response = await fetch('/api/create-vlan', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    credentials: 'include',
                    body: JSON.stringify(payload)
                });

                const data = await response.json();

                if (!response.ok) throw new Error(data.error || 'Server xatosi ro`y berdi.');

                streamToTerminal(`Task dispatched to queue (Queue ID: ${data.task_id.substring(0,8)}...)`);
                
                // 2. Start Smart Polling
                pollTaskStatus(data.task_id, 2000, 1);

            } catch (error) {
                streamToTerminal(`[FATAL] ${error.message}`);
                updateLogStatus('FAILED', '#ef4444');
                resetButton();
            }
        });
    }

    /**
     * Smart Polling Logic with Graceful UI Degradation
     */
    async function pollTaskStatus(taskId, interval, attempt = 1) {
        const MAX_ATTEMPTS = 25; 
        
        if (attempt > MAX_ATTEMPTS) {
            streamToTerminal('[ERROR]: Server javob bermadi (Timeout). Vazifa orqa fonda ishlashda davom etyapti.');
            updateLogStatus('TIMEOUT', '#ef4444');
            resetButton();
            // Jadvalni baribir bir yangilab yuboramiz (Read cache update)
            if(document.getElementById('target_ip')) fetchVlans(document.getElementById('target_ip').value);
            return; 
        }

        try {
            const response = await fetch(`/api/task-status/${taskId}`, { credentials: 'include' });
            
            if (!response.ok) {
                // Network Error 500, Gracefully throw to catch block!
                throw new Error(`Server uzilishi (HTTP ${response.status}) - API Error emas, Greceful catch!`);
            }

            const data = await response.json();

            if (data.state === 'SUCCESS') {
                streamToTerminal('[SUCCESS] PLAY RECAP: ok=1 changed=1 unreachable=0 failed=0.');
                streamToTerminal('Configuration applied securely on targeted switch.');
                updateLogStatus('COMPLETED', '#10b981');
                resetButton();
                // ✅ Keshlash Invalidatsiya bo'lgani uchun, Read qatlamini yangilaymiz!
                if(document.getElementById('target_ip')) fetchVlans(document.getElementById('target_ip').value);
                return;
            } else if (data.state === 'FAILURE') {
                streamToTerminal(`[PLAYBOOK FAILED]: ${data.error}`);
                updateLogStatus('FAILED', '#ef4444');
                resetButton();
                return;
            }

            // Interactive logging for standard users
            if(attempt === 2) streamToTerminal('Executing task payload on worker node...');
            if(attempt === 4) streamToTerminal('Acquiring Redis Mutex Lock for target switch to prevent collisions...');
            
            const nextInterval = Math.min(interval * 2, 8000);
            setTimeout(() => pollTaskStatus(taskId, nextInterval, attempt + 1), interval);

        } catch (error) {
            // Graceful degrading! Do not show giant red error.
            streamToTerminal(`[WARN] Tarmoq so'rovi ushlanib qoldi. Kutish rejimi davom etmoqda...`);
            const nextInterval = Math.min(interval * 2, 8000);
            setTimeout(() => pollTaskStatus(taskId, nextInterval, attempt + 1), interval);
        }
    }

    function resetButton() {
        submitBtn.disabled = false;
        submitBtn.textContent = 'VLAN YARATISH';
    }

    // ---------------- LOGIC: DATA TABLE (DASHBOARD OBSERVABILITY) ----------------
    const vlansTableBody = document.getElementById('vlans-table-body');
    const refreshVlansBtn = document.getElementById('refresh-vlans-btn');

    if (refreshVlansBtn) {
        refreshVlansBtn.addEventListener('click', (e) => {
             e.preventDefault();
             if(document.getElementById('target_ip')) {
                 fetchVlans(document.getElementById('target_ip').value);
             }
        });
    }

    async function fetchVlans(targetIp) {
        if (!targetIp || targetIp.trim() === '') {
            vlansTableBody.innerHTML = `<tr><td colspan="4" class="error-text">Switch IP manzili belgilanmagan. Iltimos IP ni kiriting.</td></tr>`;
            return;
        }
        
        vlansTableBody.innerHTML = '<tr><td colspan="4" style="text-align:center;"><div class="spinner-small" style="display:inline-block; border-top-color:#3b82f6;"></div> Yuklanmoqda...</td></tr>';
        
        try {
            const response = await fetch(`/api/vlans?target_ip=${targetIp}`, { credentials: 'include' });
            if (!response.ok) {
                const errData = await response.json().catch(() => ({}));
                throw new Error(errData.error || `HTTP ${response.status} API xatosi ro'y berdi`);
            }
            const data = await response.json();
            
            if (data.status === 'SUCCESS') {
                renderVlans(data.data);
            } else if (data.status === 'PENDING') {
                pollVlansTask(data.task_id);
            }
        } catch (e) {
            vlansTableBody.innerHTML = `<tr><td colspan="4" style="color:#ef4444;text-align:center;">Xato: ${e.message}</td></tr>`;
        }
    }
    
    async function pollVlansTask(taskId, attempt = 1) {
        if (attempt > 15) {
            vlansTableBody.innerHTML = `<tr><td colspan="4" class="error-text">Timeout. Switchdan javob yo'q.</td></tr>`;
            return;
        }
        try {
            const response = await fetch(`/api/task-status/${taskId}`, { credentials: 'include' });
            if (!response.ok) throw new Error('API xatosi');
            const data = await response.json();

            if (data.state === 'SUCCESS') {
                renderVlans(data.result.data); 
            } else if (data.state === 'FAILURE') {
                vlansTableBody.innerHTML = `<tr><td colspan="4" class="error-text">Xatolik: ${data.error || 'Qurilma ulana olmadi'}</td></tr>`;
            } else {
                setTimeout(() => pollVlansTask(taskId, attempt + 1), 2000);
            }
        } catch (e) {
            vlansTableBody.innerHTML = `<tr><td colspan="4" class="error-text">Tarmoq uzilishi</td></tr>`;
        }
    }

    function renderVlans(vlans) {
        if (!vlans || vlans.length === 0) {
            vlansTableBody.innerHTML = '<tr><td colspan="4" style="text-align:center;">VLANlar tizimda topilmadi.</td></tr>';
            return;
        }
        
        // Sorting by VLAN ID numerical order for neat UI layout
        vlans.sort((a,b) => parseInt(a.vid) - parseInt(b.vid));
        
        vlansTableBody.innerHTML = vlans.map(v => `
            <tr>
                <td>${v.vid}</td>
                <td style="font-weight:600; color:#fff;">${v.name}</td>
                <td><span class="badge ${v.status === 'active' ? 'active' : ''}">${v.status}</span></td>
                <td>${v.ports || '-'}</td>
            </tr>
        `).join('');
    }

    // ---------------- LOGIC: REFRESH STATE ----------------
    document.getElementById('refresh-btn')?.addEventListener('click', () => {
        const targetIp = document.getElementById('target_ip')?.value;
        if(targetIp) {
            fetchVlans(targetIp);
            checkPing(targetIp); // Force ping update
        }
    });

    // ---------------- LOGIC: DYNAMIC IP TYPING (DEBOUNCE) ----------------
    const targetIpInput = document.getElementById('target_ip');
    let typingsTimer;
    
    if(targetIpInput) {
        targetIpInput.addEventListener('input', (e) => {
            clearTimeout(typingsTimer); // Har bir harfda taymerni nollaymiz
            
            // Xatoni yozishdan oldin tozalab qo'yamiz (UX)
            pingDot.className = 'dot gray';
            deviceStatus.textContent = "IP Kiritilmoqda...";
            deviceStatus.style.color = '#94a3b8';

            const newIp = e.target.value.trim();
            
            // Faqat user yozishni to'xtatgach (800ms) ishga tushuramiz
            typingsTimer = setTimeout(() => {
                if (newIp) {
                     fetchVlans(newIp);
                     startPingLoop(newIp);
                } else {
                     clearInterval(pingInterval);
                     pingDot.className = 'dot gray';
                     deviceStatus.textContent = "IP Kiritilishini kutmoqda";
                     deviceStatus.style.color = '#94a3b8';
                     submitBtn.disabled = true;
                     document.getElementById('vlans-body').innerHTML = '<tr><td colspan="4" style="text-align:center;">VLANlar tizimda topilmadi.</td></tr>';
                }
            }, 800);
        });
    }

});
