import datetime

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from django.test import Client, TestCase
from django.utils import timezone

from main.models import Course, Instructor, Student
from throttle.models import AdminLoginEvent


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

    def test_users_page_title_names_the_page(self):
        # the top bar breadcrumb is taken from <title>; it used to read "Administration" on the Users page
        self.client.force_login(self.admin)
        self.assertContains(self.client.get("/manage/"), "<title>Users | Klase</title>")
        self.assertContains(self.client.get(f"/manage/students/{self.sam.pk}/"), "<title>Sam | Klase</title>")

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
        self.assertContains(self.client.get("/my/"), "Explore Courses")
        self.assertContains(self.client.get("/my/"), "Search courses")


class ReportsTests(AdminAreaTests):
    """Inherits the fixtures; adds the reports page."""

    def setUp(self):
        super().setUp()
        import datetime
        from main.models import Assignment, Submission
        from messaging.models import Message
        from quizzes.models import Attempt, Quiz
        self.pat = Student.objects.get(name="Pat")
        course = Course.objects.get()
        Course.objects.create(code=2, title="Orphan", studentKey=3, InstructorKey=4)  # no instructor, no students
        a = Assignment.objects.create(course_code=course, title="Lab", description="d",
                                      deadline=datetime.datetime.now(), marks=10)
        Submission.objects.create(assignment=a, student=self.sam, file="x")  # ungraded
        quiz = Quiz.objects.create(course=course, title="Q")
        Attempt.objects.create(quiz=quiz, student=self.sam, submitted_at=datetime.datetime.now(), score=0)
        Attempt.objects.create(quiz=quiz, student=self.sam)  # in progress: not counted
        Message.objects.create(student=self.sam, instructor=self.ins, from_student=True, body="SECRET-BODY-TEXT")
        old = Message.objects.create(student=self.sam, instructor=self.ins, from_student=True, body="old")
        Message.objects.filter(pk=old.pk).update(created=datetime.datetime.now() - datetime.timedelta(weeks=30))
        self.urls.append("/manage/reports/")

    def test_totals_attention_and_weekly_counts(self):
        self.client.force_login(self.admin)
        r = self.client.get("/manage/reports/")
        self.assertEqual(r.status_code, 200)
        totals = dict(r.context["totals"])
        self.assertEqual((totals["Students"], totals["Instructors"], totals["Courses"], totals["Enrollments"]), (2, 1, 2, 1))
        self.assertEqual((totals["Submissions"], totals["Quiz attempts"], totals["Messages"]), (1, 1, 2))
        attention = dict(r.context["attention"])
        self.assertEqual(attention["Courses without an instructor"], 1)
        self.assertEqual(attention["Courses with no students"], 1)
        self.assertEqual(attention["Submissions waiting for a grade"], 1)
        self.assertEqual(attention["Students in no course"], 1)
        this_week = r.context["weeks"][-1]
        self.assertEqual({c["name"]: c["n"] for c in this_week["cells"]},
                         {"Submissions": 1, "Quiz attempts": 1, "Messages": 1})  # the 30-week-old message is outside the window
        self.assertEqual(len(r.context["weeks"]), 8)
        db = next(c for c in r.context["courses"] if c.title == "DB")
        self.assertEqual((db.students_n, db.assignments_n, db.rate), (1, 1, 100))
        self.assertNotContains(r, "SECRET-BODY-TEXT")

    def test_empty_database_renders(self):
        Student.objects.all().delete(); Instructor.objects.all().delete(); Course.objects.all().delete()
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get("/manage/reports/").status_code, 200)


