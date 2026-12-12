import secrets

from django.db import models


def new_code():
    return secrets.token_urlsafe(6)


class Group(models.Model):
    name = models.CharField(max_length=100)
    description = models.CharField(max_length=300, blank=True)
    owner = models.ForeignKey('main.Student', on_delete=models.CASCADE, related_name='owned_groups')
    members = models.ManyToManyField('main.Student', through='Membership', related_name='study_groups')
    code = models.CharField(max_length=16, unique=True, default=new_code)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name


class Membership(models.Model):
    group = models.ForeignKey(Group, on_delete=models.CASCADE)
    student = models.ForeignKey('main.Student', on_delete=models.CASCADE)
    joined = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['joined', 'id']
        constraints = [models.UniqueConstraint(fields=['group', 'student'], name='one_membership_per_student')]


class Post(models.Model):
    group = models.ForeignKey(Group, on_delete=models.CASCADE, related_name='posts')
    author = models.ForeignKey('main.Student', on_delete=models.CASCADE)
    body = models.TextField(max_length=2000)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created', '-id']
