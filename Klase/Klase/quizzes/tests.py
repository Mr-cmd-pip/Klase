import datetime

from django.conf import settings
from django.test import TestCase

from main.models import Course, Instructor, Student

from .models import Attempt, Choice, Question, Quiz


class QuizTests(TestCase):
    def setUp(self):
        self.ins = Instructor.objects.create(name="Ines", email="i@x.edu", password="x")
        self.other_ins = Instructor.objects.create(name="Oto", email="o@x.edu", password="x")
        self.stu = Student.objects.create(name="Sam", email="s@x.edu", password="x")
        self.outsider = Student.objects.create(name="Out", email="out@x.edu", password="x")
        self.course = Course.objects.create(code=1, title="DB", Instructor=self.ins, studentKey=11, InstructorKey=12)
        self.stu.course.add(self.course)
        self.quiz = Quiz.objects.create(course=self.course, title="Q1", published=True, max_attempts=2, time_limit_minutes=10)
        self.q1 = self._question("2+2?", ["3", "4"], 1, points=2)
        self.q2 = self._question("Sky is blue", ["True", "False"], 0, points=1)

    def _question(self, text, choices, correct, points=1):
        q = Question.objects.create(quiz=self.quiz, text=text, points=points)
        for i, c in enumerate(choices):
            Choice.objects.create(question=q, text=c, is_correct=i == correct)
        return q

    def login(self, **session):
        s = self.client.session
        for k, v in session.items():
            s[k] = v
        s.save()
        self.client.cookies[settings.SESSION_COOKIE_NAME] = s.session_key

    def as_student(self, who=None):
        who = who or self.stu
        self.login(student_email=who.email, student_id=str(who.student_id))

    def as_instructor(self, who=None):
        who = who or self.ins
        self.login(instructor_email=who.email, instructor_id=str(who.instructor_id))

    def answers(self, *picks):
        return {f"q_{q.id}": q.choices.all()[i].id for q, i in picks}

    def test_grading_and_foreign_choice_ignored(self):
        a = Attempt.objects.create(quiz=self.quiz, student=self.stu)
        foreign = self.q2.choices.first().id  # belongs to q2, offered for q1
        a.finish({self.q1.id: foreign, self.q2.id: self.q2.choices.first().id})
        self.assertEqual(a.score, 1)
        a2 = Attempt.objects.create(quiz=self.quiz, student=self.stu)
        a2.finish({self.q1.id: self.q1.choices.all()[1].id, self.q2.id: self.q2.choices.first().id})
        self.assertEqual(a2.score, 3)

    def test_expired_attempt_scores_zero(self):
        a = Attempt.objects.create(quiz=self.quiz, student=self.stu)
        Attempt.objects.filter(id=a.id).update(started_at=datetime.datetime.now() - datetime.timedelta(minutes=30))
        a.refresh_from_db()
        a.finish({self.q1.id: self.q1.choices.all()[1].id})
        self.assertEqual(a.score, 0)

    def test_take_flow_and_attempt_limit(self):
        self.as_student()
        url = f"/quizzes/1/{self.quiz.id}/take/"
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.client.get(url).status_code, 200)  # resumes, no second attempt
        self.assertEqual(self.quiz.attempts.count(), 1)
        r = self.client.post(url, self.answers((self.q1, 1), (self.q2, 0)))
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.quiz.attempts.get().score, 3)
        self.client.get(url); self.client.post(url, {})
        self.assertEqual(self.quiz.attempts.count(), 2)
        self.client.get(url)  # third try refused
        self.assertEqual(self.quiz.attempts.count(), 2)

    def test_unpublished_hidden_and_students_cannot_manage(self):
        Quiz.objects.filter(id=self.quiz.id).update(published=False)
        self.as_student()
        self.assertEqual(self.client.get(f"/quizzes/1/{self.quiz.id}/take/").status_code, 404)
        self.assertEqual(self.client.get("/quizzes/1/new/").status_code, 302)
        self.assertEqual(self.client.post(f"/quizzes/1/{self.quiz.id}/publish/").status_code, 302)
        self.quiz.refresh_from_db()
        self.assertFalse(self.quiz.published)

    def test_outsiders_and_other_instructors_denied(self):
        self.as_student(self.outsider)
        self.assertEqual(self.client.get("/quizzes/1/").status_code, 302)
        self.as_instructor(self.other_ins)
        self.assertEqual(self.client.get(f"/quizzes/1/{self.quiz.id}/results/").status_code, 302)
        self.assertEqual(self.client.post(f"/quizzes/1/{self.quiz.id}/delete/").status_code, 302)
        self.assertTrue(Quiz.objects.filter(id=self.quiz.id).exists())

    def test_student_cannot_view_another_students_attempt(self):
        a = Attempt.objects.create(quiz=self.quiz, student=self.stu)
        a.finish({})
        other = Student.objects.create(name="Pat", email="p@x.edu", password="x")
        other.course.add(self.course)
        self.as_student(other)
        self.assertEqual(self.client.get(f"/quizzes/1/{self.quiz.id}/attempt/{a.id}/").status_code, 302)
        self.as_student()
        self.assertEqual(self.client.get(f"/quizzes/1/{self.quiz.id}/attempt/{a.id}/").status_code, 200)

    def test_instructor_builds_and_publishes_quiz(self):
        self.as_instructor()
        r = self.client.post("/quizzes/1/new/", {"title": "Mid", "instructions": "", "time_limit_minutes": "", "max_attempts": 1})
        quiz = Quiz.objects.get(title="Mid")
        self.assertRedirects(r, f"/quizzes/1/{quiz.id}/")
        url = f"/quizzes/1/{quiz.id}/"
        self.client.post(f"{url}publish/")
        quiz.refresh_from_db()
        self.assertFalse(quiz.published)  # no questions yet
        bad = self.client.post(url, {"text": "x", "kind": "mc", "points": 1, "choices": "only one", "correct": 1})
        self.assertEqual(bad.status_code, 200)
        self.assertEqual(quiz.questions.count(), 0)
        self.client.post(url, {"text": "x", "kind": "mc", "points": 1, "choices": "a\nb", "correct": 2})
        self.client.post(url, {"text": "y", "kind": "tf", "points": 1, "correct_tf": "false"})
        self.assertEqual(quiz.questions.count(), 2)
        self.assertEqual(quiz.questions.get(text="x").correct_choice().text, "b")
        self.assertEqual(quiz.questions.get(text="y").correct_choice().text, "False")
        self.client.post(f"{url}publish/")
        quiz.refresh_from_db()
        self.assertTrue(quiz.published)

    def test_questions_locked_after_attempts(self):
        Attempt.objects.create(quiz=self.quiz, student=self.stu)
        self.as_instructor()
        self.client.post(f"/quizzes/1/{self.quiz.id}/question/{self.q1.id}/delete/")
        self.assertTrue(Question.objects.filter(id=self.q1.id).exists())

    def test_pages_render(self):
        a = Attempt.objects.create(quiz=self.quiz, student=self.stu)
        a.finish({self.q1.id: self.q1.choices.all()[1].id})
        base = f"/quizzes/1/{self.quiz.id}/"
        self.as_student()
        for url in ("/quizzes/1/", f"{base}attempt/{a.id}/"):
            self.assertContains(self.client.get(url), "k-sidebar")
        self.assertContains(self.client.get("/quizzes/1/"), "Q1")
        self.as_instructor()
        for url in ("/quizzes/1/", "/quizzes/1/new/", base, f"{base}results/", f"{base}attempt/{a.id}/"):
            self.assertContains(self.client.get(url), "k-sidebar")


