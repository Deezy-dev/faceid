#!/usr/bin/env python3
"""
Development server for Fake Camera Extension
Hosts extension files and provides testing interface
Now includes subscription management system
"""

import os
import mimetypes
import json
from http.server import HTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from database import db

class ExtensionHandler(SimpleHTTPRequestHandler):
    def end_headers(self):
        # Add CORS headers for development
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        
        # Disable caching for development
        self.send_header('Cache-Control', 'no-cache, no-store, must-revalidate')
        self.send_header('Pragma', 'no-cache')
        self.send_header('Expires', '0')
        
        super().end_headers()

    def do_GET(self):
        parsed_path = urlparse(self.path)
        path = parsed_path.path
        
        # Serve root page with installation instructions
        if path == '/' or path == '/index.html':
            self.serve_index_page()
            return
        
        # Serve admin dashboard
        if path == '/admin' or path == '/admin.html':
            self.serve_admin_dashboard()
            return
        
        # API endpoints
        if path.startswith('/api/'):
            self.handle_api_request()
            return
        
        # Serve extension files
        extension_files = ['manifest.json', 'content.js', 'injected.js', 'panel.css', 'sw.js', 'browser-polyfill.js']
        if path.lstrip('/') in extension_files:
            self.serve_extension_file(path.lstrip('/'))
            return
        
        # Serve build files for different browsers
        if path.startswith('/build-'):
            build_path = path.lstrip('/')
            if os.path.exists(build_path):
                self.serve_extension_file(build_path)
                return
        
        # Serve additional files
        additional_files = ['build.py', 'INSTALLATION.md']
        if path.lstrip('/') in additional_files:
            self.serve_extension_file(path.lstrip('/'))
            return
        
        # Default handling for other files
        super().do_GET()

    def do_POST(self):
        """Handle POST requests for API endpoints"""
        parsed_path = urlparse(self.path)
        path = parsed_path.path
        
        if path.startswith('/api/'):
            self.handle_api_request()
            return
        
        # Default POST handling
        self.send_error(404, "POST endpoint not found")

    def do_OPTIONS(self):
        """Handle OPTIONS requests for CORS"""
        self.send_response(200)
        self.end_headers()

    def handle_api_request(self):
        """Handle all API requests"""
        parsed_path = urlparse(self.path)
        path = parsed_path.path
        query_params = parse_qs(parsed_path.query)
        
        try:
            # Parse request body for POST requests
            content_length = int(self.headers.get('Content-Length', 0))
            if content_length > 0:
                post_data = self.rfile.read(content_length)
                try:
                    request_data = json.loads(post_data.decode('utf-8'))
                except json.JSONDecodeError:
                    request_data = {}
            else:
                request_data = {}
                
            # Route API requests
            if path == '/api/register':
                self.api_register_user(request_data)
            elif path == '/api/check_access':
                self.api_check_access(query_params)
            elif path == '/api/request_key':
                self.api_request_key(request_data)
            elif path == '/api/activate_key':
                self.api_activate_key(request_data)
            elif path == '/api/admin/pending_requests':
                self.api_get_pending_requests()
            elif path == '/api/admin/recent_generations':
                self.api_get_recent_key_generations()
            elif path == '/api/admin/generate_key':
                self.api_admin_generate_key(request_data)
            elif path == '/api/admin/users':
                self.api_get_all_users()
            else:
                self.send_error(404, "API endpoint not found")
                
        except Exception as e:
            self.send_json_response({"error": str(e)}, 500)

    def api_register_user(self, data):
        """Register a new user with enhanced device information"""
        user_id = data.get('user_id')
        if not user_id:
            user_id = db.generate_user_id()
        
        user_agent = data.get('user_agent') or self.headers.get('User-Agent', '')
        ip_address = self.client_address[0]
        
        # Extract enhanced device information
        device_info = {
            'browser_name': data.get('browser_name', ''),
            'browser_version': data.get('browser_version', ''),
            'device_name': data.get('device_name', ''),
            'os_name': data.get('os_name', ''),
            'os_arch': data.get('os_arch', ''),
            'language': data.get('language', ''),
            'timezone': data.get('timezone', ''),
            'screen_resolution': data.get('screen_resolution', ''),
            'color_depth': data.get('color_depth', 0)
        }
        
        print(f"[SERVER] Registering user {user_id} with device info: {device_info['device_name']} - {device_info['browser_name']} on {device_info['os_name']}")
        
        success = db.register_user(user_id, user_agent, ip_address, device_info)
        
        if success:
            self.send_json_response({
                "success": True,
                "user_id": user_id,
                "message": f"User registered successfully - {device_info['device_name']}"
            })
        else:
            self.send_json_response({
                "success": True,  # Still success even if user exists (updated info)
                "user_id": user_id,
                "message": f"User info updated - {device_info['device_name']}"
            })

    def api_check_access(self, params):
        """Check user access status"""
        user_id = params.get('user_id', [''])[0]
        if not user_id:
            self.send_json_response({"error": "user_id required"}, 400)
            return
            
        # Update last seen
        db.update_user_last_seen(user_id)
        
        access_info = db.check_user_access(user_id)
        self.send_json_response(access_info)

    def api_request_key(self, data):
        """Request activation key with automatic generation"""
        user_id = data.get('user_id')
        if not user_id:
            self.send_json_response({"error": "user_id required"}, 400)
            return
        
        # Extract request context information
        request_context = data.get('request_info', {})
        if request_context:
            print(f"[SERVER] Automatic key generation for user {user_id}: {request_context.get('device_name', 'Unknown')} using {request_context.get('browser_name', 'Unknown browser')}")
        else:
            print(f"[SERVER] Automatic key generation for user {user_id} (no context info)")
            
        # Use the new automatic key generation function
        activation_key = db.request_and_generate_key(user_id, request_context)
        
        if activation_key:
            device_info = f" from {request_context.get('device_name', 'device')}" if request_context else ""
            print(f"[SERVER] ✅ Key automatically generated for {user_id}: {activation_key}")
            self.send_json_response({
                "success": True,
                "activation_key": activation_key,
                "message": f"Activation key generated automatically{device_info}. Use this key to activate your access."
            })
        else:
            # Check if user already has access
            access_info = db.check_user_access(user_id)
            if access_info.get("has_access"):
                self.send_json_response({
                    "success": False,
                    "message": "You already have an active key. No new key needed."
                })
            else:
                self.send_json_response({
                    "success": False,
                    "message": "Failed to generate activation key. Please try again or contact support."
                })

    def api_activate_key(self, data):
        """Activate user key"""
        user_id = data.get('user_id')
        activation_key = data.get('activation_key')
        
        if not user_id or not activation_key:
            self.send_json_response({"error": "user_id and activation_key required"}, 400)
            return
            
        success = db.activate_key(user_id, activation_key)
        
        if success:
            self.send_json_response({
                "success": True,
                "message": "Key activated successfully"
            })
        else:
            self.send_json_response({
                "success": False,
                "message": "Invalid or expired activation key"
            })

    def api_get_pending_requests(self):
        """Get pending key requests for admin"""
        requests = db.get_pending_requests()
        self.send_json_response({"requests": requests})

    def api_get_recent_key_generations(self):
        """Get recent automatic key generations for admin dashboard"""
        try:
            generations = db.get_recent_key_generations()
            self.send_json_response({"generations": generations})
        except Exception as e:
            print(f"Error getting recent key generations: {e}")
            self.send_json_response({"error": str(e)}, 500)

    def api_admin_generate_key(self, data):
        """Admin generate key for user"""
        user_id = data.get('user_id')
        if not user_id:
            self.send_json_response({"error": "user_id required"}, 400)
            return
            
        activation_key = db.generate_key_for_user(user_id)
        
        if activation_key:
            self.send_json_response({
                "success": True,
                "activation_key": activation_key,
                "message": "Key generated successfully"
            })
        else:
            self.send_json_response({
                "success": False,
                "message": "Failed to generate key"
            })

    def api_get_all_users(self):
        """Get all users with their keys for admin"""
        users = db.get_all_users_with_keys()
        self.send_json_response({"users": users})

    def send_json_response(self, data, status_code=200):
        """Send JSON response"""
        self.send_response(status_code)
        self.send_header('Content-type', 'application/json')
        self.end_headers()
        self.wfile.write(json.dumps(data).encode('utf-8'))

    def serve_admin_dashboard(self):
        """Serve the admin dashboard"""
        html_content = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Admin Dashboard - Fake Camera Extension</title>
    <style>
        * {
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }
        
        body {
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            background: linear-gradient(135deg, #2c3e50 0%, #34495e 100%);
            min-height: 100vh;
            color: white;
            padding: 20px;
        }
        
        .container {
            max-width: 1400px;
            margin: 0 auto;
        }
        
        .header {
            text-align: center;
            margin-bottom: 40px;
        }
        
        .header h1 {
            font-size: 2.5rem;
            margin-bottom: 10px;
            color: #3498db;
        }
        
        .stats-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
            gap: 20px;
            margin-bottom: 40px;
        }
        
        .stat-card {
            background: rgba(255, 255, 255, 0.1);
            border-radius: 12px;
            padding: 20px;
            text-align: center;
            backdrop-filter: blur(10px);
        }
        
        .stat-card h3 {
            font-size: 2rem;
            color: #3498db;
            margin-bottom: 10px;
        }
        
        .tab-buttons {
            display: flex;
            gap: 10px;
            margin-bottom: 30px;
            justify-content: center;
        }
        
        .tab-button {
            padding: 12px 24px;
            background: rgba(255, 255, 255, 0.1);
            color: white;
            border: none;
            border-radius: 8px;
            cursor: pointer;
            transition: all 0.3s ease;
        }
        
        .tab-button.active, .tab-button:hover {
            background: #3498db;
        }
        
        .tab-content {
            display: none;
        }
        
        .tab-content.active {
            display: block;
        }
        
        .table-container {
            background: rgba(255, 255, 255, 0.05);
            border-radius: 12px;
            padding: 20px;
            overflow-x: auto;
        }
        
        table {
            width: 100%;
            border-collapse: collapse;
            margin-top: 10px;
        }
        
        th, td {
            padding: 12px;
            text-align: left;
            border-bottom: 1px solid rgba(255, 255, 255, 0.1);
        }
        
        th {
            background: rgba(255, 255, 255, 0.1);
            font-weight: 600;
        }
        
        .status-active {
            color: #2ecc71;
            font-weight: bold;
        }
        
        .status-pending {
            color: #f39c12;
            font-weight: bold;
        }
        
        .status-expired {
            color: #e74c3c;
            font-weight: bold;
        }
        
        .btn {
            padding: 8px 16px;
            border: none;
            border-radius: 6px;
            cursor: pointer;
            font-size: 14px;
            transition: all 0.3s ease;
        }
        
        .btn-primary {
            background: #3498db;
            color: white;
        }
        
        .btn-primary:hover {
            background: #2980b9;
        }
        
        .btn-success {
            background: #2ecc71;
            color: white;
        }
        
        .btn-success:hover {
            background: #27ae60;
        }
        
        .alert {
            padding: 15px;
            margin: 10px 0;
            border-radius: 8px;
            border-left: 4px solid;
        }
        
        .alert-success {
            background: rgba(46, 204, 113, 0.1);
            border-color: #2ecc71;
            color: #2ecc71;
        }
        
        .alert-error {
            background: rgba(231, 76, 60, 0.1);
            border-color: #e74c3c;
            color: #e74c3c;
        }
        
        .loading {
            text-align: center;
            padding: 20px;
            color: #3498db;
        }
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>🔐 Admin Dashboard</h1>
            <p>Fake Camera Extension - Subscription Management</p>
        </div>
        
        <div class="stats-grid" id="stats">
            <div class="stat-card">
                <h3 id="total-users">-</h3>
                <p>Total Users</p>
            </div>
            <div class="stat-card">
                <h3 id="pending-requests">-</h3>
                <p>Pending Requests</p>
            </div>
            <div class="stat-card">
                <h3 id="active-subscriptions">-</h3>
                <p>Active Subscriptions</p>
            </div>
            <div class="stat-card">
                <h3 id="expired-keys">-</h3>
                <p>Expired Keys</p>
            </div>
        </div>
        
        <div class="tab-buttons">
            <button class="tab-button active" onclick="showTab('recent')">Recent Generations</button>
            <button class="tab-button" onclick="showTab('pending')">Pending Requests</button>
            <button class="tab-button" onclick="showTab('users')">All Users</button>
            <button class="tab-button" onclick="showTab('analytics')">Analytics</button>
        </div>
        
        <div id="recent" class="tab-content active">
            <div class="table-container">
                <h2>🔑 Recent Key Generations</h2>
                <p style="opacity: 0.8; margin-bottom: 20px;">Automatically generated keys in the last 7 days</p>
                <div id="recent-loading" class="loading">Loading...</div>
                <div id="recent-table-container"></div>
            </div>
        </div>
        
        <div id="pending" class="tab-content">
            <div class="table-container">
                <h2>📋 Pending Key Requests</h2>
                <p style="opacity: 0.8; margin-bottom: 20px;">Requests awaiting manual approval (rare with auto-generation)</p>
                <div id="pending-loading" class="loading">Loading...</div>
                <div id="pending-table-container"></div>
            </div>
        </div>
        
        <div id="users" class="tab-content">
            <div class="table-container">
                <h2>👥 All Users & Subscriptions</h2>
                <div id="users-loading" class="loading">Loading...</div>
                <div id="users-table-container"></div>
            </div>
        </div>
        
        <div id="analytics" class="tab-content">
            <div class="table-container">
                <h2>📊 Analytics & Usage</h2>
                <p>Analytics features coming soon...</p>
            </div>
        </div>
        
        <div id="alerts"></div>
    </div>

    <script>
        let currentTab = 'recent';
        
        function showTab(tabName) {
            // Hide all tabs
            document.querySelectorAll('.tab-content').forEach(tab => {
                tab.classList.remove('active');
            });
            document.querySelectorAll('.tab-button').forEach(btn => {
                btn.classList.remove('active');
            });
            
            // Show selected tab
            document.getElementById(tabName).classList.add('active');
            event.target.classList.add('active');
            currentTab = tabName;
            
            // Load data for tab
            if (tabName === 'recent') {
                loadRecentGenerations();
            } else if (tabName === 'pending') {
                loadPendingRequests();
            } else if (tabName === 'users') {
                loadAllUsers();
            }
        }
        
        function showAlert(message, type = 'success') {
            const alerts = document.getElementById('alerts');
            const alert = document.createElement('div');
            alert.className = `alert alert-${type}`;
            alert.textContent = message;
            alerts.appendChild(alert);
            
            setTimeout(() => {
                alerts.removeChild(alert);
            }, 5000);
        }
        
        async function apiCall(endpoint, options = {}) {
            try {
                const response = await fetch(endpoint, {
                    headers: {
                        'Content-Type': 'application/json',
                        ...options.headers
                    },
                    ...options
                });
                return await response.json();
            } catch (error) {
                showAlert('API Error: ' + error.message, 'error');
                return null;
            }
        }
        
        async function loadPendingRequests() {
            document.getElementById('pending-loading').style.display = 'block';
            document.getElementById('pending-table-container').innerHTML = '';
            
            const data = await apiCall('/api/admin/pending_requests');
            
            if (data && data.requests) {
                document.getElementById('pending-loading').style.display = 'none';
                renderPendingRequestsTable(data.requests);
                updateStats();
            }
        }
        
        async function loadRecentGenerations() {
            document.getElementById('recent-loading').style.display = 'block';
            document.getElementById('recent-table-container').innerHTML = '';
            
            const data = await apiCall('/api/admin/recent_generations');
            
            if (data && data.generations) {
                document.getElementById('recent-loading').style.display = 'none';
                renderRecentGenerationsTable(data.generations);
                updateStats();
            }
        }

        async function loadAllUsers() {
            document.getElementById('users-loading').style.display = 'block';
            document.getElementById('users-table-container').innerHTML = '';
            
            const data = await apiCall('/api/admin/users');
            
            if (data && data.users) {
                document.getElementById('users-loading').style.display = 'none';
                renderUsersTable(data.users);
                updateStats();
            }
        }
        
        function renderRecentGenerationsTable(generations) {
            if (generations.length === 0) {
                document.getElementById('recent-table-container').innerHTML = '<p>No recent key generations found. Keys will appear here when users request them.</p>';
                return;
            }
            
            let html = `
                <table>
                    <thead>
                        <tr>
                            <th>User ID</th>
                            <th>Device</th>
                            <th>Browser</th>
                            <th>Generated Key</th>
                            <th>Generated At</th>
                            <th>Expires At</th>
                            <th>Status</th>
                        </tr>
                    </thead>
                    <tbody>
            `;
            
            generations.forEach(gen => {
                const generatedDate = new Date(gen.created_at).toLocaleString();
                const expiresDate = new Date(gen.expires_at).toLocaleDateString();
                const deviceName = gen.device_name || 'Unknown Device';
                const browserInfo = `${gen.browser_name || 'Unknown'} ${gen.browser_version || ''}`;
                const keyDisplay = gen.activation_key.substring(0, 16) + '...';
                const isExpired = new Date() > new Date(gen.expires_at);
                const status = isExpired ? 'expired' : gen.status || 'pending';
                
                html += `
                    <tr>
                        <td><code title="${gen.user_id}">${gen.user_id.substring(0, 8)}...</code></td>
                        <td>
                            <div style="font-weight: bold;">${deviceName}</div>
                            <div style="font-size: 0.85em; color: #666;">${gen.screen_resolution || ''}</div>
                        </td>
                        <td>
                            <div>${browserInfo}</div>
                            <div style="font-size: 0.85em; color: #666;">${gen.os_name || ''}</div>
                        </td>
                        <td>
                            <code title="${gen.activation_key}">${keyDisplay}</code>
                            ${gen.is_auto_generated ? '<span style="color: #2ecc71; font-size: 0.8em;">🤖 AUTO</span>' : ''}
                        </td>
                        <td>${generatedDate}</td>
                        <td>${expiresDate}</td>
                        <td><span class="status-${status}">${status.toUpperCase()}</span></td>
                    </tr>
                `;
            });
            
            html += '</tbody></table>';
            document.getElementById('recent-table-container').innerHTML = html;
        }

        function renderPendingRequestsTable(requests) {
            if (requests.length === 0) {
                document.getElementById('pending-table-container').innerHTML = '<p>✅ No pending requests! All requests are now processed automatically.</p>';
                return;
            }
            
            let html = `
                <table>
                    <thead>
                        <tr>
                            <th>User ID</th>
                            <th>Device</th>
                            <th>Browser</th>
                            <th>OS</th>
                            <th>Location</th>
                            <th>Requested At</th>
                            <th>Actions</th>
                        </tr>
                    </thead>
                    <tbody>
            `;
            
            requests.forEach(request => {
                const requestDate = new Date(request.requested_at).toLocaleString();
                const deviceName = request.device_name || 'Unknown Device';
                const browserInfo = `${request.browser_name || 'Unknown'} ${request.browser_version || ''}`;
                const osName = request.os_name || 'Unknown OS';
                const locationInfo = `${request.language || ''} (${request.timezone || 'Unknown TZ'})`;
                
                html += `
                    <tr>
                        <td><code title="${request.user_id}">${request.user_id.substring(0, 8)}...</code></td>
                        <td>
                            <div style="font-weight: bold;">${deviceName}</div>
                            <div style="font-size: 0.85em; color: #666;">${request.screen_resolution || ''}</div>
                        </td>
                        <td>
                            <div>${browserInfo}</div>
                        </td>
                        <td>
                            <div>${osName}</div>
                            <div style="font-size: 0.85em; color: #666;">${request.os_arch || ''}</div>
                        </td>
                        <td style="font-size: 0.85em;">
                            ${locationInfo.trim() !== '(Unknown TZ)' ? locationInfo : 'Unknown'}
                        </td>
                        <td>${requestDate}</td>
                        <td>
                            <button class="btn btn-success" onclick="generateKey('${request.user_id}')" title="Generate activation key for ${deviceName}">
                                Generate Key
                            </button>
                        </td>
                    </tr>
                `;
            });
            
            html += '</tbody></table>';
            document.getElementById('pending-table-container').innerHTML = html;
        }
        
        function renderUsersTable(users) {
            if (users.length === 0) {
                document.getElementById('users-table-container').innerHTML = '<p>No users found</p>';
                return;
            }
            
            // Group users by user_id since they can have multiple keys
            const userGroups = {};
            users.forEach(user => {
                if (!userGroups[user.user_id]) {
                    userGroups[user.user_id] = {
                        user_id: user.user_id,
                        created_at: user.created_at,
                        last_seen: user.last_seen,
                        user_agent: user.user_agent,
                        device_name: user.device_name,
                        browser_name: user.browser_name,
                        browser_version: user.browser_version,
                        os_name: user.os_name,
                        os_arch: user.os_arch,
                        language: user.language,
                        timezone: user.timezone,
                        screen_resolution: user.screen_resolution,
                        keys: []
                    };
                }
                if (user.activation_key) {
                    userGroups[user.user_id].keys.push({
                        key: user.activation_key,
                        status: user.status,
                        activated_at: user.activated_at,
                        expires_at: user.expires_at
                    });
                }
            });
            
            let html = `
                <table>
                    <thead>
                        <tr>
                            <th>User ID</th>
                            <th>Device Info</th>
                            <th>Browser</th>
                            <th>Registered</th>
                            <th>Last Seen</th>
                            <th>Keys</th>
                            <th>Status</th>
                            <th>Actions</th>
                        </tr>
                    </thead>
                    <tbody>
            `;
            
            Object.values(userGroups).forEach(user => {
                const registeredDate = new Date(user.created_at).toLocaleDateString();
                const lastSeenDate = user.last_seen ? new Date(user.last_seen).toLocaleDateString() : 'Never';
                const deviceName = user.device_name || 'Unknown Device';
                const browserInfo = `${user.browser_name || 'Unknown'} ${user.browser_version || ''}`;
                const osName = user.os_name || 'Unknown OS';
                const locationInfo = `${user.language || ''} (${user.timezone || 'Unknown TZ'})`;
                
                let keyInfo = 'No keys';
                let status = 'inactive';
                
                if (user.keys.length > 0) {
                    const activeKey = user.keys.find(k => k.status === 'active');
                    if (activeKey) {
                        const expiresAt = new Date(activeKey.expires_at);
                        const isExpired = new Date() > expiresAt;
                        status = isExpired ? 'expired' : 'active';
                        keyInfo = activeKey.key;
                    } else {
                        const latestKey = user.keys[user.keys.length - 1];
                        status = latestKey.status;
                        keyInfo = latestKey.key;
                    }
                }
                
                html += `
                    <tr>
                        <td><code title="${user.user_id}">${user.user_id.substring(0, 8)}...</code></td>
                        <td>
                            <div style="font-weight: bold;">${deviceName}</div>
                            <div style="font-size: 0.85em; color: #666;">${osName}</div>
                            <div style="font-size: 0.8em; color: #888;">${user.screen_resolution || ''}</div>
                            <div style="font-size: 0.8em; color: #888;">${locationInfo.trim() !== '(Unknown TZ)' ? locationInfo : ''}</div>
                        </td>
                        <td>${browserInfo}</td>
                        <td>${registeredDate}</td>
                        <td>${lastSeenDate}</td>
                        <td><code title="${keyInfo}">${keyInfo.length > 10 ? keyInfo.substring(0, 10) + '...' : keyInfo}</code></td>
                        <td><span class="status-${status}">${status.toUpperCase()}</span></td>
                        <td>
                            <button class="btn btn-primary" onclick="generateKey('${user.user_id}')" title="Generate new key for ${deviceName}">
                                New Key
                            </button>
                        </td>
                    </tr>
                `;
            });
            
            html += '</tbody></table>';
            document.getElementById('users-table-container').innerHTML = html;
        }
        
        async function generateKey(userId) {
            const data = await apiCall('/api/admin/generate_key', {
                method: 'POST',
                body: JSON.stringify({ user_id: userId })
            });
            
            if (data && data.success) {
                showAlert(`Key generated for user ${userId}: ${data.activation_key}`, 'success');
                // Reload current tab
                if (currentTab === 'pending') {
                    loadPendingRequests();
                } else if (currentTab === 'users') {
                    loadAllUsers();
                }
            } else {
                showAlert(data?.message || 'Failed to generate key', 'error');
            }
        }
        
        async function updateStats() {
            // This would need additional API endpoints to get proper stats
            // For now, just update based on current data
            const pendingData = await apiCall('/api/admin/pending_requests');
            const usersData = await apiCall('/api/admin/users');
            
            if (pendingData) {
                document.getElementById('pending-requests').textContent = pendingData.requests.length;
            }
            
            if (usersData) {
                const users = usersData.users;
                const uniqueUsers = new Set(users.map(u => u.user_id)).size;
                const activeKeys = users.filter(u => u.status === 'active').length;
                const expiredKeys = users.filter(u => u.status === 'expired').length;
                
                document.getElementById('total-users').textContent = uniqueUsers;
                document.getElementById('active-subscriptions').textContent = activeKeys;
                document.getElementById('expired-keys').textContent = expiredKeys;
            }
        }
        
        // Load initial data
        loadRecentGenerations();
        
        // Auto-refresh every 30 seconds
        setInterval(() => {
            if (currentTab === 'recent') {
                loadRecentGenerations();
            } else if (currentTab === 'pending') {
                loadPendingRequests();
            } else if (currentTab === 'users') {
                loadAllUsers();
            }
        }, 30000);
    </script>
