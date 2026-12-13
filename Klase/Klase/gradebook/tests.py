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

    def test_page_title_is_gradebook(self):
        # the top bar breadcrumb is taken from <title>; Figma calls the page Gradebook
        self.login(instructor_email=self.ins.email, instructor_id=str(self.ins.instructor_id))
        self.assertContains(self.client.get("/gradebook/1/"), "<title>Gradebook | Klase</title>")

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


class InstructorStudentsTests(GradebookTests):
    def as_ins(self, who=None):
        who = who or self.ins
        self.client.cookies.clear()
        s = self.client.session
        s["instructor_email"], s["instructor_id"] = who.email, str(who.instructor_id)
        s.save()

    def test_roster_statuses_progress_and_grade(self):
        self.as_ins()
        rows = {r["student"].name: r for r in self.client.get("/students/").context["rows"]}
        self.assertEqual(set(rows), {"Sam", "Pat"})
        self.assertEqual(rows["Sam"]["progress"], 100)  # submitted both assignments
        self.assertEqual(rows["Sam"]["status"], "On track")
        self.assertEqual(rows["Pat"]["status"], "Not started")
        self.assertEqual(rows["Pat"]["progress"], 0)
        self.assertIsNone(rows["Pat"]["percent"])

    def test_tabs_and_search(self):
        self.as_ins()
        r = self.client.get("/students/?tab=notstarted")
        self.assertEqual([x["student"].name for x in r.context["rows"]], ["Pat"])
        self.assertEqual(r.context["counts"]["all"], 2)
        r = self.client.get("/students/?q=sam")
        self.assertEqual([x["student"].name for x in r.context["rows"]], ["Sam"])

    def test_only_the_instructors_own_courses_and_students(self):
        self.as_ins(self.other)  # has no courses
        r = self.client.get("/students/?course=1")
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, "Sam")
        self.assertContains(r, "Create a course")
        csv = self.client.get("/students/export.csv?course=1").content.decode()
        self.assertNotIn("Sam", csv)

    def test_signed_out_and_students_are_sent_to_login(self):
        self.client.cookies.clear()
        for url in ("/students/", "/students/export.csv"):
            self.assertEqual(self.client.get(url).status_code, 302)
        self.client.cookies.clear()
        self.login(student_email=self.sam.email, student_id=str(self.sam.student_id))
        self.assertEqual(self.client.get("/students/").status_code, 302)

    def test_csv_export_and_formula_cells_are_neutralised(self):
        self.pat.name = "=cmd()"
        self.pat.save()
        self.as_ins()
        r = self.client.get("/students/export.csv?course=1")
        self.assertEqual(r["Content-Type"].split(";")[0], "text/csv")
        body = r.content.decode()
        self.assertIn("Name,Email,Progress %,Grade %,Status", body)
        self.assertIn("'=cmd()", body)
        self.assertIn("Sam,s@x.edu,100", body)


class InstructorAnalyticsTests(InstructorStudentsTests):
    def test_numbers_for_the_fixture(self):
        self.as_ins()
        r = self.client.get("/analytics/")
        self.assertEqual(r.status_code, 200)
        c = r.context
        self.assertEqual(c["n"], 2)
        self.assertEqual(c["submitting"], 1)  # only Sam submitted
        self.assertEqual(c["on_time"], 100)   # both deadlines are tomorrow
        self.assertEqual(sum(d["n"] for d in c["dist"]), 1)  # only Sam has a graded percent
        self.assertEqual([b["title"] for b in c["bars"]][:1], ["Lab 1"])
        self.assertEqual(c["trend"][-1]["n"], 1)
        self.assertEqual([x["student"].name for x in c["attention"]], ["Pat"])

    def test_grade_bands_use_en_dashes_as_in_figma(self):
        self.as_ins()
        self.assertContains(self.client.get("/analytics/"), "90\u2013100%")

    def test_refused_for_signed_out_students_and_other_instructors_see_nothing(self):
        self.client.cookies.clear()
        self.assertEqual(self.client.get("/analytics/").status_code, 302)
        self.login(student_email=self.sam.email, student_id=str(self.sam.student_id))
        self.assertEqual(self.client.get("/analytics/").status_code, 302)
        self.as_ins(self.other)
        r = self.client.get("/analytics/?course=1")
        self.assertNotContains(r, "Sam")
        self.assertContains(r, "Create a course")