class QuizOverviewTests(QuizTests):
    def url(self, quiz=None):
        return "/quizzes/%s/%s/overview/" % (self.course.code, (quiz or self.quiz).id)

    def test_overview_shows_details_and_does_not_start_an_attempt(self):
        self.as_student()
        before = Attempt.objects.count()
        r = self.client.get(self.url())
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Before you start")
        self.assertContains(r, "Start quiz")
        self.assertContains(r, "Not started")
        self.assertEqual(Attempt.objects.count(), before)  # only Start creates an attempt

    def test_overview_denied_for_instructor_draft_and_outsiders(self):
        self.as_instructor()
        self.assertEqual(self.client.get(self.url()).status_code, 302)
        self.client.cookies.clear()
        self.as_student()
        draft = Quiz.objects.create(course=self.course, title="Draft", published=False)
        self.assertEqual(self.client.get(self.url(draft)).status_code, 404)
        self.client.cookies.clear()
        self.assertEqual(self.client.get(self.url()).status_code, 302)

    def test_no_attempts_left_has_no_start_button(self):
        self.as_student()
        for _ in range(self.quiz.max_attempts):
            Attempt.objects.create(quiz=self.quiz, student=self.stu).finish({})
        r = self.client.get(self.url())
        self.assertContains(r, "No attempts left")
        self.assertNotContains(r, "Start quiz")
        self.assertNotContains(r, "Retry quiz")
