from django.urls import path

from .views import *

urlpatterns = [
    path('', dashboard, name='dashboard'),
    path('test/<slug:slug>/', dashboard_test, name='dashboard_test'),
    path('student/<int:id>/', dashboard_student, name='dashboard_student'),
    path('student/<int:id>/password/', dashboard_student_password, name='dashboard_student_password'),
    path('student/<int:id>/review/<slug:slug>/', dashboard_student_review, name='dashboard_student_review'),
    path('stats/', dashboard_stats, name='dashboard_stats'),
    path('support/', dashboard_support, name='dashboard_support'),
    path('support/read/', dashboard_support_read, name='dashboard_support_read'),
    path('digest/send/', dashboard_digest_send, name='dashboard_digest_send'),
    path('figures/', dashboard_figures, name='dashboard_figures'),
]
