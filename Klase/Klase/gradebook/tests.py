import datetime
from decimal import Decimal

from django.conf import settings
from django.test import TestCase

from main.models import Assignment, Course, Instructor, Student, Submission
from quizzes.models import Attempt, Choice, Question, Quiz


class GradebookTests(TestCase):
    def setUp(self):
        self.ins = Instructor.objects.create(name="Ines", email="i@x.edu", password="x")
        self.other = Instructor.objects.create(name="Oto", email="o@x.edu", password="x")
        self.sam = Student.objects.create(name="Sam", email="s@x.edu", password="x")
        self.pat = Student.objects.create(name="Pat", email="p@x.edu", password="x")
        self.out = Student.objects.create(name="Out", email="out@x.edu", password="x")
        self.course = Course.objects.create(code=1, title="DB", Instructor=self.ins, studentKey=1, InstructorKey=2)
        self.sam.course.add(self.course)
        self.pat.course.add(self.course)
        due = datetime.datetime.now() + datetime.timedelta(days=1)
        self.a1 = Assignment.objects.create(course_code=self.course, title="Lab 1", description="d", deadline=due, marks=20)
        self.a2 = Assignment.objects.create(course_code=self.course, title="Lab 2", description="d", deadline=due, marks=30)
        Submission.objects.create(assignment=self.a1, student=self.sam, file="x", marks=15)
        Submission.objects.create(assignment=self.a2, student=self.sam, file="x")  # submitted, not graded
        quiz = Quiz.objects.create(course=self.course, title="Q", published=True, max_attempts=3)
        q = Question.objects.create(quiz=quiz, text="?", points=10)
        good = Choice.objects.create(question=q, text="a", is_correct=True)
        Choice.objects.create(question=q, text="b")
        for pick in (None, good):  # first attempt 0, second 10: best counts
            a = Attempt.objects.create(quiz=quiz, student=self.sam)
            a.finish({q.id: pick.id} if pick else {})
        draft = Quiz.objects.create(course=self.course, title="Draft", published=False)
        q2 = Question.objects.create(quiz=draft, text="?", points=5)
        Choice.objects.create(question=q2, text="a", is_correct=True)

    def login(self, **session):
        s = self.client.session
        for k, v in session.items():
            s[k] = v
        s.save()
        self.client.cookies[settings.SESSION_COOKIE_NAME] = s.session_key

    def test_instructor_sees_all_students_with_percent(self):
        self.login(instructor_email=self.ins.email, instructor_id=str(self.ins.instructor_id))
        r = self.client.get("/gradebook/1/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual([i["title"] for i in r.context["items"]], ["Lab 1", "Lab 2", "Q"])  # no draft quiz
        rows = {row["student"].name: row for row in r.context["rows"]}
        self.assertEqual(rows["Sam"]["cells"], [Decimal("15"), None, Decimal("10")])
        self.assertEqual(rows["Sam"]["percent"], Decimal("83.3"))  # 25 of 30; ungraded Lab 2 is left out, not zero
        self.assertIsNone(rows["Pat"]["percent"])

    def test_student_sees_only_own_row(self):
        self.login(student_email=self.sam.email, student_id=str(self.sam.student_id))
        r = self.client.get("/gradebook/1/")
        self.assertEqual([row["student"].name for row in r.context["rows"]], ["Sam"])
        self.assertContains(r, "83.3%")
        self.assertContains(r, "Not graded")

    def test_access_control(self):
        self.assertEqual(self.client.get("/gradebook/1/").status_code, 302)
        self.login(student_email=self.out.email, student_id=str(self.out.student_id))
        self.assertEqual(self.client.get("/gradebook/1/").status_code, 302)
        self.login(instructor_email=self.other.email, instructor_id=str(self.other.instructor_id))
        self.assertEqual(self.client.get("/gradebook/1/").status_code, 302)


class MyGradesTests(GradebookTests):
    def as_student(self, student):
        self.login(student_email=student.email, student_id=str(student.student_id))

    def test_requires_student_login(self):
        self.assertEqual(self.client.get("/grades/").status_code, 302)
        self.login(instructor_email=self.ins.email, instructor_id=str(self.ins.instructor_id))
        self.assertEqual(self.client.get("/grades/").status_code, 302)

    def test_overview_uses_gradebook_percent_and_letter(self):
        self.as_student(self.sam)
        r = self.client.get("/grades/")
        self.assertEqual(r.status_code, 200)
        # 15/20 on Lab 1 + best quiz 10/10 = 25/30 = 83.3%; ungraded Lab 2 is not zero
        self.assertEqual(r.context["courses"][0]["percent"], Decimal("83.3"))
        self.assertEqual(r.context["courses"][0]["letter"], "B")
        self.assertEqual(r.context["average"], 83)
        self.assertEqual(r.context["graded"], 2)
        self.assertContains(r, "My grades")

    def test_student_without_courses_or_grades(self):
        self.as_student(self.out)
        r = self.client.get("/grades/")
        self.assertContains(r, "not enrolled")
        self.assertIsNone(r.context["average"])

    def test_needs_attention_lists_unsubmitted_due_soon(self):
        self.as_student(self.pat)  # Pat submitted nothing; both labs are due within a day
        r = self.client.get("/grades/")
        self.assertEqual({a["title"] for a in r.context["attention"]}, {"Lab 1", "Lab 2"})
        self.assertEqual(r.context["on_time"], None)

    def test_letter_scale(self):
        from gradebook.views import letter
        self.assertEqual([letter(x) for x in (None, 95, 92, 85, 81, 70, 59)], [None, "A", "A-", "B", "B-", "C-", "F"])