class CoursesAdminTests(AdminAreaTests):
    def setUp(self):
        super().setUp()
        self.course = Course.objects.get(code=1)
        self.empty = Course.objects.create(code=2, title="Orphan", studentKey=3, InstructorKey=4)
        self.urls += ["/manage/courses/", "/manage/courses/1/"]

    def test_changes_are_refused_for_everyone_but_staff(self):
        other = Instructor.objects.create(name="Oto", email="o@x.edu", password="x")
        post_urls = [("/manage/courses/1/instructor/", {"instructor_id": str(other.pk)}),
                     ("/manage/courses/1/unenrol/", {"student_id": str(self.sam.pk)})]

        def attempt():
            for url, data in post_urls:
                self.assertRedirects(self.client.post(url, data), "/manage/login/", fetch_redirect_response=False, msg_prefix=url)
            self.course.refresh_from_db()
            self.assertEqual(self.course.Instructor, self.ins)
            self.assertEqual(self.course.students.count(), 1)
        attempt()  # anonymous
        self.session_as_student(); attempt()
        self.client.cookies.clear(); self.session_as_instructor(); attempt()
        self.client.cookies.clear(); self.client.force_login(self.plain_user); attempt()

    def test_list_search_and_filters(self):
        self.client.force_login(self.admin)
        names = lambda qs: [c.title for c in self.client.get("/manage/courses/" + qs).context["page"]]
        self.assertEqual(names(""), ["DB", "Orphan"])
        self.assertEqual(names("?q=orph"), ["Orphan"])
        self.assertEqual(names("?q=1"), ["DB"])  # by code
        self.assertEqual(names("?filter=no_instructor"), ["Orphan"])
        self.assertEqual(names("?filter=no_students"), ["Orphan"])

    def test_assign_change_and_unassign_instructor_with_history(self):
        self.client.force_login(self.admin)
        r = self.client.post("/manage/courses/2/instructor/", {"instructor_id": str(self.ins.pk)})
        self.assertRedirects(r, "/manage/courses/2/")
        self.empty.refresh_from_db()
        self.assertEqual(self.empty.Instructor, self.ins)
        self.client.post("/manage/courses/2/instructor/", {"instructor_id": ""})
        self.empty.refresh_from_db()
        self.assertIsNone(self.empty.Instructor)
        self.client.post("/manage/courses/2/instructor/", {"instructor_id": ""})  # no change, no new entry
        from django.contrib.admin.models import LogEntry
        entries = list(LogEntry.objects.filter(object_id="2").order_by("id"))
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0].user, self.admin)
        self.assertIn("none to Ines", entries[0].change_message)
        self.assertIn("Ines to none", entries[1].change_message)

    def test_bad_instructor_id_changes_nothing(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.post("/manage/courses/1/instructor/", {"instructor_id": "not-a-uuid"}).status_code, 404)
        self.assertEqual(self.client.post("/manage/courses/1/instructor/", {"instructor_id": "00000000-0000-0000-0000-000000000000"}).status_code, 404)
        self.course.refresh_from_db()
        self.assertEqual(self.course.Instructor, self.ins)

    def test_unenrol_keeps_submissions_and_ignores_non_members(self):
        import datetime
        from main.models import Assignment, Submission
        a = Assignment.objects.create(course_code=self.course, title="Lab", description="d", deadline=datetime.datetime.now(), marks=5)
        Submission.objects.create(assignment=a, student=self.sam, file="x")
        self.client.force_login(self.admin)
        pat = Student.objects.get(name="Pat")  # not enrolled
        self.assertEqual(self.client.post("/manage/courses/1/unenrol/", {"student_id": str(pat.pk)}).status_code, 404)
        self.assertEqual(self.course.students.count(), 1)
        self.client.post("/manage/courses/1/unenrol/", {"student_id": str(self.sam.pk)})
        self.assertEqual(self.course.students.count(), 0)
        self.assertEqual(Submission.objects.count(), 1)
        self.assertEqual(self.client.get("/manage/courses/999/").status_code, 404)

    def test_get_never_changes_anything(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get("/manage/courses/1/instructor/").status_code, 405)
        self.assertEqual(self.client.get("/manage/courses/1/unenrol/").status_code, 405)


