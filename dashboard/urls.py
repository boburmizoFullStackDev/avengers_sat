from django.urls import path

from .views import *

urlpatterns = [
    path('', placeholder, name='dashboard'),
    path('stats/', placeholder, name='dashboard_stats'),
    path('support/', placeholder, name='dashboard_support'),
    path('figures/', placeholder, name='dashboard_figures'),
]
