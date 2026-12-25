from django.contrib import admin

from .models import PracticeAttempt, PracticeFlag, PracticeSession, QuestionNote, VocabNote


@admin.register(PracticeAttempt)
class PracticeAttemptAdmin(admin.ModelAdmin):
    list_display = ('user', 'question', 'correct', 'tries', 'solved', 'revealed', 'updated_at')
    list_filter = ('correct', 'solved', 'revealed', 'question__subject')
    search_fields = ('user__username', 'question__qid', 'question__skill')


@admin.register(PracticeFlag)
class PracticeFlagAdmin(admin.ModelAdmin):
    list_display = ('user', 'question', 'marked', 'redo', 'updated_at')
    list_filter = ('marked', 'redo', 'question__subject')
    search_fields = ('user__username', 'question__qid')


@admin.register(PracticeSession)
class PracticeSessionAdmin(admin.ModelAdmin):
    list_display = ('user', 'title', 'subject', 'homework', 'index', 'updated_at')
    list_filter = ('subject',)
    search_fields = ('user__username', 'title', 'homework')


@admin.register(QuestionNote)
class QuestionNoteAdmin(admin.ModelAdmin):
    list_display = ('user', 'question', 'text', 'updated_at')
    search_fields = ('user__username', 'question__qid', 'text')


@admin.register(VocabNote)
class VocabNoteAdmin(admin.ModelAdmin):
    list_display = ('user', 'word', 'meaning', 'question', 'created_at')
    search_fields = ('user__username', 'word', 'meaning')
