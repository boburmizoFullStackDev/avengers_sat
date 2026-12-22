from django.urls import path

from .views import *

urlpatterns = [
    path('register/', register, name='register'),
    path('login/', login_view, name='login'),
    path('logout/', logout_view, name='logout'),
    path('profile/', profile, name='profile'),
    path('profile/edit/', profile_edit, name='profile_edit'),
    path('password/change/', password_change, name='password_change'),
    path('password/forgot/', password_forgot, name='password_forgot'),
    path('accounts/regions/<str:country_code>/', regions_json, name='regions_json'),
    path('api/profile/exam-date/', api_exam_date, name='api_exam_date'),
]
