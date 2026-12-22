from django.contrib import admin

from .models import Submission, TestProgress


@admin.register(Submission)
class SubmissionAdmin(admin.ModelAdmin):
    list_display = ('user', 'test', 'score', 'total', 'duration_sec', 'overtime', 'auto_submitted', 'submitted_at')
    list_filter = ('test', 'overtime', 'auto_submitted', 'submitted_at')
    search_fields = ('user__username', 'user__profile__full_name', 'test__slug')
    readonly_fields = ('submitted_at',)


@admin.register(TestProgress)
class TestProgressAdmin(admin.ModelAdmin):
    list_display = ('user', 'test', 'module', 'started_at', 'updated_at')
    list_filter = ('test',)
    search_fields = ('user__username', 'test__slug')
