from django.contrib import admin

from .models import Profile


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'full_name', 'country', 'region', 'school', 'target_score', 'created_at')
    list_filter = ('country', 'created_at')
    search_fields = ('user__username', 'user__email', 'full_name', 'phone', 'telegram', 'school')
    readonly_fields = ('created_at',)
