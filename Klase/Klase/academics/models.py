from django.db import models
from django.db.models import F, Q


# Additive on purpose: these models point at main.Course, but nothing in the existing tables changes,
# so courses, enrolments and every student and instructor page behave exactly as before.

class Department(models.Model):
    name = models.CharField(max_length=120, unique=True)
    code = models.CharField(max_length=12, unique=True)
    courses = models.ManyToManyField('main.Course', blank=True, related_name='departments')

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name


class Program(models.Model):
    department = models.ForeignKey(Department, on_delete=models.PROTECT, related_name='programs')
    name = models.CharField(max_length=120)
    courses = models.ManyToManyField('main.Course', blank=True, related_name='programs')

    class Meta:
        ordering = ['department__name', 'name']
        constraints = [models.UniqueConstraint(fields=['department', 'name'], name='unique_program_per_department')]

    def __str__(self):
        return f'{self.name} ({self.department.code})'


class Term(models.Model):
    name = models.CharField(max_length=60, unique=True)
    start_date = models.DateField()
    end_date = models.DateField()

    class Meta:
        ordering = ['-start_date']
        constraints = [models.CheckConstraint(condition=Q(end_date__gte=F('start_date')), name='term_ends_after_it_starts')]

    def __str__(self):
        return self.name


class Section(models.Model):
    course = models.ForeignKey('main.Course', on_delete=models.CASCADE, related_name='sections')
    term = models.ForeignKey(Term, on_delete=models.PROTECT, related_name='sections')
    name = models.CharField(max_length=30, help_text='For example "A" or "Morning".')

    class Meta:
        ordering = ['-term__start_date', 'course__title', 'name']
        constraints = [models.UniqueConstraint(fields=['course', 'term', 'name'], name='unique_section_per_course_term')]

    def __str__(self):
        return f'{self.course.title} {self.name} ({self.term.name})'
