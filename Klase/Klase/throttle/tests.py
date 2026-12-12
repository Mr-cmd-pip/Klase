import datetime

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from main.models import Student

from . import utils
from .models import FailedLogin


class ThrottleTests(TestCase):
    def setUp(self):
        Student.objects.create(name="Sam", email="s@x.edu", password="right-pass-1")
        Student.objects.create(name="Pat", email="p@x.edu", password="pat-pass-1")
        get_user_model().objects.create_user("boss", password="adm-pass-1", is_staff=True)

    def student_login(self, email, pw):
        self.client.cookies.clear()
        return self.client.post("/login/", {"email": email, "password": pw})

    def test_student_login_locks_after_five_failures_even_for_the_right_password(self):
        for _ in range(utils.LIMIT):
            r = self.student_login("s@x.edu", "wrong")
            self.assertContains(r, "Invalid login credentials")
        r = self.student_login("s@x.edu", "right-pass-1")
        self.assertEqual(r.status_code, 200)  # not redirected: still locked
        self.assertContains(r, "Too many failed attempts")
        self.assertNotIn("student_email", self.client.session)

    def test_other_accounts_and_case_are_handled(self):
        for _ in range(utils.LIMIT):
            self.student_login("s@x.edu", "wrong")
        self.assertEqual(self.student_login("p@x.edu", "pat-pass-1").status_code, 302)  # another account is fine
        self.assertContains(self.student_login("S@X.EDU", "right-pass-1"), "Too many")  # case does not dodge it

    def test_unknown_emails_are_throttled_the_same_way(self):
        for _ in range(utils.LIMIT):
            self.student_login("ghost@x.edu", "x")
        self.assertContains(self.student_login("ghost@x.edu", "x"), "Too many")

    def test_success_resets_the_count(self):
        for _ in range(utils.LIMIT - 1):
            self.student_login("s@x.edu", "wrong")
        self.assertEqual(self.student_login("s@x.edu", "right-pass-1").status_code, 302)
        self.assertFalse(FailedLogin.objects.filter(key=utils.user_keys("s@x.edu", "127.0.0.1")[0][0]).exists())
        for _ in range(utils.LIMIT - 1):
            self.student_login("s@x.edu", "wrong")
        self.assertEqual(self.student_login("s@x.edu", "right-pass-1").status_code, 302)

    def test_lock_expires_when_old_failures_age_out(self):
        for _ in range(utils.LIMIT):
            self.student_login("s@x.edu", "wrong")
        FailedLogin.objects.update(created=datetime.datetime.now() - utils.WINDOW - datetime.timedelta(seconds=1))
        self.assertEqual(self.student_login("s@x.edu", "right-pass-1").status_code, 302)

    def test_blocked_for_reports_a_sensible_wait(self):
        key = utils.key_for("login", "a@b.c")
        self.assertEqual(utils.blocked_for(key), 0)
        for _ in range(utils.LIMIT):
            utils.record_failure(key)
        wait = utils.blocked_for(key)
        self.assertTrue(0 < wait <= utils.WINDOW.total_seconds())
        self.assertIn("minute", utils.message(wait))

    def test_admin_login_is_throttled_separately(self):
        for _ in range(utils.LIMIT):
            self.client.post("/manage/login/", {"username": "boss", "password": "wrong"})
        r = self.client.post("/manage/login/", {"username": "boss", "password": "adm-pass-1"})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Too many failed attempts")
        self.assertEqual(self.client.get("/manage/").status_code, 302)  # still logged out
        self.assertEqual(self.student_login("s@x.edu", "right-pass-1").status_code, 302)  # student scope unaffected
        FailedLogin.objects.update(created=datetime.datetime.now() - utils.WINDOW - datetime.timedelta(seconds=1))
        self.client.cookies.clear()
        r = self.client.post("/manage/login/", {"username": "boss", "password": "adm-pass-1"})
        self.assertRedirects(r, "/manage/", fetch_redirect_response=False)


class StudentLoginLockoutTests(TestCase):
    """B12: one person must not be able to lock a student out from elsewhere, and one address cannot spray many emails."""

    def setUp(self):
        Student.objects.create(name="Sam", email="s@x.edu", password="right-pass-1")

    def attempt(self, email, pw, ip):
        self.client.cookies.clear()
        return self.client.post("/login/", {"email": email, "password": pw}, REMOTE_ADDR=ip)

    def test_attacker_cannot_lock_the_real_student_out_from_another_address(self):
        for _ in range(utils.LIMIT):
            self.attempt("s@x.edu", "wrong", "203.0.113.9")
        self.assertContains(self.attempt("s@x.edu", "right-pass-1", "203.0.113.9"), "Too many failed attempts")
        self.assertEqual(self.attempt("s@x.edu", "right-pass-1", "198.51.100.7").status_code, 302)  # the student, elsewhere

    @override_settings(LOGIN_IP_LIMIT=4)
    def test_one_address_is_limited_across_many_emails(self):
        for i in range(4):
            self.attempt(f"ghost{i}@x.edu", "x", "203.0.113.50")
        self.assertContains(self.attempt("s@x.edu", "right-pass-1", "203.0.113.50"), "Too many failed attempts")
        self.assertEqual(self.attempt("s@x.edu", "right-pass-1", "198.51.100.7").status_code, 302)

    def test_one_email_is_limited_across_many_addresses(self):
        for i in range(utils.USER_LIMIT):
            self.attempt("s@x.edu", "x", f"192.0.2.{i + 1}")
        self.assertContains(self.attempt("s@x.edu", "right-pass-1", "192.0.2.200"), "Too many failed attempts")
