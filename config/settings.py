import os
from pathlib import Path

# BASE_DIR
BASE_DIR = Path(__file__).resolve().parent.parent

# .env dosyasını oku (GitHub'a gönderilmeden gizli anahtarları yükler)
_env_dosyasi = BASE_DIR / '.env'
if _env_dosyasi.exists():
    for _satir in _env_dosyasi.read_text(encoding='utf-8').splitlines():
        _satir = _satir.strip()
        if _satir and not _satir.startswith('#') and '=' in _satir:
            _k, _v = _satir.split('=', 1)
            os.environ.setdefault(_k.strip(), _v.strip().strip('"').strip("'"))

# GÜVENLİK ANAHTARI
SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY', 'django-insecure-kampusevim-gizli-anahtar-12345')

# 10. HAFTA CANLIYA ALMA AYARLARI (GÜVENLİK İÇİN DEBUG KAPATILDI, TÜM HOSTLARA İZİN VERİLDİ)
DEBUG = False
ALLOWED_HOSTS = ['*']
SECURE_REFERRER_POLICY = 'strict-origin-when-cross-origin'
SESSION_COOKIE_HTTPONLY = True
X_FRAME_OPTIONS = 'DENY'

# UYGULAMALAR
INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    # Kendi Uygulamamız
    'core',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.middleware.gzip.GZipMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'core.middleware.ZiyaretTakipMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'core.context_processors.analitik_ayarlari',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'

# VERİTABANI
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
    }
}

# 1-5. HAFTA: ÖZEL KULLANICI MODELİMİZ (.edu.tr İÇİN)
AUTH_USER_MODEL = 'core.Kullanici'

# ŞİFRE DOĞRULAYICILAR
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',},
]

# DİL VE SAAT DİLİMİ (TÜRKİYE İÇİN AYARLI)
LANGUAGE_CODE = 'tr'
TIME_ZONE = 'Europe/Istanbul'
USE_I18N = True
USE_TZ = True

# STATİK DOSYALAR (CSS, JavaScript, Resimler)
STATIC_URL = 'static/'
# 10. HAFTA: CANLI SUNUCUNUN (PYTHONANYWHERE) STATİK DOSYALARI BULABİLMESİ İÇİN EKLENDİ
STATIC_ROOT = os.path.join(BASE_DIR, 'staticfiles')

# MEDYA DOSYALARI (Kullanıcıların yüklediği Profil Resimleri ve Adli Sicil Belgeleri)
MEDIA_URL = '/media/'
MEDIA_ROOT = os.path.join(BASE_DIR, 'media')

# VARSAYILAN KİMLİK ALANI TİPİ
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# --- E-POSTA (SMTP) AYARLARI ---
EMAIL_BACKEND = os.environ.get('EMAIL_BACKEND', 'django.core.mail.backends.smtp.EmailBackend')
EMAIL_HOST = 'smtp.gmail.com'
EMAIL_PORT = 587
EMAIL_USE_TLS = True
EMAIL_TIMEOUT = 3
EMAIL_HOST_USER = os.environ.get('EMAIL_HOST_USER', 'kampusevim55@gmail.com')
EMAIL_HOST_PASSWORD = os.environ.get('EMAIL_HOST_PASSWORD', 'bohoviclwfsqhqhk')
DEFAULT_FROM_EMAIL = os.environ.get('DEFAULT_FROM_EMAIL', 'KampüsEvim <kampusevim55@gmail.com>')
SITE_URL = os.environ.get('SITE_URL', 'https://omerozcnn.pythonanywhere.com')

# --- YAPAY ZEKA (KAMPÜSAİ / GEMİNİ API) AYARLARI ---
GEMINI_API_KEY = os.environ.get('GEMINI_API_KEY', '')
GEMINI_MODEL = os.environ.get('GEMINI_MODEL', 'gemini-3.5-flash-lite')

# --- GOOGLE ANALYTICS 4 (GA4) ---
GA_MEASUREMENT_ID = os.environ.get('GA_MEASUREMENT_ID', 'G-4SKMCYRPY3')