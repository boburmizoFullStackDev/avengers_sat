from django.contrib.auth.models import User
from django.db import models

CATEGORY_CHOICES = [('bug', 'Something is broken'), ('question', 'Question'), ('idea', 'Idea'), ('other', 'Other')]


class Feedback(models.Model):
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='feedback')
    category = models.CharField(verbose_name='Category', max_length=10, choices=CATEGORY_CHOICES, default='other')
    message = models.TextField(verbose_name='Message', max_length=2000)
    contact = models.CharField(verbose_name='Contact', max_length=200, blank=True)
    page = models.CharField(verbose_name='Page', max_length=200, blank=True)
    sender_key = models.CharField(verbose_name='Sender', max_length=64, db_index=True,
                                  help_text='"u:<user id>", or "ip:<hash>" for guests')
    is_read = models.BooleanField(verbose_name='Read', default=False)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = 'Support message'
        verbose_name_plural = 'Support messages'
        ordering = ['-created_at']

    def __str__(self):
        who = self.user.username if self.user_id else (self.contact or 'guest')
        return f'{self.get_category_display()} from {who}'
