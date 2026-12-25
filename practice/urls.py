from django.urls import path

from .views import *

urlpatterns = [
    path('practice/', practice, name='practice'),
    path('practice/session/', practice_session_local, name='practice_session_local'),
    path('practice/session/new/', practice_new, name='practice_new'),
    path('practice/question/<slug:qid>/', practice_question, name='practice_question'),
    path('practice/session/<int:id>/', practice_session, name='practice_session'),
    path('practice/session/<int:id>/delete/', session_delete, name='session_delete'),
    path('homework/', homework_list, name='homework_list'),
    path('homework/<slug:slug>/', homework, name='homework'),
    path('notes/', notes, name='notes'),
    path('notes/<int:id>/delete/', note_delete, name='note_delete'),
    path('notes/question/<int:id>/delete/', question_note_delete, name='question_note_delete'),
    path('api/practice/questions/', api_questions, name='api_practice_questions'),
    path('api/practice/check/', api_check, name='api_practice_check'),
    path('api/practice/flag/', api_flag, name='api_practice_flag'),
    path('api/practice/sessions/', api_sessions, name='api_practice_sessions'),
    path('api/practice/sessions/<int:id>/', api_session_delete, name='api_practice_session_delete'),
    path('api/question-notes/', api_question_notes, name='api_question_notes'),
    path('api/notes/', api_notes, name='api_notes'),
    path('api/notes/<int:id>/', api_note_delete, name='api_note_delete'),
]
