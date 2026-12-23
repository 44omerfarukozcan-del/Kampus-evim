#!/usr/bin/env bash
# ==============================================================================
# KampüsEvim — Ubuntu (22.04 / 24.04) Evrensel Tek Komutla Kurulum Scripti
# (Güzel Hosting, Cenuta, Veridyen, Hetzner, DigitalOcean, AWS Lightsail uyumlu)
# Alan Adı: kampüsevim.com (Punycode: xn--kampsevim-t9a.com)
# ==============================================================================
set -euo pipefail

SUDO=""
if [ "$(id -u)" -ne 0 ]; then
    SUDO="sudo"
fi

RUN_USER="${SUDO_USER:-$(whoami)}"
if [ "$RUN_USER" = "root" ]; then
    APP_DIR="/var/www/kampusevim"
    SVC_USER="www-data"
else
    APP_DIR="/home/${RUN_USER}/Kampus-evim"
    SVC_USER="${RUN_USER}"
fi

DOMAIN="xn--kampsevim-t9a.com"
REPO_URL="https://github.com/44omerfarukozcan-del/Kampus-evim.git"
SERVER_IP="$(hostname -I 2>/dev/null | awk '{print $1}' || true)"

echo "🚀 1/6 — Sistem güncelleniyor ve Python / Nginx / Certbot kuruluyor..."
export DEBIAN_FRONTEND=noninteractive
$SUDO apt-get update -qq
$SUDO apt-get install -y -qq \
    git curl python3-venv python3-pip nginx certbot python3-certbot-nginx

echo "📦 2/6 — KampüsEvim GitHub deposu çekiliyor ($APP_DIR)..."
$SUDO mkdir -p "$(dirname "$APP_DIR")"
if [ -d "$APP_DIR/.git" ]; then
    cd "$APP_DIR"
    git pull origin main
else
    git clone "$REPO_URL" "$APP_DIR"
    cd "$APP_DIR"
fi

echo "🐍 3/6 — Sanal ortam (venv) ve Django bağımlılıkları kuruluyor..."
if [ ! -d "$APP_DIR/venv" ]; then
    python3 -m venv "$APP_DIR/venv"
fi
"$APP_DIR/venv/bin/pip" install -q --upgrade pip
"$APP_DIR/venv/bin/pip" install -q django gunicorn pillow pypdf cryptography

echo "🔐 4/6 — .env ortam yapılandırması hazırlanıyor..."
if [ ! -f "$APP_DIR/.env" ]; then
    RAND_KEY=$("$APP_DIR/venv/bin/python" -c "import secrets; print(secrets.token_urlsafe(50))")
    EXTRA_HOST=""
    EXTRA_CSRF=""
    if [ -n "$SERVER_IP" ]; then
        EXTRA_HOST=",${SERVER_IP}"
        EXTRA_CSRF=",http://${SERVER_IP}"
    fi
    cat > "$APP_DIR/.env" <<EOF
DJANGO_DEBUG=False
DJANGO_SECRET_KEY=${RAND_KEY}
SITE_URL=https://${DOMAIN}
ALLOWED_HOSTS=${DOMAIN},www.${DOMAIN},localhost,127.0.0.1${EXTRA_HOST}
CSRF_TRUSTED_ORIGINS=https://${DOMAIN},https://www.${DOMAIN},http://${DOMAIN},http://www.${DOMAIN}${EXTRA_CSRF}
FORCE_HTTPS=0
EMAIL_HOST_USER=kampusevim55@gmail.com
EMAIL_HOST_PASSWORD=${EMAIL_PASS:-}
GEMINI_API_KEY=${GEMINI_KEY:-}
GA_MEASUREMENT_ID=G-4SKMCYRPY3
WHATSAPP_OTP_ACTIVE=0
ADMIN_2FA_REQUIRED=1
EOF
    chmod 600 "$APP_DIR/.env"
fi

