from django.conf import settings
from django.test import TestCase

from .models import Course, Instructor, Student


class SessionCase(TestCase):
    def setUp(self):
        self.instructor = Instructor.objects.create(name="Ines", email="i@x.edu", password="pw-ines-1")
        self.student = Student.objects.create(name="Sam", email="s@x.edu", password="pw-sam-1")
        self.course = Course.objects.create(
            code=7, title="Databases", Instructor=self.instructor, studentKey=71, InstructorKey=72)
        self.student.course.add(self.course)

    def login(self, **session):
        s = self.client.session
        for k, v in session.items():
            s[k] = v
        s.save()
        self.client.cookies[settings.SESSION_COOKIE_NAME] = s.session_key

    def as_student(self):
        self.login(student_email=self.student.email, student_id=str(self.student.student_id))


class FlashMessageTests(SessionCase):
    def test_a_message_shows_once_in_the_app_shell(self):
        self.as_student()
        r = self.client.post("/access/7/", {"key": "000"}, follow=True)
        self.assertContains(r, "Invalid key", count=1)
        self.assertContains(r, 'class="k-messages"', count=1)

    def test_pages_that_used_to_render_their_own_messages_do_not_show_two_regions(self):
        self.as_student()
        r = self.client.post("/groups/join/", {"code": "nope"}, follow=True)
        self.assertLessEqual(r.content.decode().count('class="k-messages"'), 1)


class ErrorPageTests(SessionCase):
    def test_unknown_url_is_a_friendly_404_for_visitors(self):
        r = self.client.get("/no/such/page/")
        self.assertEqual(r.status_code, 404)
        self.assertContains(r, "We can&#x27;t find that page.", status_code=404)
        self.assertContains(r, 'href="/login/"', status_code=404)  # visitors get Log in as the home button
        self.assertNotContains(r, 'action="/search/"', status_code=404)
        self.assertEqual(r["X-Robots-Tag"], "noindex")
        self.assertContains(r, '<meta name="robots" content="noindex">', status_code=404)

    def test_home_button_and_search_follow_the_role(self):
        self.as_student()
        r = self.client.get("/no/such/page/")
        self.assertContains(r, "Go to my courses", status_code=404)
        self.assertContains(r, 'action="/search/"', status_code=404)
        self.assertContains(r, "Contact support", status_code=404)
        self.client.cookies.clear()
        self.login(instructor_email=self.instructor.email, instructor_id=str(self.instructor.instructor_id))
        self.assertContains(self.client.get("/no/such/page/"), "Go to my dashboard", status_code=404)
        self.client.cookies.clear()
        self.login(_auth_user_id="1")
        self.assertContains(self.client.get("/no/such/page/"), "Go to admin area", status_code=404)

    def test_expired_form_shows_the_timed_out_page(self):
        from django.test import Client
        r = Client(enforce_csrf_checks=True).post("/login/", {"email": "a@b.c", "password": "x"})
        self.assertEqual(r.status_code, 403)
        self.assertContains(r, "This page timed out.", status_code=403)

    def test_old_error_url_is_now_a_401_session_ended_page(self):
        r = self.client.get("/error/")
        self.assertEqual(r.status_code, 401)
        self.assertContains(r, "Your session ended.", status_code=401)
        self.assertContains(r, "Log in again", status_code=401)

    def test_400_and_403_handlers(self):
        from django.test import RequestFactory
        from . import error_pages
        rf = RequestFactory()
        for fn, status, text in ((error_pages.bad_request, 400, "didn&#x27;t look right"),
                                 (error_pages.permission_denied, 403, "have access")):
            r = fn(rf.get("/x/"), Exception("secret"))
            self.assertEqual(r.status_code, status)
            self.assertIn(text, r.content.decode())

    def test_500_shows_an_error_id_but_never_exception_details(self):
        from django.test import RequestFactory
        from . import error_pages
        request = RequestFactory().get("/boom/")
        secret = "/Users/dev/klase/secret_settings.py SECRET_KEY=abc123"
        with self.assertLogs("main.error_pages", level="ERROR") as logs:
            error_pages.ErrorIdMiddleware(lambda r: None).process_exception(request, RuntimeError(secret))
        r = error_pages.server_error(request)
        body = r.content.decode()
        self.assertEqual(r.status_code, 500)
        self.assertIn(request.error_id, body)
        self.assertIn(f"error_id={request.error_id}", logs.output[0])
        for leak in (secret, "Traceback", "RuntimeError", "/Users/dev", "abc123"):
            self.assertNotIn(leak, body)
        self.assertEqual(r["Cache-Control"], "no-store")
        self.assertRegex(request.error_id, r"^[0-9A-F]{4}-[0-9A-F]{4}$")

    def test_500_page_renders_without_touching_the_database(self):
        from django.test import RequestFactory
        from . import error_pages
        with self.assertNumQueries(0):
            error_pages.server_error(RequestFactory().get("/boom/"))

    def test_page_has_one_h1_and_decorative_parts_are_hidden_from_screen_readers(self):
        body = self.client.get("/no/such/page/").content.decode()
        self.assertEqual(body.count("<h1"), 1)
        self.assertIn('class="tile" aria-hidden="true"', body)
        self.assertIn('class="code" aria-hidden="true"', body)
        self.assertIn("prefers-reduced-motion", body)