class ModerationTests(AdminAreaTests):
    def setUp(self):
        super().setUp()
        import datetime
        from discussion.models import InstructorDiscussion, StudentDiscussion
        from messaging.models import Message
        from quizzes.models import Attempt, Quiz
        from studygroups.models import Group, Membership, Post
        self.course = Course.objects.get(code=1)
        self.sd = StudentDiscussion.objects.create(content="student says <script>alert(1)</script>", course=self.course, sent_by=self.sam)
        self.idisc = InstructorDiscussion.objects.create(content="instructor says hi", course=self.course, sent_by=self.ins)
        group = Group.objects.create(name="Crew", owner=self.sam)
        Membership.objects.create(group=group, student=self.sam)
        self.post = Post.objects.create(group=group, author=self.sam, body="group chatter")
        self.quiz = Quiz.objects.create(course=self.course, title="Midterm")
        Attempt.objects.create(quiz=self.quiz, student=self.sam, submitted_at=datetime.datetime.now(), score=0)
        self.dm = Message.objects.create(student=self.sam, instructor=self.ins, from_student=True, body="PRIVATE-DM")
        self.urls += ["/manage/moderation/"] + [f"/manage/moderation/?kind={k}" for k in
                                               ("instructor-discussion", "group-posts", "quizzes")]
        self.targets = {"student-discussion": self.sd, "instructor-discussion": self.idisc,
                        "group-posts": self.post, "quizzes": self.quiz}

    def test_removal_is_refused_for_everyone_but_staff(self):
        def attempt():
            for kind, obj in self.targets.items():
                r = self.client.post(f"/manage/moderation/{kind}/{obj.pk}/delete/")
                self.assertRedirects(r, "/manage/login/", fetch_redirect_response=False, msg_prefix=kind)
                self.assertTrue(type(obj).objects.filter(pk=obj.pk).exists(), kind)
        attempt()
        self.session_as_student(); attempt()
        self.client.cookies.clear(); self.session_as_instructor(); attempt()
        self.client.cookies.clear(); self.client.force_login(self.plain_user); attempt()

    def test_each_kind_lists_searches_and_escapes_content(self):
        self.client.force_login(self.admin)
        for kind, obj in self.targets.items():
            r = self.client.get(f"/manage/moderation/?kind={kind}")
            self.assertEqual([row["id"] for row in r.context["rows"]], [obj.pk], kind)
        body = self.client.get("/manage/moderation/?kind=student-discussion").content.decode()
        self.assertNotIn("<script>alert(1)</script>", body)
        self.assertIn("&lt;script&gt;", body)
        self.assertEqual(self.client.get("/manage/moderation/?kind=group-posts&q=zzz").context["rows"], [])
        self.assertEqual(len(self.client.get("/manage/moderation/?kind=group-posts&q=chatter").context["rows"]), 1)

    def test_remove_each_kind_records_who_what_and_why(self):
        from django.contrib.admin.models import DELETION, LogEntry
        from quizzes.models import Attempt
        self.client.force_login(self.admin)
        for kind, obj in self.targets.items():
            r = self.client.post(f"/manage/moderation/{kind}/{obj.pk}/delete/", {"reason": "spam"})
            self.assertRedirects(r, f"/manage/moderation/?kind={kind}", fetch_redirect_response=False)
            self.assertFalse(type(obj).objects.filter(pk=obj.pk).exists(), kind)
        self.assertFalse(Attempt.objects.exists())  # quiz removal takes its attempts with it
        entries = LogEntry.objects.filter(action_flag=DELETION)
        self.assertEqual(entries.count(), 4)
        self.assertTrue(all(e.user == self.admin and "Reason: spam" in e.change_message for e in entries))
        self.assertTrue(any("group chatter" in e.change_message and "Sam" in e.change_message for e in entries))

    def test_quiz_list_shows_attempt_count(self):
        self.client.force_login(self.admin)
        r = self.client.get("/manage/moderation/?kind=quizzes")
        self.assertEqual(r.context["rows"][0]["attempts"], 1)
        self.assertContains(r, "1 attempt")

    def test_direct_messages_cannot_be_seen_or_removed(self):
        from messaging.models import Message
        self.client.force_login(self.admin)
        for kind in ("messages", "message", "direct-messages"):
            self.assertEqual(self.client.post(f"/manage/moderation/{kind}/{self.dm.pk}/delete/").status_code, 404)
            self.assertNotContains(self.client.get(f"/manage/moderation/?kind={kind}"), "PRIVATE-DM")
        for url in self.urls:
            self.assertNotContains(self.client.get(url), "PRIVATE-DM")
        self.assertTrue(Message.objects.filter(pk=self.dm.pk).exists())

    def test_bad_requests(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(f"/manage/moderation/quizzes/{self.quiz.pk}/delete/").status_code, 405)
        self.assertEqual(self.client.post("/manage/moderation/quizzes/99999/delete/").status_code, 404)
        self.assertTrue(type(self.quiz).objects.filter(pk=self.quiz.pk).exists())


