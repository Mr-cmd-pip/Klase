from django.conf import settings
from django.db import models
from django.db.models import Q


class Ticket(models.Model):
    OPEN, CLOSED = 'open', 'closed'
    STATUSES = [(OPEN, 'Open'), (CLOSED, 'Closed')]

    student = models.ForeignKey('main.Student', null=True, blank=True, on_delete=models.CASCADE, related_name='tickets')
    instructor = models.ForeignKey('main.Instructor', null=True, blank=True, on_delete=models.CASCADE, related_name='tickets')
    subject = models.CharField(max_length=150)
    body = models.TextField(max_length=2000)
    status = models.CharField(max_length=10, choices=STATUSES, default=OPEN)
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated', '-id']
        constraints = [models.CheckConstraint(
            condition=(Q(student__isnull=False, instructor__isnull=True) | Q(student__isnull=True, instructor__isnull=False)),
            name='ticket_has_exactly_one_author')]

    @property
    def author(self):
        return self.student or self.instructor

    @property
    def author_role(self):
        return 'student' if self.student_id else 'instructor'


class Reply(models.Model):
    ticket = models.ForeignKey(Ticket, on_delete=models.CASCADE, related_name='replies')
    from_staff = models.BooleanField()
    staff = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    body = models.TextField(max_length=2000)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created', 'id']
