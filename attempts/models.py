from django.contrib.auth.models import User
from django.db import models

from exams.models import Test


class TestProgress(models.Model):
    """A test in progress. The browser keeps a copy too; the newer `saved_at` wins."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='test_progress')
    test = models.ForeignKey(Test, on_delete=models.CASCADE, related_name='progress')
    answers = models.JSONField(verbose_name='Answers', default=dict, blank=True)
    marks = models.JSONField(verbose_name='Marked for review', default=dict, blank=True)
    cuts = models.JSONField(verbose_name='Eliminated choices', default=dict, blank=True, help_text='{qid: ["A", "C"]}')
    module = models.PositiveSmallIntegerField(verbose_name='Current module (index)', default=0)
    module_started = models.JSONField(verbose_name='Module start times (ms)', default=dict, blank=True)
    module_ended = models.JSONField(verbose_name='Module end times (ms)', default=dict, blank=True)
    routes = models.JSONField(verbose_name='Adaptive routes', default=dict, blank=True,
                              help_text='{section: "easy" | "hard"}, set by the server only')
    active_sec = models.PositiveIntegerField(verbose_name='Active seconds (untimed)', default=0)
    started_at = models.DateTimeField(verbose_name='Started at')
    saved_at = models.BigIntegerField(verbose_name='Saved at (ms, browser clock)', default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Test in progress'
        verbose_name_plural = 'Tests in progress'
        unique_together = ('user', 'test')
        ordering = ['-updated_at']

    def __str__(self):
        return f'{self.user.username} · {self.test.slug} (in progress)'

    def as_client(self):
        """The shape the browser stores (camelCase like sat_makon)."""
        return {
            'test': self.test.slug,
            'answers': self.answers,
            'marks': self.marks,
            'cuts': self.cuts,
            'module': self.module,
            'moduleStart': self.module_started,
            'moduleEnd': self.module_ended,
            'routes': self.routes,
            'activeSec': self.active_sec,
            'startedAt': int(self.started_at.timestamp() * 1000),
            'savedAt': self.saved_at,
        }


class Submission(models.Model):
    """One finished test. One per student per test."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='submissions')
    test = models.ForeignKey(Test, on_delete=models.CASCADE, related_name='submissions')
    answers = models.JSONField(verbose_name='Answers', default=dict, blank=True)
    score = models.PositiveIntegerField(verbose_name='Score (when submitted)', default=0)
    total = models.PositiveIntegerField(verbose_name='Total (when submitted)', default=0)
    route = models.JSONField(verbose_name='Adaptive route', default=dict, blank=True)
    started_at = models.DateTimeField(verbose_name='Started at')
    submitted_at = models.DateTimeField(verbose_name='Submitted at', auto_now_add=True)
    duration_sec = models.PositiveIntegerField(verbose_name='Duration (seconds)', default=0)
    module_sec = models.JSONField(verbose_name='Seconds per module', default=list, blank=True)
    overtime = models.BooleanField(verbose_name='Over the time limit', default=False)
    auto_submitted = models.BooleanField(verbose_name='Submitted when time ran out', default=False)

    class Meta:
        verbose_name = 'Submission'
        verbose_name_plural = 'Submissions'
        unique_together = ('user', 'test')
        ordering = ['-submitted_at']

    def __str__(self):
        return f'{self.user.username} · {self.test.slug}: {self.score}/{self.total}'