class SupportAdminTests(AdminAreaTests):
    def setUp(self):
        super().setUp()
        from support.models import Ticket
        self.ticket = Ticket.objects.create(student=self.sam, subject="Locked out", body="Please help")
        self.itick = Ticket.objects.create(instructor=self.ins, subject="Grades missing", body="Where?", status="closed")
        self.urls += ["/manage/support/", "/manage/support/?status=all", f"/manage/support/{self.ticket.pk}/"]

    def test_staff_only_for_reading_replying_and_closing(self):
        from support.models import Ticket
        def attempt():
            self.assertRedirects(self.client.post(f"/manage/support/{self.ticket.pk}/", {"body": "x"}), "/manage/login/", fetch_redirect_response=False)
            self.assertRedirects(self.client.post(f"/manage/support/{self.ticket.pk}/status/", {"status": "closed"}), "/manage/login/", fetch_redirect_response=False)
            self.ticket.refresh_from_db()
            self.assertEqual(self.ticket.status, "open")
            self.assertEqual(self.ticket.replies.count(), 0)
        attempt()
        self.session_as_student(); attempt()
        self.client.cookies.clear(); self.session_as_instructor(); attempt()
        self.client.cookies.clear(); self.client.force_login(self.plain_user); attempt()

    def test_list_filters_by_status(self):
        self.client.force_login(self.admin)
        subjects = lambda qs: [t.subject for t in self.client.get("/manage/support/" + qs).context["page"]]
        self.assertEqual(subjects(""), ["Locked out"])
        self.assertEqual(subjects("?status=closed"), ["Grades missing"])
        self.assertEqual(sorted(subjects("?status=all")), ["Grades missing", "Locked out"])
        self.assertEqual(subjects("?status=bogus"), ["Locked out"])

    def test_reply_is_visible_to_the_author_and_close_reopen_is_logged(self):
        from django.contrib.admin.models import LogEntry
        self.client.force_login(self.admin)
        self.client.post(f"/manage/support/{self.ticket.pk}/", {"body": "Try again now"})
        reply = self.ticket.replies.get()
        self.assertTrue(reply.from_staff)
        self.assertEqual(reply.staff, self.admin)
        self.client.post(f"/manage/support/{self.ticket.pk}/status/", {"status": "closed"})
        self.client.post(f"/manage/support/{self.ticket.pk}/status/", {"status": "closed"})  # repeat: no new entry
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.status, "closed")
        self.assertEqual(LogEntry.objects.filter(object_id=str(self.ticket.pk)).count(), 1)
        self.client.post(f"/manage/support/{self.ticket.pk}/status/", {"status": "open"})
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.status, "open")
        self.session_as_student()  # same cookie jar now holds a student session; admin login is separate
        self.client.cookies.clear(); self.session_as_student()
        self.assertContains(self.client.get(f"/support/{self.ticket.pk}/"), "Try again now")

    def test_malformed_requests(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get("/manage/support/9999/").status_code, 404)
        self.assertEqual(self.client.get(f"/manage/support/{self.ticket.pk}/status/").status_code, 405)
        self.client.post(f"/manage/support/{self.ticket.pk}/", {"body": ""})
        self.assertEqual(self.ticket.replies.count(), 0)


