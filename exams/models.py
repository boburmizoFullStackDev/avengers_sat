from django.db import models

SUBJECT_CHOICES = [('math', 'Math'), ('english', 'Reading & Writing')]
KIND_CHOICES = [('mock', 'Mock test'), ('homework', 'Homework'), ('practice_bank', 'Practice bank')]
ROUTE_CHOICES = [('none', 'Always taken'), ('easy', 'Easy (adaptive)'), ('hard', 'Hard (adaptive)')]
SECTION_CHOICES = [('math', 'Math'), ('rw', 'Reading & Writing')]
TYPE_CHOICES = [('mc', 'Multiple choice'), ('num', 'Grid-in (number)')]
DIFFICULTY_CHOICES = [('easy', 'Easy'), ('medium', 'Medium'), ('hard', 'Hard')]


class TestQuerySet(models.QuerySet):
    def active(self):
        return self.filter(is_active=True)

    def for_subjects(self, subjects):
        return self.filter(subject__in=subjects)


class Test(models.Model):
    slug = models.SlugField(verbose_name='Slug', max_length=80, unique=True,
                            help_text='Permanent: submissions are stored under it. Never rename.')
    title = models.CharField(verbose_name='Title', max_length=200)
    subject = models.CharField(verbose_name='Subject', max_length=10, choices=SUBJECT_CHOICES)
    kind = models.CharField(verbose_name='Kind', max_length=20, choices=KIND_CHOICES, default='mock')
    description = models.TextField(verbose_name='Description', blank=True)
    minutes = models.PositiveIntegerField(verbose_name='Time limit (minutes)', null=True, blank=True,
                                          help_text='Empty = untimed (or timed per module)')
    is_adaptive = models.BooleanField(verbose_name='Adaptive', default=False)
    show_review = models.BooleanField(verbose_name='Show answers after submitting', default=True)
    order = models.IntegerField(verbose_name='Order', default=0)
    is_active = models.BooleanField(verbose_name='Active', default=True)
    source_dir = models.CharField(verbose_name='Content folder', max_length=120, blank=True, editable=False,
                                  help_text='content/tests/<folder> this test is imported from')
    created_at = models.DateTimeField(auto_now_add=True)

    objects = TestQuerySet.as_manager()

    class Meta:
        verbose_name = 'Test'
        verbose_name_plural = 'Tests'
        ordering = ['order', 'title']

    def __str__(self):
        return f'{self.title} ({self.slug})'

    @property
    def is_module_timed(self):
        return not self.minutes and self.modules.filter(minutes__isnull=False).exists()

    @property
    def is_timed(self):
        return bool(self.minutes) or self.is_module_timed

    @property
    def question_count(self):
        """Questions a student answers (adaptive tests: one Module 2 per section)."""
        if not self.is_adaptive:
            return self.questions.count()
        return sum(m.questions.count() for m in self.modules.all() if m.route != 'easy')

    @property
    def subject_label(self):
        return dict(SUBJECT_CHOICES).get(self.subject, self.subject)


class Module(models.Model):
    test = models.ForeignKey(Test, on_delete=models.CASCADE, related_name='modules')
    order = models.PositiveIntegerField(verbose_name='Order', default=1)
    name = models.CharField(verbose_name='Name', max_length=120)
    section = models.CharField(verbose_name='Section', max_length=10, choices=SECTION_CHOICES, default='math',
                               help_text='Adaptive tests route each section separately')
    minutes = models.PositiveIntegerField(verbose_name='Time limit (minutes)', null=True, blank=True)
    route = models.CharField(verbose_name='Route', max_length=10, choices=ROUTE_CHOICES, default='none')

    class Meta:
        verbose_name = 'Module'
        verbose_name_plural = 'Modules'
        ordering = ['test', 'order']
        unique_together = ('test', 'order')

    def __str__(self):
        return f'{self.test.slug} · {self.order}. {self.name}'


TOPIC_SEP = ' > '


class Question(models.Model):
    qid = models.CharField(verbose_name='Question id', max_length=60, unique=True,
                           help_text='Permanent, e.g. alg-07')
    test = models.ForeignKey(Test, on_delete=models.CASCADE, related_name='questions')
    module = models.ForeignKey(Module, on_delete=models.CASCADE, related_name='questions', null=True, blank=True)
    order = models.PositiveIntegerField(verbose_name='Order', default=1)
    subject = models.CharField(verbose_name='Subject', max_length=10, choices=SUBJECT_CHOICES)
    topic = models.CharField(verbose_name='Topic path', max_length=300, blank=True, db_index=True,
                             help_text='Domain > Skill > Type: the topic tree of the question bank')
    skill = models.CharField(verbose_name='Skill', max_length=80, blank=True)
    difficulty = models.CharField(verbose_name='Difficulty', max_length=10, choices=DIFFICULTY_CHOICES, default='medium', blank=True,
                                  help_text='Empty = not labelled')
    in_tests = models.BooleanField(verbose_name='Also in a full practice test', default=False)
    type = models.CharField(verbose_name='Type', max_length=3, choices=TYPE_CHOICES, default='mc')
    text = models.TextField(verbose_name='Text (KaTeX)')
    choices = models.JSONField(verbose_name='Choices', default=list, blank=True,
                               help_text='[{"id": "A", "text": "...", "figure": {...}}]')
    figure = models.JSONField(verbose_name='Figure spec', null=True, blank=True)

    class Meta:
        verbose_name = 'Question'
        verbose_name_plural = 'Questions'
        ordering = ['test', 'module__order', 'order']

    def __str__(self):
        return self.qid

    @property
    def topic_path(self):
        return self.topic.split(TOPIC_SEP) if self.topic else [self.skill or 'Other questions']

    @property
    def choice_ids(self):
        return [c.get('id') for c in (self.choices or [])]

    @property
    def has_choice_figures(self):
        return any(c.get('figure') for c in (self.choices or []))

    def public_data(self):
        """Everything the browser may see before submitting. Never includes the answer key."""
        return {
            'qid': self.qid, 'type': self.type, 'text': self.text, 'skill': self.skill,
            'difficulty': self.difficulty, 'module': self.module.order if self.module_id else None,
        }


class AnswerKey(models.Model):
    question = models.OneToOneField(Question, on_delete=models.CASCADE, related_name='key')
    answer = models.JSONField(verbose_name='Answer', help_text='"B" for mc; [3.5, 7/2] list of numbers for num')
    show = models.CharField(verbose_name='Answer as shown', max_length=60, blank=True,
                            help_text='Optional text shown as the correct answer, e.g. "7/2 or 3.5"')
    tolerance = models.FloatField(verbose_name='Tolerance', null=True, blank=True)
    solution = models.TextField(verbose_name='Solution', blank=True)
    why = models.JSONField(verbose_name='Why (per choice)', default=dict, blank=True)
    mistakes = models.JSONField(verbose_name='Common mistakes', default=list, blank=True,
                                help_text='[{"answer": 12, "why": "..."}]')
    desmos_steps = models.JSONField(verbose_name='Desmos steps', default=list, blank=True)

    class Meta:
        verbose_name = 'Answer key'
        verbose_name_plural = 'Answer keys'

    def __str__(self):
        return f'Key for {self.question.qid}'
