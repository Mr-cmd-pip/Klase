import datetime

from django.conf import settings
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
        self.assertContains(r, "1 of 2 assignments submitted")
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