class AcademicsAdminTests(AdminAreaTests):
    def setUp(self):
        super().setUp()
        import datetime
        from academics.models import Department, Program, Section, Term
        self.course = Course.objects.get(code=1)
        self.dept = Department.objects.create(name="Computing", code="CS")
        self.program = Program.objects.create(department=self.dept, name="BSc Computing")
        self.term = Term.objects.create(name="Fall 2026", start_date=datetime.date(2026, 8, 1), end_date=datetime.date(2026, 12, 20))
        self.section = Section.objects.create(course=self.course, term=self.term, name="A")
        self.urls += [f"/manage/academics/?kind={k}" for k in ("departments", "programs", "terms", "sections")]
        self.urls += ["/manage/academics/departments/new/", f"/manage/academics/terms/{self.term.pk}/edit/"]
        self.writes = [("/manage/academics/departments/new/", {"name": "Arts", "code": "AR"}),
                       (f"/manage/academics/terms/{self.term.pk}/edit/", {"name": "Hacked", "start_date": "2026-01-01", "end_date": "2026-02-01"}),
                       (f"/manage/academics/sections/{self.section.pk}/delete/", {}),
                       (f"/manage/academics/programs/{self.program.pk}/delete/", {})]

    def test_every_write_is_refused_for_everyone_but_staff(self):
        from academics.models import Department, Section, Term
        def attempt():
            for url, data in self.writes:
                self.assertRedirects(self.client.post(url, data), "/manage/login/", fetch_redirect_response=False, msg_prefix=url)
            self.assertEqual(Department.objects.count(), 1)
            self.term.refresh_from_db()
            self.assertEqual(self.term.name, "Fall 2026")
            self.assertTrue(Section.objects.exists())
        attempt()
        self.session_as_student(); attempt()
        self.client.cookies.clear(); self.session_as_instructor(); attempt()
        self.client.cookies.clear(); self.client.force_login(self.plain_user); attempt()

    def test_lists_show_counts_and_current_term(self):
        import datetime
        from academics.models import Term
        self.client.force_login(self.admin)
        self.dept.courses.add(self.course)
        row = self.client.get("/manage/academics/?kind=departments").context["rows"][0]
        self.assertEqual([v for _, v in row["cells"]], ["Computing", "CS", 1, 1])
        Term.objects.filter(pk=self.term.pk).update(start_date=datetime.date.today(), end_date=datetime.date.today())
        self.assertTrue(self.client.get("/manage/academics/?kind=terms").context["rows"][0]["current"])
        self.assertEqual(self.client.get("/manage/academics/?kind=bogus").context["kind"], "departments")

    def test_create_edit_and_link_courses_with_history(self):
        from academics.models import Department, Program
        from django.contrib.admin.models import ADDITION, CHANGE, LogEntry
        self.client.force_login(self.admin)
        r = self.client.post("/manage/academics/departments/new/", {"name": "Arts", "code": "AR", "courses": [self.course.pk]})
        self.assertRedirects(r, "/manage/academics/?kind=departments", fetch_redirect_response=False)
        arts = Department.objects.get(code="AR")
        self.assertEqual(list(arts.courses.all()), [self.course])
        self.client.post(f"/manage/academics/departments/{arts.pk}/edit/", {"name": "Fine Arts", "code": "AR"})
        arts.refresh_from_db()
        self.assertEqual((arts.name, arts.courses.count()), ("Fine Arts", 0))
        flags = list(LogEntry.objects.filter(object_id=str(arts.pk)).order_by("id").values_list("action_flag", flat=True))
        self.assertEqual(flags, [ADDITION, CHANGE])
        # duplicate codes and programs are rejected by the form, not by a server error
        self.assertEqual(self.client.post("/manage/academics/departments/new/", {"name": "X", "code": "AR"}).status_code, 200)
        self.assertEqual(Department.objects.count(), 2)
        self.client.post("/manage/academics/programs/new/", {"department": self.dept.pk, "name": "BSc Computing"})
        self.assertEqual(Program.objects.count(), 1)

    def test_term_dates_are_validated(self):
        from academics.models import Term
        self.client.force_login(self.admin)
        r = self.client.post("/manage/academics/terms/new/", {"name": "Backwards", "start_date": "2027-05-01", "end_date": "2027-01-01"})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Term.objects.filter(name="Backwards").exists())

    def test_protected_deletes_are_explained_and_free_ones_are_logged(self):
        from academics.models import Department, Section, Term
        from django.contrib.admin.models import DELETION, LogEntry
        self.client.force_login(self.admin)
        r = self.client.post(f"/manage/academics/terms/{self.term.pk}/delete/", follow=True)  # used by a section
        self.assertContains(r, "Cannot delete Fall 2026")
        self.assertTrue(Term.objects.filter(pk=self.term.pk).exists())
        self.client.post(f"/manage/academics/departments/{self.dept.pk}/delete/")  # has a program
        self.assertTrue(Department.objects.filter(pk=self.dept.pk).exists())
        self.client.post(f"/manage/academics/sections/{self.section.pk}/delete/")
        self.client.post(f"/manage/academics/terms/{self.term.pk}/delete/")
        self.assertFalse(Term.objects.exists())
        self.assertEqual(LogEntry.objects.filter(action_flag=DELETION).count(), 2)

    def test_courses_and_enrolments_are_untouched(self):
        self.client.force_login(self.admin)
        self.client.post(f"/manage/academics/sections/{self.section.pk}/delete/")
        self.assertEqual((Course.objects.count(), self.course.students.count()), (1, 1))
        self.client.post("/manage/academics/kinds/1/delete/")  # unknown kind
        self.assertEqual(self.client.post("/manage/academics/nope/1/delete/").status_code, 404)

    def test_deleting_a_course_removes_its_sections_only(self):
        from academics.models import Section, Term
        self.course.delete()
        self.assertFalse(Section.objects.exists())
        self.assertTrue(Term.objects.exists())


User = get_user_model()


