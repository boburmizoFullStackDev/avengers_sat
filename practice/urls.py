from django.urls import path

from .views import *

urlpatterns = [
    path('practice/', placeholder, name='practice'),
    path('homework/', placeholder, name='homework_list'),
    path('notes/', placeholder, name='notes'),
    path('results/', placeholder, name='results'),
]
