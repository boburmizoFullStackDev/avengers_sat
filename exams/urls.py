from django.urls import path

from .views import *

urlpatterns = [
    path('', home, name='home'),
    path('tests/', mock_tests, name='mock_tests'),
]
