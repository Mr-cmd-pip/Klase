from django.db import models


class Message(models.Model):
    """One message in the conversation between a student and an instructor."""
    student = models.ForeignKey('main.Student', on_delete=models.CASCADE, related_name='messages')
    instructor = models.ForeignKey('main.Instructor', on_delete=models.CASCADE, related_name='messages')
    from_student = models.BooleanField()
    body = models.TextField(max_length=2000)
    created = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['created', 'id']
        indexes = [models.Index(fields=['student', 'instructor', 'created'])]
