# Server setup (one time)

For an Ubuntu 22.04/24.04 server. The defaults below are: app user `avengers`, code in `/srv/avengers_sat`,
gunicorn on `127.0.0.1:8001`, systemd service `avengers_sat`. If you change one, change it in
`gunicorn.service`, `nginx.conf` and `crontab.txt` too.

After this, every push to `main` that passes CI is deployed automatically by `.github/workflows/deploy.yml`.

## 1. Packages and time zone

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y python3.12 python3.12-venv python3-pip postgresql nginx git certbot python3-certbot-nginx
sudo timedatectl set-timezone Asia/Tashkent
```

## 2. Database

```bash
sudo -u postgres psql <<'SQL'
CREATE USER avengers WITH PASSWORD 'choose-a-long-password';
CREATE DATABASE avengers_sat OWNER avengers;
SQL
```

## 3. App user and code

```bash
sudo adduser --disabled-password --gecos "" avengers
sudo usermod -aG www-data avengers
sudo mkdir -p /srv/avengers_sat && sudo chown avengers:www-data /srv/avengers_sat
sudo -iu avengers
```

As `avengers`, give the server read access to the repository with a deploy key:

```bash
ssh-keygen -t ed25519 -f ~/.ssh/github_deploy -N ""
cat ~/.ssh/github_deploy.pub
# GitHub -> repository -> Settings -> Deploy keys -> Add (read-only), paste the key
cat >> ~/.ssh/config <<'EOF'
Host github.com
    IdentityFile ~/.ssh/github_deploy
EOF
git clone git@github.com:boburmizoFullStackDev/avengers_sat.git /srv/avengers_sat
cd /srv/avengers_sat
python3.12 -m venv venv
venv/bin/pip install -r requirements.txt
mkdir -p logs media
```

## 4. `.env` (never committed)

```bash
cp .env.example .env
nano .env
```

| Name | Value |
|---|---|
| `SECRET_KEY` | a long random string: `python3 -c "import secrets; print(secrets.token_urlsafe(50))"` |
| `DEBUG` | `False` |
| `ALLOWED_HOSTS` | `example.uz,www.example.uz` |
| `CSRF_TRUSTED_ORIGINS` | `https://example.uz,https://www.example.uz` |
| `USE_SQLITE` | `False` |
| `POSTGRES_DB` / `POSTGRES_USER` / `POSTGRES_PASSWORD` | from step 2 |
| `POSTGRES_HOST` / `POSTGRES_PORT` | `localhost` / `5432` |
| `TELEGRAM_BOT_TOKEN` | from @BotFather |
| `TELEGRAM_CHAT_ID` | the chat id(s) for the daily report, comma-separated |

Then:

```bash
venv/bin/python manage.py migrate
venv/bin/python manage.py collectstatic --noinput
venv/bin/python manage.py import_content --all
venv/bin/python manage.py createsuperuser
exit   # back to your sudo user
```

## 5. gunicorn service

```bash
sudo cp /srv/avengers_sat/deploy/gunicorn.service /etc/systemd/system/avengers_sat.service
sudo systemctl daemon-reload
sudo systemctl enable --now avengers_sat
sudo systemctl status avengers_sat
```

Let the deploy script restart it without a password:

```bash
echo 'avengers ALL=(root) NOPASSWD: /usr/bin/systemctl restart avengers_sat' | sudo tee /etc/sudoers.d/avengers_sat
sudo chmod 440 /etc/sudoers.d/avengers_sat
```

## 6. nginx and HTTPS

```bash
sudo cp /srv/avengers_sat/deploy/nginx.conf /etc/nginx/sites-available/avengers_sat
sudo nano /etc/nginx/sites-available/avengers_sat        # set the real domain
sudo ln -s /etc/nginx/sites-available/avengers_sat /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
sudo certbot --nginx -d example.uz -d www.example.uz
sudo chmod 750 /srv/avengers_sat && sudo chmod -R g+rX /srv/avengers_sat/staticfiles /srv/avengers_sat/media
```

## 7. Daily Telegram report

```bash
sudo -iu avengers crontab -e     # paste the line from deploy/crontab.txt
```

Test it once: `cd /srv/avengers_sat && venv/bin/python manage.py send_digest --dry-run`, then without `--dry-run`.

## 8. Automatic deploys from GitHub Actions

Make a key pair just for GitHub Actions (on your own computer, not the server):

```bash
ssh-keygen -t ed25519 -f avengers_actions -N ""
```

- Append `avengers_actions.pub` to `/home/avengers/.ssh/authorized_keys` on the server.
- In GitHub: repository -> Settings -> Secrets and variables -> Actions -> New repository secret:
  - `SSH_HOST`: server address
  - `SSH_USER`: `avengers`
  - `SSH_KEY`: the content of `avengers_actions` (the private key)
  - `SSH_PORT`: only if not 22
  - `DEPLOY_PATH`: `/srv/avengers_sat`
- Delete the local key files.

Push to `main`: the CI workflow runs, and when it passes the Deploy workflow runs `deploy/deploy.sh` on the server.

## Troubleshooting

- `sudo journalctl -u avengers_sat -n 100`: gunicorn errors
- `sudo tail -n 50 /var/log/nginx/error.log`: nginx errors
- A failed deploy leaves the previous version running: fix the problem, push again.
