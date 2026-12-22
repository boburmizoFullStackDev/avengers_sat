from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.shortcuts import redirect
from django.templatetags.static import static as static_url
from django.urls import include, path

urlpatterns = [
    path('favicon.ico', lambda request: redirect(static_url('img/favicon-32.png'), permanent=True)),
    path('admin/', admin.site.urls),
    path('', include('exams.urls')),
    path('', include('accounts.urls')),
    path('', include('attempts.urls')),
    path('', include('practice.urls')),
    path('', include('support.urls')),
    path('dashboard/', include('dashboard.urls')),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
