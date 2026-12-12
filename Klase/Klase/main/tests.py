import datetime

from django.apps import apps as django_apps
from django.conf import settings
from django.contrib.auth.hashers import check_password
from django.test import TestCase

from .models import Assignment, Course, Instructor, Student, Submission


class DashboardTests(TestCase):
    def setUp(self):
        self.instructor = Instructor.objects.create(name="Ines", email="i@x.edu", password="x")
        self.student = Student.objects.create(name="Sam", email="s@x.edu", password="x")
        self.course = Course.objects.create(
            code=1, title="Databases", Instructor=self.instructor, studentKey=11, InstructorKey=12)
        self.student.course.add(self.course)
        now = datetime.datetime.now()
        self.open = Assignment.objects.create(
            course_code=self.course, title="Open lab", description="d",
            deadline=now + datetime.timedelta(days=2), marks=10)
        self.done = Assignment.objects.create(
            course_code=self.course, title="Done lab", description="d",
            deadline=now + datetime.timedelta(days=3), marks=10)
        self.sub = Submission.objects.create(assignment=self.done, student=self.student, file="submissions/a.txt")

    def login(self, **session):
        s = self.client.session
        for k, v in session.items():
            s[k] = v
        s.save()
        # signed_cookies sessions live in the cookie, so hand it to the client
        self.client.cookies[settings.SESSION_COOKIE_NAME] = s.session_key

    def test_student_dashboard_stats_and_due_list(self):
        self.login(student_email=self.student.email, student_id=str(self.student.student_id))
        r = self.client.get("/my/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.context["due_count"], 1)
        self.assertEqual([a.title for a in r.context["next_due"]], ["Open lab"])
        self.assertEqual(r.context["submitted_count"], 1)
        self.assertEqual(r.context["graded_count"], 0)
        course = r.context["courses"][0]
        self.assertEqual((course.done_assignments, course.total_assignments), (1, 2))
        self.assertContains(r, "Open lab")
        self.assertContains(r, "50% complete")
        self.assertEqual(r.context["overall_progress"], 50)
        self.assertIn(r.context["greeting"], ("morning", "afternoon", "evening"))
        self.assertEqual(list(r.context["recent_grades"]), [])
        self.assertContains(r, "Explore courses")

    def test_instructor_dashboard_counts_ungraded(self):
        self.login(instructor_email=self.instructor.email, instructor_id=str(self.instructor.instructor_id))
        r = self.client.get("/instructorCourses/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.context["total_students"], 1)
        self.assertEqual(r.context["assignment_count"], 2)
        self.assertEqual(r.context["total_to_grade"], 1)
        self.assertContains(r, "Add course")
        self.sub.marks = 9
        self.sub.save()
        r = self.client.get("/instructorCourses/")
        self.assertEqual(r.context["total_to_grade"], 0)


class PasswordTests(TestCase):
    def test_save_hashes_once(self):
        s = Student.objects.create(name="Sam", email="s@x.edu", password="secret1")
        self.assertNotEqual(s.password, "secret1")
        stored = s.password
        s.name = "Samuel"
        s.save()  # saving again must not hash the hash
        s.refresh_from_db()
        self.assertEqual(s.password, stored)
        self.assertTrue(check_password("secret1", s.password))

    def test_login_needs_real_password_not_the_stored_hash(self):
        s = Student.objects.create(name="Sam", email="s@x.edu", password="secret1")
        for pw, ok in (("secret1", True), ("wrong", False), (s.password, False)):
            self.client.cookies.clear()
            r = self.client.post("/login/", {"email": "s@x.edu", "password": pw})
            self.assertEqual(r.status_code == 302, ok, pw)

    def test_change_password_checks_old_and_hashes_new(self):
        s = Student.objects.create(name="Sam", email="s@x.edu", password="secret1")
        sess = self.client.session
        sess["student_id"], sess["student_email"] = str(s.student_id), s.email
        sess.save()
        self.client.cookies[settings.SESSION_COOKIE_NAME] = sess.session_key
        self.client.post("/changePassword/", {"oldPassword": "nope", "newPassword": "new-pass-9"})
        s.refresh_from_db()
        self.assertTrue(check_password("secret1", s.password))
        self.client.post("/changePassword/", {"oldPassword": "secret1", "newPassword": "new-pass-9"})
        s.refresh_from_db()
        self.assertTrue(check_password("new-pass-9", s.password))

    def test_migration_hashes_plain_rows_and_leaves_hashes(self):
        import importlib
        mig = importlib.import_module("main.migrations.0004_hash_plain_passwords")
        hashed = Student.objects.create(name="A", email="a@x.edu", password="keep-me").password
        plain = Student.objects.create(name="B", email="b@x.edu", password="x")
        Student.objects.filter(pk=plain.pk).update(password="old-plain")  # as legacy data would be
        Instructor.objects.create(name="I", email="i@x.edu", password="x")
        Instructor.objects.update(password="legacy-pw")
        mig.hash_plain(django_apps, None)
        self.assertEqual(Student.objects.get(email="a@x.edu").password, hashed)
        self.assertTrue(check_password("old-plain", Student.objects.get(email="b@x.edu").password))
        self.assertTrue(check_password("legacy-pw", Instructor.objects.get().password))