class AdminLoginHardeningTests(TestCase):
    """Generic errors, per-address lockout and the audit log for /manage/login/."""

    def setUp(self):
        User.objects.create_user("boss", password="adm-pass-1", is_staff=True)
        User.objects.create_user("plain", password="plain-pass-1")

    def attempt(self, username, password, ip="10.0.0.1", **extra):
        return self.client.post("/manage/login/", {"username": username, "password": password},
                                REMOTE_ADDR=ip, HTTP_USER_AGENT="TestBrowser/1.0", **extra)

    def test_wrong_password_unknown_user_and_non_admin_get_the_same_message(self):
        texts = set()
        for user, pw in (("boss", "wrong"), ("nobody", "wrong"), ("plain", "plain-pass-1")):
            r = self.attempt(user, pw, ip=f"10.0.1.{len(texts)}")
            self.assertContains(r, "Username or password is incorrect.")
            texts.add(r.content.decode().count("Username or password is incorrect."))
        self.assertEqual(texts, {1})

    def test_audit_log_records_the_real_reason_but_never_the_password(self):
        self.attempt("boss", "wrong-secret-xyz")
        self.attempt("plain", "plain-pass-1")
        self.attempt("boss", "adm-pass-1")
        got = {e.outcome for e in AdminLoginEvent.objects.all()}
        self.assertEqual(got, {"failed", "not_admin", "success"})
        e = AdminLoginEvent.objects.filter(outcome="success").get()
        self.assertEqual((e.username, e.ip, e.user_agent), ("boss", "10.0.0.1", "TestBrowser/1.0"))
        dump = " ".join(str(v) for e in AdminLoginEvent.objects.all() for v in (e.username, e.ip, e.user_agent, e.outcome))
        for secret in ("wrong-secret-xyz", "plain-pass-1", "adm-pass-1"):
            self.assertNotIn(secret, dump)

    def test_attacker_cannot_lock_the_real_admin_out_from_another_address(self):
        for _ in range(5):
            self.attempt("boss", "wrong", ip="203.0.113.9")
        self.assertContains(self.attempt("boss", "adm-pass-1", ip="203.0.113.9"), "Too many failed attempts")
        r = self.attempt("boss", "adm-pass-1", ip="198.51.100.7")  # the admin, somewhere else
        self.assertRedirects(r, "/manage/", fetch_redirect_response=False)

    def test_one_address_is_limited_across_many_usernames(self):
        for i in range(20):
            self.attempt(f"guess{i}", "x", ip="203.0.113.50")
        self.assertContains(self.attempt("boss", "adm-pass-1", ip="203.0.113.50"), "Too many failed attempts")

    def test_one_username_is_limited_across_many_addresses(self):
        for i in range(30):
            self.attempt("boss", "x", ip=f"192.0.2.{i + 1}")
        self.assertContains(self.attempt("boss", "adm-pass-1", ip="192.0.2.200"), "Too many failed attempts")

    def test_locked_page_shows_only_the_lockout_message(self):
        for _ in range(5):
            self.attempt("boss", "wrong")
        r = self.attempt("boss", "adm-pass-1")  # even the right password is refused while blocked
        self.assertContains(r, "Too many failed attempts")
        self.assertNotContains(r, "Username or password is incorrect.")
        self.assertContains(r, 'value="boss"')
        self.assertContains(r, "disabled")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_locked_attempts_are_logged_once_a_minute(self):
        for _ in range(5):
            self.attempt("boss", "wrong")
        for _ in range(4):
            self.attempt("boss", "wrong")
        self.assertEqual(AdminLoginEvent.objects.filter(outcome="locked").count(), 1)

    def test_old_audit_entries_are_purged_on_the_next_sign_in(self):
        AdminLoginEvent.objects.create(created=datetime.datetime.now() - datetime.timedelta(days=91), username="old", outcome="failed")
        self.attempt("boss", "adm-pass-1")
        self.assertFalse(AdminLoginEvent.objects.filter(username="old").exists())

    def test_login_activity_page_is_staff_only_and_lists_events(self):
        self.attempt("someone", "x")
        self.client.cookies.clear()
        self.assertRedirects(self.client.get("/manage/login-activity/"), "/manage/login/", fetch_redirect_response=False)
        self.attempt("boss", "adm-pass-1")
        r = self.client.get("/manage/login-activity/")
        self.assertContains(r, "someone")
        self.assertContains(r, "Wrong username or password")

    def test_page_markup_is_accessible_and_self_contained(self):
        body = self.client.get("/manage/login/").content.decode()
        for needle in ('autocomplete="username"', 'autocomplete="current-password"', 'aria-controls="id_password"',
                       '<meta name="robots" content="noindex">', "prefers-reduced-motion", 'lang="en"'):
            self.assertIn(needle, body)
        self.assertNotIn("cdn.jsdelivr", body)
        self.assertEqual(self.client.get("/manage/login/")["Cache-Control"].split(",")[0].strip(), "max-age=0")


