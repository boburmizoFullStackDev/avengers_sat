"""Django settings for zehncore (zehncore.uz).

Every secret and environment-specific value comes from `.env` (python-decouple).
See `.env.example` for the list of names.
"""
import sys
from pathlib import Path

from decouple import Csv, config

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = config('SECRET_KEY')
DEBUG = config('DEBUG', default=False, cast=bool)
ALLOWED_HOSTS = config('ALLOWED_HOSTS', default='localhost,127.0.0.1', cast=Csv())
CSRF_TRUSTED_ORIGINS = config('CSRF_TRUSTED_ORIGINS', default='', cast=Csv())

LOGIN_URL = 'login'
AUTHENTICATION_BACKENDS = ['accounts.backends.EmailOrUsernameBackend']
LOGIN_REDIRECT_URL = 'home'
LOGOUT_REDIRECT_URL = 'login'

INSTALLED_APPS = [
    'jazzmin',
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'accounts',
    'exams',
    'attempts',
    'practice',
    'support',
    'dashboard',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'core.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'core.context_processors.season',
            ],
            'libraries': {
                'tags': 'exams.tags',
            },
        },
    },
]

WSGI_APPLICATION = 'core.wsgi.application'

# Same switch as DataUstoz: SQLite locally, PostgreSQL on the server.
USE_SQLITE = config('USE_SQLITE', default=False, cast=bool)
if USE_SQLITE:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / 'db.sqlite3',
        }
    }
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': config('POSTGRES_DB'),
            'USER': config('POSTGRES_USER'),
            'PASSWORD': config('POSTGRES_PASSWORD'),
            'HOST': config('POSTGRES_HOST', default='localhost'),
            'PORT': config('POSTGRES_PORT', default='5432'),
        }
    }

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

# English only, no translation.
LANGUAGE_CODE = 'en-us'
USE_I18N = False
TIME_ZONE = 'Asia/Tashkent'
USE_TZ = True

STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
STATICFILES_DIRS = [BASE_DIR / 'static']
# A page must never run with an old script or stylesheet from the browser's cache (nginx keeps static files for 7 days).
# Production: every file name carries a hash of its content, made by collectstatic. Development: ?v=<last change>.
if 'test' not in sys.argv:
    STORAGES = {
        'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
        'staticfiles': {'BACKEND': 'core.storage.DevStaticFilesStorage' if DEBUG
                        else 'django.contrib.staticfiles.storage.ManifestStaticFilesStorage'},
    }
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Behind nginx on the server
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')

# Telegram daily digest (support app)
TELEGRAM_BOT_TOKEN = config('TELEGRAM_BOT_TOKEN', default='')
TELEGRAM_CHAT_ID = config('TELEGRAM_CHAT_ID', default='')

# Where content/tests/<slug>/ folders live
CONTENT_DIR = BASE_DIR / 'content' / 'tests'

JAZZMIN_SETTINGS = {
    'site_title': 'zehncore',
    'site_header': 'zehncore admin',
    'site_brand': 'zehncore',
    'welcome_sign': 'Welcome to the zehncore admin',
    'copyright': 'zehncore.uz',
    'search_model': ['auth.User'],
    'user_avatar': None,
    'topmenu_links': [
        {'name': 'Site', 'url': '/'},
        {'name': 'Dashboard', 'url': '/dashboard/'},
    ],
    'show_sidebar': True,
    'navigation_expanded': True,
    'icons': {
        'auth': 'fas fa-users-cog',
        'auth.user': 'fas fa-user',
        'auth.Group': 'fas fa-users',
        'accounts.Profile': 'fas fa-id-card',
        'exams.Test': 'fas fa-file-alt',
        'exams.Module': 'fas fa-layer-group',
        'exams.Question': 'fas fa-question',
        'exams.AnswerKey': 'fas fa-key',
        'attempts.Submission': 'fas fa-check-square',
        'attempts.TestProgress': 'fas fa-hourglass-half',
        'practice.PracticeAttempt': 'fas fa-dumbbell',
        'practice.PracticeSession': 'fas fa-list',
        'practice.VocabNote': 'fas fa-book',
        'support.Feedback': 'fas fa-life-ring',
    },
    'default_icon_parents': 'fas fa-chevron-circle-right',
    'default_icon_children': 'fas fa-circle',
    'related_modal_active': False,
    'use_google_fonts_cdn': True,
    'show_ui_builder': False,
    'changeform_format': 'horizontal_tabs',
    'changeform_format_overrides': {'auth.user': 'collapsible', 'auth.group': 'vertical_tabs'},
}

JAZZMIN_UI_TWEAKS = {
    'primary': '#b91c1c',
    'navbar': 'text-bg-danger',
    'navbar_theme': 'dark',
    'navbar_fixed': True,
    'sidebar': 'bg-body-secondary',
    'sidebar_theme': 'light',
    'theme': 'default',
    'default_theme_mode': 'light',
}
