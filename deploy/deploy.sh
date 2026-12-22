#!/usr/bin/env bash
# Deploy the latest main on the server. Run from anywhere: GitHub Actions calls it over SSH.
# Steps: git pull -> pip install -> migrate -> collectstatic -> import_content --all -> restart gunicorn.
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SERVICE="${SERVICE:-avengers_sat}"
cd "$APP_DIR"

echo "==> Pulling main"
git fetch --quiet origin main
git merge --ff-only origin/main

echo "==> Installing requirements"
venv/bin/pip install --quiet -r requirements.txt

echo "==> Migrating"
venv/bin/python manage.py migrate --noinput

echo "==> Collecting static files"
venv/bin/python manage.py collectstatic --noinput --verbosity 0

echo "==> Importing test content"
venv/bin/python manage.py import_content --all

echo "==> Restarting $SERVICE"
sudo systemctl restart "$SERVICE"
sleep 2
systemctl is-active --quiet "$SERVICE" && echo "==> Deployed $(git rev-parse --short HEAD)"