class MinorFixTests(SessionCase):
    """B11 favicon, B13 CSP header, B14 group join link."""

    def test_favicon_is_not_a_404(self):
        r = self.client.get("/favicon.ico")
        self.assertEqual(r.status_code, 301)
        self.assertTrue(r["Location"].endswith("images/figma/logo.svg"))

    def test_csp_header_is_on_normal_pages_and_error_pages(self):
        for url in ("/login/", "/no/such/page/", "/manage/login/"):
            csp = self.client.get(url)["Content-Security-Policy"]
            for directive in ("object-src 'none'", "base-uri 'self'", "form-action 'self'", "frame-ancestors 'none'"):
                self.assertIn(directive, csp, url)

    def test_opening_the_join_link_in_the_browser_goes_back_to_the_list(self):
        self.as_student()
        r = self.client.get("/groups/join/")
        self.assertRedirects(r, "/groups/", fetch_redirect_response=False)
        self.client.cookies.clear()
        self.assertRedirects(self.client.get("/groups/join/"), "/login/", fetch_redirect_response=False)

    def test_login_no_longer_prints_emails_to_the_server_log(self):
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        Instructor.objects.filter(pk=self.instructor.pk).update(password=__import__("main.models", fromlist=["hash_if_plain"]).hash_if_plain("pw-ines-1"))
        with redirect_stdout(buf):
            self.client.post("/login/", {"email": self.instructor.email, "password": "pw-ines-1"})
        self.assertNotIn(self.instructor.email, buf.getvalue())


class CopyParityTests(SessionCase):
    """Copy and button fixes from the Figma parity audit."""

    def test_course_form_labels_are_readable(self):
        self.login(instructor_email=self.instructor.email, instructor_id=str(self.instructor.instructor_id))
        html = self.client.get("/addCourse/").content.decode()
        self.assertIn("Student key", html)
        self.assertIn("Instructor key", html)
        self.assertNotIn("StudentKey", html)
        self.assertIn('class="k-btn k-btn-primary"', html)
        self.assertNotIn('class="btn ', html)  # the older Bootstrap buttons are gone

    def test_auth_panel_has_the_course_card_from_figma(self):
        for url in ("/login/", "/register/"):
            html = self.client.get(url).content.decode()
            self.assertIn("CSIT227", html, url)
            self.assertIn("75% complete", html, url)

    def test_dates_use_the_figma_format(self):
        from .models import Announcement
        a = Announcement.objects.create(course_code=self.course, description="<p>Hi</p>")
        self.assertRegex(a.post_date(), r"^[A-Z][a-z]{2} \d{1,2}, \d{1,2}:\d{2} [AP]M$")  # Oct 9, 3:42 PM

    def test_late_work_is_not_called_early(self):
        import datetime
        from .models import Assignment, Submission
        now = datetime.datetime.now()
        for hours, word in ((-50, "late"), (30, "early!")):  # deadline 50h ago / in 30h
            a = Assignment.objects.create(course_code=self.course, title=f"A{hours}", description="d", marks=10,
                                          deadline=now + datetime.timedelta(hours=hours))
            sub = Submission.objects.create(assignment=a, student=self.student, status="Submitted")
            self.as_student()
            html = self.client.get(f"/assignment/7/{a.id}/").content.decode()
            self.assertIn(word, html)
            self.assertNotIn("-", sub.time_difference())
            self.assertEqual(sub.is_late(), hours < 0)


