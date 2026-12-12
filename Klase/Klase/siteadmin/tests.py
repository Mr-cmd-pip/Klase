from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase

from main.models import Course, Instructor, Student


class AdminAreaTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_user("boss", password="adm-pass-1", is_staff=True)
        self.plain_user = User.objects.create_user("plain", password="plain-pass-1")  # active, not staff
        self.ins = Instructor.objects.create(name="Ines", email="i@x.edu", password="pw-ines-5521")
        self.sam = Student.objects.create(name="Sam", email="sam@x.edu", password="pw-sam-7731")
        Student.objects.create(name="Pat", email="pat@y.edu", password="x")
        course = Course.objects.create(code=1, title="DB", Instructor=self.ins, studentKey=1, InstructorKey=2)
        self.sam.course.add(course)
        self.urls = ["/manage/", "/manage/?role=instructor", f"/manage/students/{self.sam.pk}/",
                     f"/manage/instructors/{self.ins.pk}/"]

    def session_as_student(self):
        s = self.client.session
        s["student_email"], s["student_id"] = self.sam.email, str(self.sam.student_id)
        s.save()
        self.client.cookies[settings.SESSION_COOKIE_NAME] = s.session_key

    def session_as_instructor(self):
        s = self.client.session
        s["instructor_email"], s["instructor_id"] = self.ins.email, str(self.ins.instructor_id)
        s.save()
        self.client.cookies[settings.SESSION_COOKIE_NAME] = s.session_key

    def assert_all_refused(self):
        for url in self.urls:
            r = self.client.get(url)
            self.assertRedirects(r, "/manage/login/", fetch_redirect_response=False, msg_prefix=url)

    def test_anonymous_student_instructor_and_non_staff_are_refused(self):
        self.assert_all_refused()
        self.session_as_student()
        self.assert_all_refused()
        self.client.cookies.clear()
        self.session_as_instructor()
        self.assert_all_refused()
        self.client.cookies.clear()
        self.client.force_login(self.plain_user)  # a normal Django user who is not staff
        self.assert_all_refused()

    def test_login_rejects_non_staff_and_bad_password(self):
        for user, pw in (("plain", "plain-pass-1"), ("boss", "wrong")):
            r = self.client.post("/manage/login/", {"username": user, "password": pw})
            self.assertEqual(r.status_code, 200)
        self.assert_all_refused()

    def test_staff_login_clears_student_session_and_can_browse(self):
        self.session_as_student()
        r = self.client.post("/manage/login/", {"username": "boss", "password": "adm-pass-1"})
        self.assertRedirects(r, "/manage/", fetch_redirect_response=False)
        self.assertNotIn("student_email", self.client.session)
        for url in self.urls:
            self.assertContains(self.client.get(url), "Administrator")

    def test_users_list_search_and_detail_never_show_passwords(self):
        self.client.force_login(self.admin)
        r = self.client.get("/manage/?q=sam")
        self.assertEqual([u.name for u in r.context["page"]], ["Sam"])
        self.assertEqual(r.context["page"][0].course_count, 1)
        self.assertEqual([u.name for u in self.client.get("/manage/?role=instructor").context["page"]], ["Ines"])
        for url in self.urls:
            body = self.client.get(url).content.decode()
            for secret in (self.sam.password, self.ins.password, "pw-sam-7731", "pw-ines-5521"):
                self.assertNotIn(secret, body)
        self.assertContains(self.client.get(f"/manage/instructors/{self.ins.pk}/"), "DB")
        self.assertEqual(self.client.get("/manage/students/00000000-0000-0000-0000-000000000000/").status_code, 404)

    def test_logout_requires_post_and_ends_session(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get("/manage/logout/").status_code, 405)
        self.client.post("/manage/logout/")
        self.assert_all_refused()

    def test_student_pages_still_work_after_template_blocks(self):
        self.session_as_student()
        self.assertContains(self.client.get("/my/"), "Explore courses")
        self.assertContains(self.client.get("/my/"), "Search courses")