</body>
</html>
        """
        
        self.send_response(200)
        self.send_header('Content-type', 'text/html')
        self.end_headers()
        self.wfile.write(html_content.encode('utf-8'))

    def serve_index_page(self):
        """Serve the main installation and testing interface"""
        html_content = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Fake Camera Extension - Development Server</title>
    <style>
        * {
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }
        
        body {
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            min-height: 100vh;
            color: white;
            padding: 20px;
        }
        
        .container {
            max-width: 1200px;
            margin: 0 auto;
        }
        
        .header {
            text-align: center;
            margin-bottom: 40px;
        }
        
        .header h1 {
            font-size: 2.5rem;
            margin-bottom: 10px;
            text-shadow: 0 2px 4px rgba(0,0,0,0.3);
        }
        
        .header p {
            font-size: 1.2rem;
            opacity: 0.9;
        }
        
        .content {
            display: grid;
            grid-template-columns: 1fr 1fr;
            gap: 30px;
            margin-bottom: 40px;
        }
        
        .card {
            background: rgba(255, 255, 255, 0.1);
            border-radius: 16px;
            padding: 30px;
            backdrop-filter: blur(15px);
            border: 1px solid rgba(255, 255, 255, 0.2);
        }
        
        .card h2 {
            font-size: 1.5rem;
            margin-bottom: 20px;
            color: #fff;
        }
        
        .card h3 {
            font-size: 1.2rem;
            margin: 20px 0 10px 0;
            color: #fff;
        }
        
        .step {
            margin-bottom: 15px;
            padding: 10px;
            background: rgba(255, 255, 255, 0.05);
            border-radius: 8px;
            border-left: 3px solid #00c851;
        }
        
        .download-section {
            text-align: center;
            margin: 40px 0;
        }
        
        .download-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
            gap: 15px;
            margin-top: 20px;
        }
        
        .download-btn {
            display: inline-block;
            padding: 15px 25px;
            background: linear-gradient(135deg, #4CAF50, #45a049);
            color: white;
            text-decoration: none;
            border-radius: 8px;
            font-weight: 600;
            transition: all 0.3s ease;
            border: none;
            cursor: pointer;
        }
        
        .download-btn:hover {
            transform: translateY(-2px);
            box-shadow: 0 8px 25px rgba(0,0,0,0.3);
        }
        
        .status {
            background: rgba(0, 200, 81, 0.2);
            border: 1px solid #00c851;
            border-radius: 8px;
            padding: 15px;
            text-align: center;
            margin: 20px 0;
        }
        
        .warning {
            background: rgba(255, 193, 7, 0.2);
            border: 1px solid #ffc107;
            border-radius: 8px;
            padding: 15px;
            margin: 20px 0;
        }
        
        .error-info {
            background: rgba(220, 53, 69, 0.2);
            border: 1px solid #dc3545;
            border-radius: 8px;
            padding: 15px;
            margin: 20px 0;
        }
        
        .files-list {
            background: rgba(0, 0, 0, 0.2);
            border-radius: 8px;
            padding: 20px;
            margin: 20px 0;
        }
        
        .file-item {
            display: flex;
            justify-content: space-between;
            align-items: center;
            padding: 10px;
            border-bottom: 1px solid rgba(255, 255, 255, 0.1);
        }
        
        .file-item:last-child {
            border-bottom: none;
        }
        
        @media (max-width: 768px) {
            .content {
                grid-template-columns: 1fr;
            }
            
            .header h1 {
                font-size: 2rem;
            }
        }
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>🎥 Fake Camera Extension</h1>
            <p>Development Server - Chrome Extension for Camera Replacement</p>
        </div>
        
        <div class="status">
            <strong>✅ Development Server Active</strong><br>
            All extension files are being served and ready for installation<br><br>
            <a href="/admin" style="color: #00c851; text-decoration: none; font-weight: bold;">🔐 Admin Dashboard</a> - Manage subscriptions and activation keys
        </div>
        
        <div class="content">
            <div class="card">
                <h2>📥 Installation Instructions</h2>
                
                <h3>Method 1: Load Unpacked Extension</h3>
                <div class="step">1. Open Chrome and go to chrome://extensions/</div>
                <div class="step">2. Enable "Developer mode" (top right toggle)</div>
                <div class="step">3. Click "Load unpacked"</div>
                <div class="step">4. Select the folder containing the downloaded extension files</div>
                <div class="step">5. The extension will be installed and ready to use</div>
                
                <h3>Method 2: Direct File Download</h3>
                <div class="step">1. Download all extension files using the buttons below</div>
                <div class="step">2. Create a folder and save all files in it</div>
                <div class="step">3. Follow Method 1 steps to load the extension</div>
            </div>
            
            <div class="card">
                <h2>🎯 Target Websites</h2>
                <div class="step">
                    <strong>webcamtests.com</strong><br>
                    Primary target for camera testing
                </div>
                <div class="step">
                    <strong>idnvui.vfsglobal.com</strong><br>
                    VFS Global visa application portal
                </div>
                
                <div class="warning">
                    <strong>⚠️ Known Issues:</strong><br>
                    • Chrome extension API errors on some sites<br>
                    • Content Security Policy violations<br>
                    • Requires proper permissions setup
                </div>
            </div>
        </div>
        
        <div class="download-section">
            <h2>📁 Extensions Multi-Navigateurs</h2>
            
            <div class="content">
                <div class="card">
                    <h2>🌐 Chrome / Chromium</h2>
                    <div class="step">1. Télécharger tous les fichiers Chrome</div>
                    <div class="step">2. Aller dans chrome://extensions/</div>
                    <div class="step">3. Activer "Mode développeur"</div>
                    <div class="step">4. Cliquer "Charger l'extension non empaquetée"</div>
                    <div class="download-grid">
                        <a href="/build-chrome/manifest.json" class="download-btn" download>manifest.json</a>
                        <a href="/build-chrome/content.js" class="download-btn" download>content.js</a>
                        <a href="/build-chrome/injected.js" class="download-btn" download>injected.js</a>
                        <a href="/build-chrome/sw.js" class="download-btn" download>sw.js</a>
                        <a href="/build-chrome/panel.css" class="download-btn" download>panel.css</a>
                        <a href="/build-chrome/browser-polyfill.js" class="download-btn" download>polyfill.js</a>
                    </div>
                </div>
                
                <div class="card">
                    <h2>🦊 Firefox</h2>
                    <div class="step">1. Télécharger tous les fichiers Firefox</div>
                    <div class="step">2. Aller dans about:debugging#/runtime/this-firefox</div>
                    <div class="step">3. Cliquer "Charger un module complémentaire temporaire"</div>
                    <div class="step">4. Sélectionner le manifest.json</div>
                    <div class="download-grid">
                        <a href="/build-firefox/manifest.json" class="download-btn" download>manifest.json</a>
                        <a href="/build-firefox/content.js" class="download-btn" download>content.js</a>
                        <a href="/build-firefox/injected.js" class="download-btn" download>injected.js</a>
                        <a href="/build-firefox/sw.js" class="download-btn" download>sw.js</a>
                        <a href="/build-firefox/panel.css" class="download-btn" download>panel.css</a>
                        <a href="/build-firefox/browser-polyfill.js" class="download-btn" download>polyfill.js</a>
                    </div>
                </div>
            </div>
            
            <div class="content">
                <div class="card">
                    <h2>🌐 Edge</h2>
                    <div class="step">1. Télécharger tous les fichiers Edge</div>
                    <div class="step">2. Aller dans edge://extensions/</div>
                    <div class="step">3. Activer "Mode développeur"</div>
                    <div class="step">4. Cliquer "Charger l'extension décompressée"</div>
                    <div class="download-grid">
                        <a href="/build-edge/manifest.json" class="download-btn" download>manifest.json</a>
                        <a href="/build-edge/content.js" class="download-btn" download>content.js</a>
                        <a href="/build-edge/injected.js" class="download-btn" download>injected.js</a>
                        <a href="/build-edge/sw.js" class="download-btn" download>sw.js</a>
                        <a href="/build-edge/panel.css" class="download-btn" download>panel.css</a>
                        <a href="/build-edge/browser-polyfill.js" class="download-btn" download>polyfill.js</a>
                    </div>
                </div>
                
                <div class="card">
                    <h2>⚡ Build Auto</h2>
                    <div class="step">Script Python pour générer automatiquement toutes les versions</div>
                    <div class="download-grid">
                        <a href="/build.py" class="download-btn" download>build.py</a>
                        <a href="/INSTALLATION.md" class="download-btn" download>Instructions</a>
                    </div>
                </div>
            </div>
        </div>
        
        <div class="error-info">
            <h3>🔧 Current Issues Being Addressed:</h3>
            <ul style="margin-left: 20px; margin-top: 10px;">
                <li>Chrome extension runtime API connection errors</li>
                <li>Content Security Policy violations on target sites</li>
                <li>Canvas optimization warnings for video processing</li>
                <li>OverconstrainedError issues with MediaDevices API</li>
            </ul>
        </div>
        
        <div class="card">
            <h2>🚀 How It Works</h2>
            <div class="step">1. The extension injects scripts into target websites</div>
            <div class="step">2. It overrides the native MediaDevices API</div>
            <div class="step">3. Replaces real camera feed with pre-recorded videos</div>
            <div class="step">4. Provides a floating UI panel for video management</div>
            <div class="step">5. Uses advanced stealth techniques to avoid detection</div>
        </div>
    </div>
</body>
</html>
        """
        
        self.send_response(200)
        self.send_header('Content-type', 'text/html')
        self.end_headers()
        self.wfile.write(html_content.encode('utf-8'))

    def serve_extension_file(self, filename):
        """Serve extension files with proper content types"""
        try:
            with open(filename, 'rb') as f:
                content = f.read()
            
            self.send_response(200)
            
            # Set proper content type
            if filename.endswith('.json'):
                self.send_header('Content-type', 'application/json')
            elif filename.endswith('.js'):
                self.send_header('Content-type', 'application/javascript')
            elif filename.endswith('.css'):
                self.send_header('Content-type', 'text/css')
            else:
                self.send_header('Content-type', 'text/plain')
            
            # Add download headers for extension files
            self.send_header('Content-Disposition', f'attachment; filename="{filename}"')
            
            self.end_headers()
            self.wfile.write(content)
            
        except FileNotFoundError:
            self.send_error(404, f"Extension file not found: {filename}")
        except Exception as e:
            self.send_error(500, f"Error serving file: {str(e)}")

    def log_message(self, format, *args):
        """Custom logging to show requests clearly"""
        print(f"[SERVER] {self.address_string()} - {format % args}")

def run_server():
    """Start the development server"""
    host = '0.0.0.0'
    port = 5000
    
    print(f"🎥 Fake Camera Extension Development Server")
    print(f"📡 Starting server at http://{host}:{port}")
    print(f"📁 Serving extension files and installation interface")
    print(f"🌐 Access via: http://localhost:{port}")
    print(f"🔧 CORS enabled for development")
    print(f"⚡ Cache disabled for development")
    print("=" * 60)
    
    try:
        server = HTTPServer((host, port), ExtensionHandler)
        print(f"✅ Server successfully started!")
        print(f"🚀 Ready to serve extension files...")
        server.serve_forever()
    except KeyboardInterrupt:
        print(f"\n🛑 Server stopped by user")
    except Exception as e:
        print(f"❌ Server error: {e}")

if __name__ == '__main__':
    run_server()