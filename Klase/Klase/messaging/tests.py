from django.conf import settings
from django.test import TestCase

from main.models import Course, Instructor, Student

from .models import Message


class MessagingTests(TestCase):
    def setUp(self):
        self.ins = Instructor.objects.create(name="Ines", email="i@x.edu", password="x")
        self.stranger = Instructor.objects.create(name="Stan", email="st@x.edu", password="x")
        self.sam = Student.objects.create(name="Sam", email="s@x.edu", password="x")
        self.out = Student.objects.create(name="Out", email="o@x.edu", password="x")
        course = Course.objects.create(code=1, title="DB", Instructor=self.ins, studentKey=1, InstructorKey=2)
        self.sam.course.add(course)

    def login(self, who):
        s = self.client.session
        s.clear()
        if isinstance(who, Student):
            s["student_email"], s["student_id"] = who.email, str(who.student_id)
        else:
            s["instructor_email"], s["instructor_id"] = who.email, str(who.instructor_id)
        s.save()
        self.client.cookies[settings.SESSION_COOKIE_NAME] = s.session_key

    def test_conversation_and_read_state(self):
        self.login(self.sam)
        self.client.post(f"/messages/{self.ins.pk}/", {"body": "Is the deadline firm?"})
        self.client.post(f"/messages/{self.ins.pk}/", {"body": ""})  # rejected
        self.assertEqual(Message.objects.count(), 1)
        self.login(self.ins)
        rows = self.client.get("/messages/").context["rows"]
        self.assertEqual([(r["person"], r["unread"]) for r in rows], [(self.sam, 1)])
        self.assertContains(self.client.get(f"/messages/{self.sam.pk}/"), "Is the deadline firm?")
        self.assertEqual(self.client.get("/messages/").context["rows"][0]["unread"], 0)  # opened, so read
        self.client.post(f"/messages/{self.sam.pk}/", {"body": "Friday."})
        self.login(self.sam)
        self.assertEqual(self.client.get("/messages/").context["rows"][0]["unread"], 1)
        r = self.client.get(f"/messages/{self.ins.pk}/")
        self.assertEqual([i["mine"] for i in r.context["messages_list"]], [True, False])
        self.assertTrue(Message.objects.get(from_student=True).read_at)  # the instructor opened it

    def test_own_messages_not_marked_read_by_sender(self):
        self.login(self.sam)
        self.client.post(f"/messages/{self.ins.pk}/", {"body": "hi"})
        self.client.get(f"/messages/{self.ins.pk}/")
        self.assertIsNone(Message.objects.get().read_at)

    def test_only_people_from_your_courses(self):
        self.login(self.sam)
        self.assertEqual(self.client.get(f"/messages/{self.stranger.pk}/").status_code, 404)
        self.assertEqual(self.client.post(f"/messages/{self.stranger.pk}/", {"body": "x"}).status_code, 404)
        self.login(self.ins)
        self.assertEqual(self.client.get(f"/messages/{self.out.pk}/").status_code, 404)
        self.assertEqual(Message.objects.count(), 0)
        self.login(self.out)
        self.assertEqual(self.client.get("/messages/").context["rows"], [])

    def test_login_required(self):
        self.client.cookies.clear()
        self.assertEqual(self.client.get("/messages/").status_code, 302)
