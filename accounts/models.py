from django.contrib.auth.models import User
from django.db import models

from . import geo

SUBJECT_CHOICES = [('math', 'Math'), ('english', 'Reading & Writing')]
SUBJECT_KEYS = [k for k, _ in SUBJECT_CHOICES]


class Profile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')
    full_name = models.CharField(verbose_name='Full name', max_length=200, blank=True)
    image = models.ImageField(verbose_name='Photo', upload_to='profiles/', null=True, blank=True)
    phone = models.CharField(verbose_name='Phone', max_length=40, blank=True)
    telegram = models.CharField(verbose_name='Telegram', max_length=64, blank=True)
    country = models.CharField(verbose_name='Country', max_length=2, default=geo.DEFAULT_COUNTRY,
                               help_text='ISO 3166-1 alpha-2 code, e.g. UZ')
    region = models.CharField(verbose_name='Region', max_length=10, blank=True,
                              help_text='ISO 3166-2 code, e.g. UZ-SA; blank if the country has no regions')
    school = models.CharField(verbose_name='School', max_length=200, blank=True)
    target_score = models.PositiveSmallIntegerField(verbose_name='Target score', null=True, blank=True)
    test_date = models.DateField(verbose_name='SAT date', null=True, blank=True)
    bio = models.TextField(verbose_name='About me', blank=True)
    subjects = models.JSONField(verbose_name='Subjects', default=list, blank=True,
                                help_text='List of "math" and/or "english"')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Profile'
        verbose_name_plural = 'Profiles'
        ordering = ['-created_at']

    def __str__(self):
        if self.full_name:
            return f'{self.user.username} ({self.full_name})'
        return self.user.username

    @property
    def image_url(self):
        if self.image:
            return self.image.url
        return '/static/img/avatar.svg'

    @property
    def display_name(self):
        return self.full_name or self.user.username

    @property
    def initials(self):
        parts = self.display_name.split()
        return ''.join(p[0] for p in parts[:2]).upper() or '?'

    @property
    def country_name(self):
        return geo.country_name(self.country)

    @property
    def region_name(self):
        return geo.region_name(self.country, self.region)

    @property
    def location(self):
        return ', '.join(x for x in (self.region_name, self.country_name) if x)

    @property
    def subject_list(self):
        """Valid subjects only; every subject when none is chosen."""
        chosen = [s for s in (self.subjects or []) if s in SUBJECT_KEYS]
        return chosen or list(SUBJECT_KEYS)

    @property
    def subject_labels(self):
        names = dict(SUBJECT_CHOICES)
        return [names[s] for s in self.subject_list]
