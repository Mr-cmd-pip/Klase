from django.conf import settings
from django.db import IntegrityError, transaction
from django.test import TestCase

from main.models import Instructor, Student

from .models import Reply, Ticket


class TicketUserSideTests(TestCase):
    def setUp(self):
        self.sam = Student.objects.create(name="Sam", email="s@x.edu", password="x")
        self.pat = Student.objects.create(name="Pat", email="p@x.edu", password="x")
        self.ins = Instructor.objects.create(name="Ines", email="i@x.edu", password="x")

    def login(self, who):
        s = self.client.session
        s.clear()
        if isinstance(who, Student):
            s["student_email"], s["student_id"] = who.email, str(who.student_id)
        else:
            s["instructor_email"], s["instructor_id"] = who.email, str(who.instructor_id)
        s.save()
        self.client.cookies[settings.SESSION_COOKIE_NAME] = s.session_key

    def test_student_and_instructor_can_open_tickets_and_reply(self):
        for who, field in ((self.sam, "student"), (self.ins, "instructor")):
            self.login(who)
            r = self.client.post("/support/", {"subject": "Cannot upload", "body": "It fails."})
            ticket = Ticket.objects.get(**{field: who})
            self.assertRedirects(r, f"/support/{ticket.id}/")
            self.client.post(f"/support/{ticket.id}/", {"body": "More detail"})
            self.assertEqual(ticket.replies.count(), 1)
            self.assertFalse(ticket.replies.get().from_staff)
        self.client.post("/support/", {"subject": "", "body": "x"})
        self.assertEqual(Ticket.objects.count(), 2)

    def test_tickets_are_private(self):
        t = Ticket.objects.create(student=self.sam, subject="Mine", body="b")
        self.login(self.pat)
        self.assertEqual(self.client.get(f"/support/{t.id}/").status_code, 404)
        self.assertEqual(self.client.post(f"/support/{t.id}/", {"body": "hi"}).status_code, 404)
        self.assertNotContains(self.client.get("/support/"), "Mine")
        self.login(self.ins)  # an instructor cannot see a student's ticket either
        self.assertEqual(self.client.get(f"/support/{t.id}/").status_code, 404)
        self.assertEqual(t.replies.count(), 0)

    def test_closed_tickets_take_no_replies(self):
        t = Ticket.objects.create(student=self.sam, subject="Old", body="b", status=Ticket.CLOSED)
        self.login(self.sam)
        self.client.post(f"/support/{t.id}/", {"body": "sneaky"})
        self.assertEqual(t.replies.count(), 0)
        self.assertContains(self.client.get(f"/support/{t.id}/"), "closed")

    def test_login_required(self):
        self.assertEqual(self.client.get("/support/").status_code, 302)

    def test_a_ticket_needs_exactly_one_author(self):
        for kwargs in ({}, {"student": self.sam, "instructor": self.ins}):
            with self.assertRaises(IntegrityError), transaction.atomic():
                Ticket.objects.create(subject="x", body="y", **kwargs)
