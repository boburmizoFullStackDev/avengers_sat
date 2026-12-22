from django.contrib import admin

from .models import Feedback


@admin.register(Feedback)
class FeedbackAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'category', 'user', 'contact', 'page', 'is_read')
    list_filter = ('category', 'is_read', 'created_at')
    list_editable = ('is_read',)
    search_fields = ('message', 'contact', 'user__username')
    readonly_fields = ('sender_key', 'created_at')