class AdminSessionTests(TestCase):
    """Server-side sessions: logout and idle timeout really end the admin session."""

    def setUp(self):
        self.user = User.objects.create_user("boss", password="adm-pass-1", is_staff=True)

    def sign_in(self, client=None):
        client = client or self.client
        return client.post("/manage/login/", {"username": "boss", "password": "adm-pass-1"})

    def test_sessions_are_stored_in_the_database(self):
        self.assertTrue(settings.SESSION_ENGINE.endswith("backends.db"))

    def test_a_copied_session_cookie_stops_working_after_logout(self):
        self.sign_in()
        stolen = self.client.cookies[settings.SESSION_COOKIE_NAME].value
        self.client.post("/manage/logout/")
        thief = Client()
        thief.cookies[settings.SESSION_COOKIE_NAME] = stolen
        self.assertRedirects(thief.get("/manage/"), "/manage/login/", fetch_redirect_response=False)

    def test_admin_session_has_an_idle_timeout_and_it_renews_on_use(self):
        self.sign_in()
        self.assertEqual(self.client.session.get_expiry_age(), settings.ADMIN_IDLE_MINUTES * 60)
        row = Session.objects.get()
        row.expire_date = timezone.now() + datetime.timedelta(minutes=2)
        row.save()
        self.assertEqual(self.client.get("/manage/").status_code, 200)
        self.assertGreater(Session.objects.get().expire_date, timezone.now() + datetime.timedelta(minutes=settings.ADMIN_IDLE_MINUTES - 2))

    def test_idle_admin_is_sent_to_login_with_an_explanation(self):
        self.sign_in()
        Session.objects.update(expire_date=timezone.now() - datetime.timedelta(seconds=1))
        r = self.client.get("/manage/")
        self.assertRedirects(r, "/manage/login/?expired=1", fetch_redirect_response=False)
        page = self.client.get("/manage/login/?expired=1")
        self.assertContains(page, "Your session ended")
        self.assertRedirects(self.client.get("/manage/"), "/manage/login/", fetch_redirect_response=False)  # shown once

    def test_never_signed_in_visitor_gets_no_timeout_message(self):
        self.assertRedirects(self.client.get("/manage/"), "/manage/login/", fetch_redirect_response=False)

    def test_changing_the_password_ends_other_sessions(self):
        self.sign_in()
        self.user.set_password("new-adm-pass-9")
        self.user.save()
        self.assertRedirects(self.client.get("/manage/"), "/manage/login/?expired=1", fetch_redirect_response=False)

    def test_expired_sessions_are_purged_on_sign_in(self):
        Session.objects.create(session_key="stale", session_data="x", expire_date=timezone.now() - datetime.timedelta(days=1))
        self.sign_in()
        self.assertFalse(Session.objects.filter(session_key="stale").exists())

    def test_student_sessions_keep_their_own_lifetime(self):
        s = self.client.session
        s["student_email"] = "s@x.edu"
        s.save()
        self.assertTrue(self.client.session.get_expire_at_browser_close())


class AdminCachingTests(TestCase):
    def test_admin_pages_are_not_cacheable(self):
        User.objects.create_user("boss", password="adm-pass-1", is_staff=True)
        self.client.post("/manage/login/", {"username": "boss", "password": "adm-pass-1"})
        for url in ("/manage/", "/manage/login-activity/"):
            self.assertIn("no-store", self.client.get(url)["Cache-Control"], url)


class AdminLoginWordingTests(TestCase):
    def test_admin_login_says_log_in_not_sign_in(self):
        html = self.client.get("/manage/login/").content.decode()
        self.assertIn("Administrator login", html)
        self.assertIn(">Log in<", html)
        self.assertNotIn("ign in", html)


class AdminExportAndFilterTests(AdminAreaTests):
    def setUp(self):
        super().setUp()
        self.course = Course.objects.get(code=1)

    def test_exports_refuse_everyone_but_staff(self):
        exports = ["/manage/export/users.csv", "/manage/export/courses.csv"]
        for url in exports:
            self.assertRedirects(self.client.get(url), "/manage/login/", fetch_redirect_response=False)
        self.session_as_student()
        for url in exports:
            self.assertRedirects(self.client.get(url), "/manage/login/", fetch_redirect_response=False)
        self.client.cookies.clear()
        self.client.force_login(self.plain_user)
        for url in exports:
            self.assertRedirects(self.client.get(url), "/manage/login/", fetch_redirect_response=False)

    def test_users_csv_contents_filters_and_audit_entry(self):
        from django.contrib.admin.models import LogEntry
        self.client.force_login(self.admin)
        r = self.client.get("/manage/export/users.csv?role=student&q=sam")
        self.assertEqual(r["Content-Type"], "text/csv; charset=utf-8")
        self.assertIn("attachment", r["Content-Disposition"])
        self.assertIn("no-store", r["Cache-Control"])
        lines = r.content.decode().strip().splitlines()
        self.assertEqual(lines[0], "Name,Email,Role,Courses")
        self.assertTrue(all("sam" in l.lower() for l in lines[1:]))
        self.assertTrue(LogEntry.objects.filter(change_message__contains="Exported students").exists())

    def test_csv_neutralises_spreadsheet_formulas(self):
        from siteadmin.views import _csv_cell
        self.assertEqual([_csv_cell(x) for x in ("=1+1", "+1", "-1", "@SUM(A1)", "ok", None, 5)],
                         ["'=1+1", "'+1", "'-1", "'@SUM(A1)", "ok", "", "5"])

    def test_courses_department_filter_and_export(self):
        from academics.models import Department
        self.client.force_login(self.admin)
        dept = Department.objects.create(name="Computing", code="CS")
        dept.courses.add(self.course)
        r = self.client.get("/manage/courses/?department=%d" % dept.id)
        self.assertEqual([c.pk for c in r.context["page"]], [self.course.pk])
        self.assertContains(r, "Computing")
        csv_text = self.client.get("/manage/export/courses.csv?department=%d" % dept.id).content.decode()
        self.assertIn("Computing", csv_text)
        self.assertEqual(self.client.get("/manage/courses/?department=abc").status_code, 200)


