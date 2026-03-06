# Deploy Guide (Ubuntu + Nginx + systemd)

## 1. Install system packages

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip nginx certbot python3-certbot-nginx
```

## 2. Upload project

Copy project to `/opt/bbc_agent`.

```bash
sudo mkdir -p /opt/bbc_agent
sudo chown -R $USER:$USER /opt/bbc_agent
# upload files to /opt/bbc_agent
```

## 3. Create venv and install deps

```bash
cd /opt/bbc_agent
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
```

## 4. Configure environment

```bash
cp .env.example .env
# edit .env
```

Recommended values:
- `APP_HOST=127.0.0.1`
- `APP_PORT=8000`
- `FLASK_DEBUG=0`

## 5. Install systemd service

```bash
sudo cp deploy/bbc-agent.service /etc/systemd/system/bbc-agent.service
sudo systemctl daemon-reload
sudo systemctl enable bbc-agent
sudo systemctl start bbc-agent
sudo systemctl status bbc-agent
```

## 6. Configure Nginx

```bash
sudo cp deploy/nginx.conf /etc/nginx/sites-available/bbc-agent
sudo ln -sf /etc/nginx/sites-available/bbc-agent /etc/nginx/sites-enabled/bbc-agent
sudo nginx -t
sudo systemctl reload nginx
```

Edit `server_name` in `deploy/nginx.conf` before reload.

## 7. Enable HTTPS

```bash
sudo certbot --nginx -d your-domain.com
```

## 8. Validate app and notes

```bash
cd /opt/bbc_agent
.venv/bin/python scripts/validate_notes.py --dir data/notes
.venv/bin/python -m pytest -q
```

## 9. Logs

- App logs: `/opt/bbc_agent/logs/app.log`
- Error logs: `/opt/bbc_agent/logs/error.log`
- Nginx logs: `/var/log/nginx/access.log`, `/var/log/nginx/error.log`
