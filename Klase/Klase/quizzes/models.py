import datetime
from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models

# Seconds a submission may arrive after the time limit (network, slow clocks).
GRACE_SECONDS = 60


class Quiz(models.Model):
    course = models.ForeignKey('main.Course', on_delete=models.CASCADE, related_name='quizzes')
    title = models.CharField(max_length=200)
    instructions = models.TextField(blank=True)
    time_limit_minutes = models.PositiveIntegerField(
        null=True, blank=True, validators=[MinValueValidator(1)],
        help_text='Leave empty for no time limit.')
    max_attempts = models.PositiveIntegerField(default=1, validators=[MinValueValidator(1)])
    published = models.BooleanField(default=False)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created']
        verbose_name_plural = 'Quizzes'

    def __str__(self):
        return self.title

    def total_points(self):
        return self.questions.aggregate(t=models.Sum('points'))['t'] or 0


class Question(models.Model):
    MULTIPLE_CHOICE = 'mc'
    TRUE_FALSE = 'tf'
    KINDS = [(MULTIPLE_CHOICE, 'Multiple choice'), (TRUE_FALSE, 'True / false')]

    quiz = models.ForeignKey(Quiz, on_delete=models.CASCADE, related_name='questions')
    text = models.TextField()
    kind = models.CharField(max_length=2, choices=KINDS, default=MULTIPLE_CHOICE)
    points = models.PositiveSmallIntegerField(default=1, validators=[MinValueValidator(1)])
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['order', 'id']

    def __str__(self):
        return self.text[:60]

    def correct_choice(self):
        return self.choices.filter(is_correct=True).first()


class Choice(models.Model):
    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name='choices')
    text = models.CharField(max_length=300)
    is_correct = models.BooleanField(default=False)

    class Meta:
        ordering = ['id']

    def __str__(self):
        return self.text


class Attempt(models.Model):
    quiz = models.ForeignKey(Quiz, on_delete=models.CASCADE, related_name='attempts')
    student = models.ForeignKey('main.Student', on_delete=models.CASCADE, related_name='quiz_attempts')
    started_at = models.DateTimeField(auto_now_add=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    score = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True)

    class Meta:
        ordering = ['-started_at']

    def deadline(self):
        limit = self.quiz.time_limit_minutes
        return self.started_at + datetime.timedelta(minutes=limit) if limit else None

    def seconds_left(self, now=None):
        deadline = self.deadline()
        if deadline is None:
            return None
        return max(0, int((deadline - (now or datetime.datetime.now())).total_seconds()))

    def is_expired(self, now=None):
        """True once the time limit plus the grace period has passed."""
        deadline = self.deadline()
        if deadline is None:
            return False
        now = now or datetime.datetime.now()
        return now > deadline + datetime.timedelta(seconds=GRACE_SECONDS)

    def finish(self, selected=None):
        """Store the chosen answers ({question_id: choice_id}) and grade the attempt.

        Choices that do not belong to the question are ignored. An expired attempt
        keeps no answers and scores 0.
        """
        selected = {} if self.is_expired() else (selected or {})
        score = Decimal(0)
        for question in self.quiz.questions.prefetch_related('choices'):
            choice = next((c for c in question.choices.all() if c.id == selected.get(question.id)), None)
            Answer.objects.update_or_create(attempt=self, question=question, defaults={'choice': choice})
            if choice is not None and choice.is_correct:
                score += question.points
        self.score = score
        self.submitted_at = datetime.datetime.now()
        self.save()
        return score


class Answer(models.Model):
    attempt = models.ForeignKey(Attempt, on_delete=models.CASCADE, related_name='answers')
    question = models.ForeignKey(Question, on_delete=models.CASCADE)
    choice = models.ForeignKey(Choice, on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['attempt', 'question'], name='one_answer_per_question')]