class DashboardCopyTests(SessionCase):
    def test_relative_time_is_short(self):
        import datetime
        from django.utils import timezone
        from .templatetags.custom_filters import ago
        now = timezone.now()
        for delta, text in ((datetime.timedelta(seconds=5), "Just now"), (datetime.timedelta(minutes=10), "10 min ago"),
                            (datetime.timedelta(hours=2), "2h ago"), (datetime.timedelta(hours=30), "Yesterday"),
                            (datetime.timedelta(days=3), "3 days ago")):
            self.assertEqual(ago(now - delta), text)

    def test_instructor_dashboard_shows_the_oldest_ungraded_submission(self):
        import datetime
        from .models import Assignment, Submission
        a = Assignment.objects.create(course_code=self.course, title="A", description="d", marks=10,
                                      deadline=datetime.datetime.now() + datetime.timedelta(days=1))
        sub = Submission.objects.create(assignment=a, student=self.student, status="Submitted")
        Submission.objects.filter(pk=sub.pk).update(datetime=datetime.datetime.now() - datetime.timedelta(days=3))
        self.login(instructor_email=self.instructor.email, instructor_id=str(self.instructor.instructor_id))
        self.assertContains(self.client.get("/instructorCourses/"), "Oldest: 3 days ago")


class MessageInstructorButtonTests(SessionCase):
    def test_course_page_links_to_the_instructor_thread(self):
        self.as_student()
        r = self.client.get("/my/7/")
        self.assertContains(r, "Message instructor")
        link = f"/messages/{self.instructor.pk}/"
        self.assertContains(r, link)
        self.assertEqual(self.client.get(link).status_code, 200)  # the thread opens for an enrolled student

    def test_no_button_when_the_course_has_no_instructor(self):
        self.course.Instructor = None
        self.course.save()
        self.as_student()
        self.assertNotContains(self.client.get("/my/7/"), "Message instructor")


class StyleRuleTests(SessionCase):
    def test_table_links_do_not_recolor_buttons(self):
        # `.k-table a` once turned the quiz Start/Resume buttons purple on purple; buttons must be excluded
        css = (settings.BASE_DIR / "static" / "styles" / "klase.css").read_text(encoding="utf8")
        self.assertIn(".k-table a:not(.k-btn)", css)
        self.assertNotIn("\n.k-table a {", css)

    def test_filter_rows_do_not_inherit_field_margin(self):
        # `.k-field` has a 24px bottom margin; in a flex-end filter row it pushed the button below the inputs
        css = (settings.BASE_DIR / "static" / "styles" / "klase.css").read_text(encoding="utf8")
        self.assertIn(".k-task-fields .k-field { margin-bottom: 0; }", css)

    def test_filter_row_controls_are_as_tall_as_their_buttons(self):
        # Bootstrap's 38px fields sat next to 44px Apply/Add buttons on every filter row; Figma uses 44px for both
        css = (settings.BASE_DIR / "static" / "styles" / "klase.css").read_text(encoding="utf8")
        self.assertIn(".k-task-fields input.form-control, .k-field select.form-select { height: 44px; }", css)

    def test_tabs_keep_a_gap_below_a_subtitle(self):
        css = (settings.BASE_DIR / "static" / "styles" / "klase.css").read_text(encoding="utf8")
        self.assertIn(".k-meta + .k-tabs { margin-top: 24px; }", css)

    def test_link_buttons_have_no_side_padding(self):
        # 8px side padding indented lone "Remove" links 8px past the text above them
        css = (settings.BASE_DIR / "static" / "styles" / "klase.css").read_text(encoding="utf8")
        self.assertIn(".k-link-btn { background: none; border: 0; padding: 0;", css)

    def test_explore_courses_title_matches_figma(self):
        self.as_student()
        self.assertContains(self.client.get("/courses/"), "<h1>Explore Courses</h1>", html=True)

    def test_instructor_courses_page_has_no_enroll_copy(self):
        # instructors reach /courses/ from "My Courses"; the student enroll sentence does not apply to them
        self.login(instructor_email=self.instructor.email, instructor_id=str(self.instructor.instructor_id))
        r = self.client.get("/courses/")
        self.assertContains(r, "<h1>My courses</h1>", html=True)
        self.assertNotContains(r, "Find a course and enroll")


