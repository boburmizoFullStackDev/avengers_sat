from django.contrib import admin
from django.utils.html import format_html

from .figures import render_figure
from .models import AnswerKey, Module, Question, Test


class ModuleInline(admin.TabularInline):
    model = Module
    extra = 0
    fields = ('order', 'name', 'section', 'minutes', 'route')


@admin.register(Test)
class TestAdmin(admin.ModelAdmin):
    list_display = ('title', 'slug', 'subject', 'kind', 'minutes', 'is_adaptive', 'show_review', 'order', 'is_active')
    list_filter = ('subject', 'kind', 'is_adaptive', 'is_active')
    list_editable = ('order', 'is_active')
    search_fields = ('title', 'slug')
    readonly_fields = ('slug', 'source_dir', 'created_at')
    inlines = [ModuleInline]


@admin.register(Module)
class ModuleAdmin(admin.ModelAdmin):
    list_display = ('test', 'order', 'name', 'section', 'minutes', 'route')
    list_filter = ('section', 'route', 'test')


class AnswerKeyInline(admin.StackedInline):
    model = AnswerKey
    extra = 0


@admin.register(Question)
class QuestionAdmin(admin.ModelAdmin):
    list_display = ('qid', 'test', 'module', 'order', 'type', 'skill', 'difficulty')
    list_filter = ('subject', 'type', 'difficulty', 'test')
    search_fields = ('qid', 'text', 'skill')
    readonly_fields = ('qid', 'figure_preview')
    inlines = [AnswerKeyInline]

    @admin.display(description='Figure')
    def figure_preview(self, obj):
        return render_figure(obj.figure) or format_html('<span class="text-muted">No figure</span>')


@admin.register(AnswerKey)
class AnswerKeyAdmin(admin.ModelAdmin):
    list_display = ('question', 'answer', 'tolerance')
    search_fields = ('question__qid',)