echo "🗄️ 5/6 — Veritabanı göçleri (migrate) ve statik dosyalar hazırlanıyor..."
mkdir -p "$APP_DIR/private_uploads" "$APP_DIR/backups" "$APP_DIR/media"
chmod 700 "$APP_DIR/private_uploads"
"$APP_DIR/venv/bin/python" manage.py migrate --noinput
"$APP_DIR/venv/bin/python" manage.py collectstatic --noinput

# Demo ilanlar henüz yoksa otomatik yükle
if [ -f "$APP_DIR/demo_verileri_yukle.py" ]; then
    ILAN_SAYI=$("$APP_DIR/venv/bin/python" manage.py shell -c "from core.models import Ilan; print(Ilan.objects.count())" 2>/dev/null || echo "0")
    if [ "$ILAN_SAYI" = "0" ]; then
        echo "🏠 15 gerçekçi Samsun demo ilanı yükleniyor..."
        "$APP_DIR/venv/bin/python" demo_verileri_yukle.py || true
    fi
fi

echo "⚙️ 6/6 — Gunicorn (systemd) ve Nginx ters vekil yapılandırılıyor..."
if [ "$RUN_USER" != "root" ]; then
    $SUDO usermod -aG "$RUN_USER" www-data || true
    chmod 750 "/home/${RUN_USER}" || true
else
    chown -R www-data:www-data "$APP_DIR"
fi
chmod -R a+rX "$APP_DIR/staticfiles" "$APP_DIR/media"

$SUDO tee /etc/systemd/system/kampusevim.service > /dev/null <<EOF
[Unit]
Description=KampusEvim Django Gunicorn Sunucusu
After=network.target

[Service]
User=${SVC_USER}
Group=www-data
UMask=007
WorkingDirectory=${APP_DIR}
ExecStart=${APP_DIR}/venv/bin/gunicorn --access-logfile - --worker-class gthread --workers 4 --threads 2 --timeout 30 --keep-alive 5 --max-requests 1000 --max-requests-jitter 100 --bind unix:${APP_DIR}/kampusevim.sock config.wsgi:application
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

$SUDO systemctl daemon-reload
$SUDO systemctl enable kampusevim
$SUDO systemctl restart kampusevim

$SUDO tee /etc/nginx/sites-available/kampusevim > /dev/null <<EOF
server {
    listen 80;
    server_name ${DOMAIN} www.${DOMAIN} _;

    client_max_body_size 25M;

    location = /favicon.ico { access_log off; log_not_found off; }

    location /static/ {
        alias ${APP_DIR}/staticfiles/;
        expires 30d;
        add_header Cache-Control "public, immutable";
    }

    location /media/ {
        alias ${APP_DIR}/media/;
        expires 7d;
        add_header Cache-Control "public";
    }

    location /private_uploads/ {
        deny all;
        return 403;
    }

    location / {
        include proxy_params;
        proxy_pass http://unix:${APP_DIR}/kampusevim.sock;
        proxy_read_timeout 60s;
    }
}
EOF

$SUDO ln -sf /etc/nginx/sites-available/kampusevim /etc/nginx/sites-enabled/kampusevim
$SUDO rm -f /etc/nginx/sites-enabled/default
$SUDO nginx -t
$SUDO systemctl restart nginx

if command -v ufw >/dev/null 2>&1; then
    $SUDO ufw allow 'Nginx Full' >/dev/null 2>&1 || true
fi

echo ""
echo "✅ KURULUM BAŞARIYLA TAMAMLANDI!"
echo "🔎 Sağlık testi:"
curl -s http://127.0.0.1/api/v1/health/ || true
echo ""
echo ""
echo "🌐 Geçici IP erişimi: http://${SERVER_IP:-SUNUCU_IP}/"
echo "🔒 GoDaddy DNS ayarlarını yaptıktan ~5 dk sonra ÜCRETSİZ HTTPS (SSL) açmak için şu iki komutu çalıştırın:"
echo "   certbot --nginx -d ${DOMAIN} -d www.${DOMAIN} --non-interactive --agree-tos -m kampusevim55@gmail.com --redirect"
echo "   sed -i 's/^FORCE_HTTPS=0/FORCE_HTTPS=1/' ${APP_DIR}/.env && systemctl restart kampusevim"