class NotificationsTests(SessionCase):
    def setUp(self):
        super().setUp()
        from messaging.models import Message
        from support.models import Reply, Ticket
        self.as_student()
        self.course = self.student.course.first()
        self.ins = self.course.Instructor
        Message.objects.create(student=self.student, instructor=self.ins, from_student=False, body="See me after class")
        Message.objects.create(student=self.student, instructor=self.ins, from_student=True, body="my own note")
        t = Ticket.objects.create(student=self.student, subject="Login help", body="x")
        Reply.objects.create(ticket=t, from_staff=True, body="Fixed")
        Reply.objects.create(ticket=t, from_staff=False, body="thanks")
        import datetime
        from main.models import Announcement, Assignment
        Assignment.objects.create(course_code=self.course, title="Lab 9", description="d",
                                  deadline=datetime.datetime.now() + datetime.timedelta(days=2), marks=10)
        Announcement.objects.create(course_code=self.course, description="Room changed")

    def test_requires_student_login(self):
        self.client.cookies.clear()
        self.assertEqual(self.client.get("/notifications/").status_code, 302)

    def test_feed_shows_incoming_only_and_counts_unread(self):
        r = self.client.get("/notifications/")
        self.assertContains(r, "Message from")
        self.assertContains(r, "Support replied: Login help")
        self.assertNotContains(r, "my own note")
        self.assertNotContains(r, "thanks")
        self.assertEqual(r.context["unread"], r.context["total"])

    def test_mark_all_read_and_get_is_rejected(self):
        self.assertEqual(self.client.get("/notifications/read/").status_code, 405)
        self.assertEqual(self.client.post("/notifications/read/").status_code, 302)
        r = self.client.get("/notifications/?tab=unread")
        self.assertEqual(r.context["unread"], 0)
        self.assertContains(r, "all caught up")

    def test_tabs_filter_by_kind(self):
        r = self.client.get("/notifications/?tab=assignment")
        self.assertContains(r, "New assignment: Lab 9")
        self.assertNotContains(r, "Message from")
        self.assertContains(self.client.get("/notifications/?tab=announcement"), "New announcement in Databases")
        self.assertContains(self.client.get("/notifications/?tab=message"), "Message from")


class ExploreTests(SessionCase):
    def setUp(self):
        super().setUp()
        from academics.models import Department
        self.as_student()
        self.dept = Department.objects.create(name="Computing", code="CS")
        self.dept.courses.add(self.course)
        self.other = Course.objects.create(code=8, title="Painting", Instructor=self.instructor, studentKey=81, InstructorKey=82)

    def test_search_department_and_instructor_filters(self):
        r = self.client.get("/courses/?q=paint")
        self.assertEqual([c.title for c in r.context["courses"]], ["Painting"])
        r = self.client.get("/courses/?department=%d" % self.dept.id)
        self.assertEqual([c.title for c in r.context["courses"]], ["Databases"])
        self.assertContains(r, "Showing 1 of 1 course")
        r = self.client.get("/courses/?instructor=%s" % self.instructor.instructor_id)
        self.assertEqual(r.context["total"], 2)
        self.assertEqual(self.client.get("/courses/?instructor=not-a-uuid").status_code, 200)
        self.assertEqual(self.client.get("/courses/?q=%27%20OR%201=1&department=x").status_code, 200)

    def test_pages_of_eight_keep_filters(self):
        for i in range(10):
            Course.objects.create(code=100 + i, title="Extra %02d" % i, Instructor=self.instructor, studentKey=500 + i, InstructorKey=600 + i)
        r = self.client.get("/courses/")
        self.assertEqual((len(r.context["courses"]), r.context["total"]), (8, 12))
        r = self.client.get("/courses/?page=2&q=Extra")
        self.assertEqual(len(r.context["courses"]), 2)
        self.assertContains(self.client.get("/courses/?q=Extra"), "q=Extra&amp;page=2")
        self.assertEqual(len(self.client.get("/courses/?page=999").context["courses"]), 4)  # clamps to last page

    def test_join_by_code(self):
        r = self.client.post("/join/", {"key": "81"})
        self.assertRedirects(r, "/my/8/", fetch_redirect_response=False)
        self.assertIn(self.other, self.student.course.all())

    def test_join_wrong_code_is_rejected_and_rate_limited(self):
        for _ in range(5):
            r = self.client.post("/join/", {"key": "999"}, follow=True)
        self.assertContains(r, "Invalid key")
        r = self.client.post("/join/", {"key": "81"}, follow=True)  # correct, but the student is now locked
        self.assertContains(r, "Too many failed attempts")
        self.assertNotIn(self.other, self.student.course.all())

    def test_join_rejects_bad_input_get_and_non_students(self):
        self.assertEqual(self.client.get("/join/").status_code, 405)
        self.assertRedirects(self.client.post("/join/", {"key": "abc"}), "/courses/", fetch_redirect_response=False)
        self.assertRedirects(self.client.post("/join/", {"key": "9" * 40}), "/courses/", fetch_redirect_response=False)
        self.client.cookies.clear()
        self.assertEqual(self.client.post("/join/", {"key": "81"}).status_code, 302)
        self.login(instructor_email=self.instructor.email, instructor_id=str(self.instructor.instructor_id))
        self.assertIn("login", self.client.post("/join/", {"key": "81"}).url)
