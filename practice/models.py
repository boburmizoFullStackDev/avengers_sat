from django.contrib.auth.models import User
from django.db import models

from exams.models import SUBJECT_CHOICES, Question

HISTORY_LIMIT = 40
SESSION_LIMIT = 60
NOTE_LIMIT = 1500


class PracticeAttempt(models.Model):
    """Everything one student did with one practice question, across sessions."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='practice_attempts')
    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name='practice_attempts')
    correct = models.BooleanField(verbose_name='Right on the first try', default=False)
    given = models.CharField(verbose_name='Last answer', max_length=10, blank=True)
    tries = models.PositiveIntegerField(verbose_name='Tries', default=0)
    solved = models.BooleanField(verbose_name='Solved', default=False)
    revealed = models.BooleanField(verbose_name='Answer revealed', default=False)
    history = models.JSONField(verbose_name='History', default=list, blank=True,
                               help_text=f'Last {HISTORY_LIMIT} attempts: [{{answer, ok, seconds, at}}]')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Practice attempt'
        verbose_name_plural = 'Practice attempts'
        unique_together = ('user', 'question')
        ordering = ['-updated_at']

    def __str__(self):
        return f'{self.user.username} · {self.question.qid}'


class PracticeFlag(models.Model):
    """What the student put on a question: Mark for Review and the redo list. Kept across sessions."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='practice_flags')
    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name='practice_flags')
    marked = models.BooleanField(verbose_name='Marked for Review', default=False)
    redo = models.BooleanField(verbose_name='In the redo list', default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Practice flag'
        verbose_name_plural = 'Practice flags'
        unique_together = ('user', 'question')

    def __str__(self):
        return f'{self.user.username} · {self.question.qid}'


class PracticeSession(models.Model):
    """A practice or homework session the student saved to Results."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='practice_sessions')
    subject = models.CharField(verbose_name='Subject', max_length=10, choices=SUBJECT_CHOICES)
    title = models.CharField(verbose_name='Title', max_length=200)
    homework = models.CharField(verbose_name='Homework set (slug)', max_length=80, blank=True)
    question_ids = models.JSONField(verbose_name='Question ids', default=list)
    index = models.PositiveIntegerField(verbose_name='Current question', default=0)
    marked = models.JSONField(verbose_name='Marked', default=dict, blank=True)
    state = models.JSONField(verbose_name='State per question', default=dict, blank=True,
                             help_text='{qid: {w: [wrong answers], s: solved, r: revealed, a: right answer, x: [eliminated choices]}}')
    time_limit = models.PositiveIntegerField(verbose_name='Time limit (seconds)', default=0, help_text='0 = untimed')
    time_left = models.PositiveIntegerField(verbose_name='Time left (seconds)', default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Practice session'
        verbose_name_plural = 'Practice sessions'
        ordering = ['-updated_at']

    def __str__(self):
        return f'{self.user.username} · {self.title}'

    @property
    def solved_count(self):
        return sum(1 for v in (self.state or {}).values() if isinstance(v, dict) and v.get('s'))

    @property
    def first_try_count(self):
        return sum(1 for v in (self.state or {}).values()
                   if isinstance(v, dict) and v.get('s') and not v.get('w') and not v.get('r'))

    def as_client(self):
        return {
            'id': self.pk, 'serverId': self.pk, 'subject': self.subject, 'title': self.title,
            'homework': self.homework, 'ids': self.question_ids, 'i': self.index, 'marked': self.marked,
            'st': self.state, 'limit': self.time_limit, 'left': self.time_left, 'saved': True, 'createdAt': int(self.created_at.timestamp() * 1000),
        }


class QuestionNote(models.Model):
    """What a student wrote on one question: a free note and the highlighted pieces of its text.

    Works for every question the student can open (practice, homework and mock tests) and is kept across sessions.
    """
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='question_notes')
    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name='notes')
    text = models.TextField(verbose_name='Note', blank=True, max_length=5000)
    highlights = models.JSONField(verbose_name='Highlights', default=list, blank=True,
                                  help_text='[{p: pane "l"|"r", s: start, e: end, c: colour or line, q: quote, n: note}]')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Question note'
        verbose_name_plural = 'Question notes'
        unique_together = ('user', 'question')
        ordering = ['-updated_at']

    def __str__(self):
        return f'{self.user.username} · {self.question.qid}'


class VocabNote(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='vocab_notes')
    word = models.CharField(verbose_name='Word', max_length=100)
    meaning = models.CharField(verbose_name='Meaning', max_length=500, blank=True)
    question = models.ForeignKey(Question, on_delete=models.SET_NULL, null=True, blank=True, related_name='vocab_notes')
    context = models.TextField(verbose_name='Sentence', blank=True, max_length=1000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Vocabulary note'
        verbose_name_plural = 'Vocabulary notes'
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.user.username}: {self.word}'

    def as_client(self):
        return {'id': self.pk, 'word': self.word, 'meaning': self.meaning, 'qid': self.question.qid if self.question_id else None,
                'context': self.context, 'createdAt': self.created_at.isoformat()}
