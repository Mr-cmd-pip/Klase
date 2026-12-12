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


class CriticalFixTests(TestCase):
    """Regression tests for the QA findings B1-B4."""

    def setUp(self):
        self.owner = Instructor.objects.create(name="Owen", email="owen@x.edu", password="pw-owner-1")
        self.other = Instructor.objects.create(name="Olga", email="olga@x.edu", password="pw-other-1")
        self.student = Student.objects.create(name="Sam", email="s@x.edu", password="secret-pass-1")
        self.course = Course.objects.create(
            code=7, title="Secret Course", Instructor=self.owner, studentKey=71, InstructorKey=72)
        self.student.course.add(self.course)

    def login(self, **session):
        s = self.client.session
        for k, v in session.items():
            s[k] = v
        s.save()
        self.client.cookies[settings.SESSION_COOKIE_NAME] = s.session_key

    def as_instructor(self, i):
        self.login(instructor_email=i.email, instructor_id=str(i.instructor_id))

    def as_student(self):
        self.login(student_email=self.student.email, student_id=str(self.student.student_id))

    # B1
    def test_only_the_courses_own_instructor_sees_the_instructor_page(self):
        self.as_instructor(self.other)
        r = self.client.get("/instructor/7/")
        self.assertNotEqual(r.status_code, 200)
        self.assertNotContains(r, "Secret Course", status_code=r.status_code)
        self.as_instructor(self.owner)
        self.assertContains(self.client.get("/instructor/7/"), "Secret Course")

    def test_instructor_page_for_unknown_course_is_not_a_server_error(self):
        self.as_instructor(self.owner)
        self.assertLess(self.client.get("/instructor/999/").status_code, 500)
        self.client.cookies.clear()
        self.assertLess(self.client.get("/instructor/999/").status_code, 500)

    # B2
    def test_announcement_script_and_handlers_are_removed_but_formatting_stays(self):
        from .models import Announcement
        Announcement.objects.create(
            course_code=self.course,
            description='<p>Hello <b>class</b></p><img src=x onerror="alert(1)"><script>alert(2)</script>'
                        '<a href="javascript:alert(3)">go</a>')
        self.as_student()
        r = self.client.get("/my/7/")
        self.assertContains(r, "<b>class</b>")
        for bad in ("onerror", "<script>alert(2)", "javascript:alert(3)"):
            self.assertNotContains(r, bad)
        self.as_instructor(self.owner)
        r = self.client.get("/instructor/7/")
        self.assertContains(r, "<b>class</b>")
        self.assertNotContains(r, "onerror")

    # B3
    def test_withdraw_needs_post(self):
        self.as_student()
        self.assertEqual(self.client.get("/withdraw/7/").status_code, 405)
        self.assertTrue(self.student.course.filter(code=7).exists())
        self.client.post("/withdraw/7/")
        self.assertFalse(self.student.course.filter(code=7).exists())

    def test_withdraw_button_is_a_csrf_protected_form(self):
        self.as_student()
        r = self.client.get("/my/7/")
        self.assertContains(r, 'method="post" action="/withdraw/7/"')
        self.assertContains(r, "csrfmiddlewaretoken")

    # B4
    def test_weak_or_empty_new_passwords_are_refused_for_students_and_instructors(self):
        for pw in ("", "a", "short1", "mismatch-pass-1"):
            self.as_student()
            data = {"oldPassword": "secret-pass-1", "newPassword": pw}
            if pw == "mismatch-pass-1":
                data["confirmPassword"] = "something-else-9"
            self.client.post("/changePassword/", data)
            self.student.refresh_from_db()
            self.assertTrue(check_password("secret-pass-1", self.student.password), repr(pw))
            self.as_instructor(self.owner)
            data["oldPassword"] = "pw-owner-1"
            self.client.post("/changePasswordInstructor/", data)
            self.owner.refresh_from_db()
            self.assertTrue(check_password("pw-owner-1", self.owner.password), repr(pw))

    def test_a_good_new_password_with_matching_confirmation_is_accepted(self):
        self.as_student()
        self.client.post("/changePassword/", {
            "oldPassword": "secret-pass-1", "newPassword": "Brand-new-pass-42", "confirmPassword": "Brand-new-pass-42"})
        self.student.refresh_from_db()
        self.assertTrue(check_password("Brand-new-pass-42", self.student.password))
