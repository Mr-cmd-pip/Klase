from django.contrib.auth.hashers import identify_hasher, make_password
from django.db import models
from django.utils.dateformat import format as date_format
from froala_editor.fields import FroalaField
import uuid
# Create your models here.


def hash_if_plain(raw):
    """Return raw unchanged if it is already a Django password hash, else its hash."""
    try:
        identify_hasher(raw)
        return raw
    except ValueError:
        return make_password(raw)


class HashedPasswordMixin:
    """Hashes the password on save, so no code path (admin form, change-password view) can store plain text."""

    def save(self, *args, **kwargs):
        self.password = hash_if_plain(self.password)
        super().save(*args, **kwargs)


class Student(HashedPasswordMixin, models.Model):
    student_id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=100, null=False)
    email = models.EmailField(max_length=100, null=True, blank=True, unique=True)
    password = models.CharField(max_length=255, null=False)
    role = models.CharField(
        default="Student", max_length=100, null=False, blank=True)
    course = models.ManyToManyField(
        'Course', related_name='students', blank=True)
    photo = models.ImageField(upload_to='profile_pics', blank=True,
                              null=False, default='profile_pics/default_student.webp')
    notifications_seen_at = models.DateTimeField(null=True, blank=True)
    suspended = models.BooleanField(default=False)  # set by an administrator; blocks log in

    def delete(self, *args, **kwargs):
        if self.photo != 'profile_pics/default_student.webp':
            self.photo.delete()
        super().delete(*args, **kwargs)

    class Meta:
        verbose_name_plural = 'Students'

    def __str__(self):
        return self.name


class Instructor(HashedPasswordMixin, models.Model):
    instructor_id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=100, null=False)
    email = models.EmailField(max_length=100, null=True, blank=True, unique=True)
    password = models.CharField(max_length=255, null=False)
    role = models.CharField(
        default="Instructor", max_length=100, null=False, blank=True)
    photo = models.ImageField(upload_to='profile_pics', blank=True,
                              null=False, default='profile_pics/default_instructor.png')
    suspended = models.BooleanField(default=False)  # set by an administrator; blocks log in

    def delete(self, *args, **kwargs):
        if self.photo != 'profile_pics/default_instructor.png':
            self.photo.delete()
        super().delete(*args, **kwargs)

    class Meta:
        verbose_name_plural = 'Instructors'

    def __str__(self):
        return self.name


class Course(models.Model):
    code = models.IntegerField(primary_key=True)
    title = models.CharField(max_length=255, null=False, unique=True)
    description = models.TextField(null=True, blank=True)
    Instructor = models.ForeignKey(
        Instructor, on_delete=models.SET_NULL, null=True, blank=True)
    studentKey = models.IntegerField(null=False, unique=True)
    InstructorKey = models.IntegerField(null=False, unique=True)

    class Meta:
        verbose_name_plural = "Courses"

    def __str__(self):
        return self.title


class Announcement(models.Model):
    course_code = models.ForeignKey(
        Course, on_delete=models.CASCADE, null=False)
    datetime = models.DateTimeField(auto_now_add=True, null=False)
    description = FroalaField()

    class Meta:
        verbose_name_plural = "Announcements"
        ordering = ['-datetime']

    def __str__(self):
        return date_format(self.datetime, "M j, g:i A")

    def post_date(self):
        return date_format(self.datetime, "M j, g:i A")


class Assignment(models.Model):
    course_code = models.ForeignKey(
        Course, on_delete=models.CASCADE, null=False)
    title = models.CharField(max_length=255, null=False)
    description = models.TextField(null=False)
    datetime = models.DateTimeField(auto_now_add=True, null=False)
    deadline = models.DateTimeField(null=False)
    file = models.FileField(upload_to='assignments/', null=True, blank=True)
    marks = models.DecimalField(max_digits=6, decimal_places=2, null=False)

    class Meta:
        verbose_name_plural = "Assignments"
        ordering = ['-datetime']

    def __str__(self):
        return self.title

    def delete(self, *args, **kwargs):
        self.file.delete()
        super().delete(*args, **kwargs)

    def post_date(self):
        return date_format(self.datetime, "M j, g:i A")

    def due_date(self):
        return date_format(self.deadline, "M j, g:i A")


class Submission(models.Model):
    assignment = models.ForeignKey(
        Assignment, on_delete=models.CASCADE, null=False)
    student = models.ForeignKey(Student, on_delete=models.CASCADE, null=False)
    file = models.FileField(upload_to='submissions/', null=True,)
    datetime = models.DateTimeField(auto_now_add=True, null=False)
    marks = models.DecimalField(
        max_digits=6, decimal_places=2, null=True, blank=True)
    status = models.CharField(max_length=100, null=True, blank=True)

    def file_name(self):
        return self.file.name.split('/')[-1]

    def is_late(self):
        return self.datetime > self.assignment.deadline

    def time_difference(self):
        difference = abs(self.assignment.deadline - self.datetime)  # late work gives a negative gap
        days = difference.days
        hours = difference.seconds//3600
        minutes = (difference.seconds//60) % 60
        seconds = difference.seconds % 60

        if days == 0:
            if hours == 0:
                if minutes == 0:
                    return str(seconds) + " seconds"
                else:
                    return str(minutes) + " minutes " + str(seconds) + " seconds"
            else:
                return str(hours) + " hours " + str(minutes) + " minutes " + str(seconds) + " seconds"
        else:
            return str(days) + " days " + str(hours) + " hours " + str(minutes) + " minutes " + str(seconds) + " seconds"

    def submission_date(self):
        return date_format(self.datetime, "M j, g:i A")

    def delete(self, *args, **kwargs):
        self.file.delete()
        super().delete(*args, **kwargs)

    def __str__(self):
        return self.student.name + " - " + self.assignment.title

    class Meta:
        unique_together = ('assignment', 'student')
        verbose_name_plural = "Submissions"
        ordering = ['datetime']


class Material(models.Model):
    course_code = models.ForeignKey(
        Course, on_delete=models.CASCADE, null=False)
    description = models.TextField(max_length=2000, null=False)
    datetime = models.DateTimeField(auto_now_add=True, null=False)
    file = models.FileField(upload_to='materials/', null=True, blank=True)

    class Meta:
        verbose_name_plural = "Materials"
        ordering = ['-datetime']

    def __str__(self):
        return self.description[:50]  # Return the first 50 characters of the description

    def delete(self, *args, **kwargs):
        self.file.delete()
        super().delete(*args, **kwargs)

    def post_date(self):
        return date_format(self.datetime, "M j, g:i A")