class ReportsChartTests(ReportsTests):
    def get(self):
        self.client.force_login(self.admin)
        return self.client.get("/manage/reports/")

    def test_trend_matches_the_table_and_is_drawn_as_svg(self):
        r = self.get()
        self.assertContains(r, 'class="k-chart"')
        self.assertContains(r, "<polyline")
        week_sums = [sum(c["n"] for c in w["cells"]) for w in r.context["weeks"]]
        self.assertEqual([t["n"] for t in r.context["trend"]], week_sums)
        self.assertGreater(week_sums[-1], 0)  # the fixture's submission, attempt and messages are this week
        self.assertTrue(all(10 <= t["y"] <= 150 and 20 <= t["x"] <= 460 for t in r.context["trend"]))

    def test_message_contents_still_never_appear(self):
        self.assertNotContains(self.get(), "SECRET-BODY-TEXT")

    def test_enrollment_by_department(self):
        from academics.models import Department
        self.assertContains(self.get(), "No departments yet")
        d = Department.objects.create(name="Computing", code="CS")
        d.courses.add(Course.objects.get(code=1))
        r = self.get()
        self.assertEqual([(x["name"], x["n"], x["pct"]) for x in r.context["by_dept"]], [("Computing", 1, 100)])
        self.assertContains(r, "Enrollment by department")


class SuspendTests(AdminAreaTests):
    def post(self, role, person, action="suspend"):
        return self.client.post("/manage/%s/%s/suspend/" % (role, person.pk), {"action": action})

    def login_form(self, email, password):
        return self.client.post("/login/", {"email": email, "password": password})

    def test_only_staff_can_suspend_and_get_is_refused(self):
        self.assertRedirects(self.post("student", self.sam), "/manage/login/", fetch_redirect_response=False)
        self.session_as_student()
        self.assertRedirects(self.post("student", self.sam), "/manage/login/", fetch_redirect_response=False)
        self.client.cookies.clear()
        self.client.force_login(self.plain_user)
        self.assertRedirects(self.post("student", self.sam), "/manage/login/", fetch_redirect_response=False)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get("/manage/student/%s/suspend/" % self.sam.pk).status_code, 405)
        self.sam.refresh_from_db()
        self.assertFalse(self.sam.suspended)

    def test_suspended_account_cannot_log_in_but_wrong_password_reveals_nothing(self):
        self.client.force_login(self.admin)
        self.post("student", self.sam)
        self.post("instructor", self.ins)
        self.client.logout()
        for email, pw in (("sam@x.edu", "pw-sam-7731"), ("i@x.edu", "pw-ines-5521")):
            r = self.login_form(email, pw)
            self.assertContains(r, "account is suspended")
            self.assertNotIn("student_email", self.client.session)
            self.assertNotIn("instructor_email", self.client.session)
        r = self.login_form("sam@x.edu", "wrong-password")
        self.assertContains(r, "Invalid login credentials")
        self.assertNotContains(r, "suspended")

    def test_suspending_signs_the_person_out_and_restore_lets_them_back_in(self):
        self.assertRedirects(self.login_form("sam@x.edu", "pw-sam-7731"), "/my/", fetch_redirect_response=False)
        self.assertEqual(self.client.get("/my/").status_code, 200)
        student_cookie = dict(self.client.cookies)
        admin = Client()
        admin.force_login(self.admin)
        admin.post("/manage/student/%s/suspend/" % self.sam.pk, {"action": "suspend"})
        self.client.cookies.update(student_cookie)
        self.assertEqual(self.client.get("/my/").status_code, 302)  # their old session is gone
        admin.post("/manage/student/%s/suspend/" % self.sam.pk, {"action": "restore"})
        self.assertRedirects(self.login_form("sam@x.edu", "pw-sam-7731"), "/my/", fetch_redirect_response=False)

    def test_actions_are_validated_and_recorded(self):
        from django.contrib.admin.models import LogEntry
        self.client.force_login(self.admin)
        self.assertEqual(self.post("student", self.sam, "banana").status_code, 400)
        self.assertEqual(self.client.post("/manage/teacher/%s/suspend/" % self.sam.pk, {"action": "suspend"}).status_code, 404)
        self.post("student", self.sam)
        self.assertTrue(LogEntry.objects.filter(change_message__startswith="Suspended sam@x.edu").exists())
        r = self.client.get("/manage/students/%s/" % self.sam.pk)
        self.assertContains(r, "Restore account")
        self.assertContains(self.client.get("/manage/?role=student"), "Suspended")
