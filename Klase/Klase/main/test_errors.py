from django.conf import settings
from django.test import TestCase

from .models import Course, Instructor, Student


class SessionCase(TestCase):
    def setUp(self):
        self.instructor = Instructor.objects.create(name="Ines", email="i@x.edu", password="pw-ines-1")
        self.student = Student.objects.create(name="Sam", email="s@x.edu", password="pw-sam-1")
        self.course = Course.objects.create(
            code=7, title="Databases", Instructor=self.instructor, studentKey=71, InstructorKey=72)
        self.student.course.add(self.course)

    def login(self, **session):
        s = self.client.session
        for k, v in session.items():
            s[k] = v
        s.save()
        self.client.cookies[settings.SESSION_COOKIE_NAME] = s.session_key

    def as_student(self):
        self.login(student_email=self.student.email, student_id=str(self.student.student_id))


class FlashMessageTests(SessionCase):
    def test_a_message_shows_once_in_the_app_shell(self):
        self.as_student()
        r = self.client.post("/access/7/", {"key": "000"}, follow=True)
        self.assertContains(r, "Invalid key", count=1)
        self.assertContains(r, 'class="k-messages"', count=1)

    def test_pages_that_used_to_render_their_own_messages_do_not_show_two_regions(self):
        self.as_student()
        r = self.client.post("/groups/join/", {"code": "nope"}, follow=True)
        self.assertLessEqual(r.content.decode().count('class="k-messages"'), 1)
