import re

from django.contrib.auth.hashers import check_password
from django.core import mail
from django.test import TestCase, override_settings

from .models import Instructor, Student


@override_settings(SITE_URL="https://klase.example", EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class PasswordRecoveryTests(TestCase):
    def setUp(self):
        self.stu = Student.objects.create(name="Sam", email="s@x.edu", password="Old-pass-123")
        self.ins = Instructor.objects.create(name="Ines", email="i@x.edu", password="Old-pass-456")

    def ask(self, email, **extra):
        return self.client.post("/forgot-password/", {"email": email}, **extra)

    def link(self, message=None):
        body = (message or mail.outbox[-1]).body
        return re.search(r"https://klase\.example(/reset-password/\S+)", body).group(1)

    def test_pages_and_login_link(self):
        self.assertEqual(self.client.get("/forgot-password/").status_code, 200)
        self.assertContains(self.client.get("/login/"), "Forgot password?")
        self.assertEqual(self.client.get("/forgot-password/sent/").status_code, 200)

    def test_known_and_unknown_emails_look_the_same(self):
        known, unknown = self.ask("s@x.edu"), self.ask("nobody@x.edu")
        self.assertRedirects(known, "/forgot-password/sent/")
        self.assertRedirects(unknown, "/forgot-password/sent/")
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["s@x.edu"])

    def test_link_uses_site_url_not_the_host_header(self):
        self.ask("i@x.edu", HTTP_HOST="evil.vercel.app")
        self.assertIn("https://klase.example/reset-password/", mail.outbox[0].body)
        self.assertNotIn("evil", mail.outbox[0].body)

    @override_settings(SITE_URL="")
    def test_nothing_is_sent_without_a_trusted_site_url(self):
        self.assertRedirects(self.ask("s@x.edu"), "/forgot-password/sent/")
        self.assertEqual(len(mail.outbox), 0)

    def test_reset_changes_the_password_once_for_students_and_instructors(self):
        for who, new in ((self.stu, "New-pass-9876"), (self.ins, "New-pass-5432")):
            self.ask(who.email)
            url = self.link()
            self.assertEqual(self.client.get(url).status_code, 200)
            self.assertRedirects(self.client.post(url, {"password": new, "confirm_password": new}), "/reset-password/done/")
            who.refresh_from_db()
            self.assertTrue(check_password(new, who.password))
            self.assertEqual(self.client.get(url).status_code, 400)  # single use: the password hash changed
        self.assertEqual(self.client.get("/reset-password/done/").status_code, 200)

    def test_bad_passwords_are_rejected_and_nothing_changes(self):
        self.ask("s@x.edu")
        url = self.link()
        before = Student.objects.get(pk=self.stu.pk).password
        r = self.client.post(url, {"password": "New-pass-9876", "confirm_password": "different"})
        self.assertContains(r, "do not match")
        r = self.client.post(url, {"password": "123", "confirm_password": "123"})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "alert")
        self.assertEqual(Student.objects.get(pk=self.stu.pk).password, before)

    def test_tampered_expired_and_garbage_links_are_refused(self):
        self.ask("s@x.edu")
        url = self.link()
        self.assertEqual(self.client.get(url[:-4] + "xyz/").status_code, 400)
        self.assertEqual(self.client.get("/reset-password/garbage/").status_code, 400)
        with override_settings(RESET_LINK_MAX_AGE=-1):
            self.assertEqual(self.client.get(url).status_code, 400)
        self.assertEqual(self.client.put(url).status_code, 405)

    def test_requests_are_rate_limited_per_email(self):
        for _ in range(3):
            self.ask("s@x.edu")
        r = self.ask("s@x.edu")
        self.assertContains(r, "Too many failed attempts")
        self.assertEqual(len(mail.outbox), 3)
