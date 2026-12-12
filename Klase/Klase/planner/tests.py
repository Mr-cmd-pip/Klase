import datetime

from django.conf import settings
from django.test import TestCase

from main.models import Assignment, Course, Instructor, Student, Submission

from .models import Task


class PlannerTests(TestCase):
    def setUp(self):
        ins = Instructor.objects.create(name="Ines", email="i@x.edu", password="x")
        self.sam = Student.objects.create(name="Sam", email="s@x.edu", password="x")
        self.pat = Student.objects.create(name="Pat", email="p@x.edu", password="x")
        self.course = Course.objects.create(code=1, title="DB", Instructor=ins, studentKey=1, InstructorKey=2)
        self.other_course = Course.objects.create(code=2, title="Art", Instructor=ins, studentKey=3, InstructorKey=4)
        self.sam.course.add(self.course)
        now = datetime.datetime.now()
        day = datetime.timedelta(days=1)
        mk = lambda c, t, d: Assignment.objects.create(course_code=c, title=t, description="d", deadline=now + d, marks=5)
        self.late = mk(self.course, "Late lab", -2 * day)
        self.soon = mk(self.course, "Soon lab", 3 * day)
        self.far = mk(self.course, "Far lab", 30 * day)
        self.sent = mk(self.course, "Sent lab", day)
        mk(self.other_course, "Not mine", day)
        Submission.objects.create(assignment=self.sent, student=self.sam, file="x")
        self.client_login(self.sam)

    def client_login(self, student):
        s = self.client.session
        s["student_email"], s["student_id"] = student.email, str(student.student_id)
        s.save()
        self.client.cookies[settings.SESSION_COOKIE_NAME] = s.session_key

    def test_groups_and_filtering(self):
        r = self.client.get("/planner/")
        self.assertEqual(r.status_code, 200)
        groups = {k: [e["title"] for e in items] for k, _, items in r.context["groups"]}
        self.assertEqual(groups, {"overdue": ["Late lab"], "week": ["Soon lab"], "later": ["Far lab"]})

    def test_task_lifecycle_and_privacy(self):
        today = datetime.date.today().isoformat()
        self.client.post("/planner/", {"title": "Read ch. 4", "due": today})
        self.client.post("/planner/", {"title": "", "due": today})  # invalid, not saved
        task = Task.objects.get()
        groups = {k: items for k, _, items in self.client.get("/planner/").context["groups"]}
        self.assertEqual(groups["today"][0]["title"], "Read ch. 4")
        self.client.post(f"/planner/{task.id}/toggle/")
        task.refresh_from_db()
        self.assertTrue(task.done)
        self.assertNotIn("today", {k for k, _, _ in self.client.get("/planner/").context["groups"]})
        self.client_login(self.pat)  # another student cannot touch it
        self.assertEqual(self.client.post(f"/planner/{task.id}/delete/").status_code, 404)
        self.assertTrue(Task.objects.filter(id=task.id).exists())
        self.client_login(self.sam)
        self.client.post(f"/planner/{task.id}/delete/")
        self.assertFalse(Task.objects.exists())

    def test_requires_student_login(self):
        self.client.cookies.clear()
        self.assertEqual(self.client.get("/planner/").status_code, 302)
