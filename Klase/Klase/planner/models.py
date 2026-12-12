from django.db import models


class Task(models.Model):
    student = models.ForeignKey('main.Student', on_delete=models.CASCADE, related_name='planner_tasks')
    title = models.CharField(max_length=200)
    due = models.DateField(null=True, blank=True)
    done = models.BooleanField(default=False)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['done', 'due', 'created']
