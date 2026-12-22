from django.urls import path

from .views import *

urlpatterns = [
    path('results/', results, name='results'),
    path('tests/<slug:slug>/', test_start, name='test_start'),
    path('tests/<slug:slug>/take/', test_take, name='test_take'),
    path('tests/<slug:slug>/review/', test_review, name='test_review'),
    path('api/progress/', api_progress, name='api_progress'),
    path('api/tests/<slug:slug>/route/', api_route, name='api_route'),
    path('api/tests/<slug:slug>/submit/', api_submit, name='api_submit'),
]
