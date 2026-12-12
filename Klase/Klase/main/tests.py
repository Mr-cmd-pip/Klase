import datetime
import shutil
import tempfile

from django.apps import apps as django_apps
from django.conf import settings
from django.contrib.auth.hashers import check_password
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings

from .models import Announcement, Assignment, Course, Instructor, Student, Submission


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
        self.assertContains(r, "50% complete")
        self.assertEqual(r.context["overall_progress"], 50)
        self.assertIn(r.context["greeting"], ("morning", "afternoon", "evening"))
        self.assertEqual(list(r.context["recent_grades"]), [])
        self.assertContains(r, "Explore Courses")

    def test_instructor_dashboard_counts_ungraded(self):
        self.login(instructor_email=self.instructor.email, instructor_id=str(self.instructor.instructor_id))
        r = self.client.get("/instructorCourses/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.context["total_students"], 1)
        self.assertEqual(r.context["assignment_count"], 2)
        self.assertEqual(r.context["total_to_grade"], 1)
        self.assertContains(r, "Create course")
        self.assertContains(r, "My Courses")
        self.assertNotContains(r, "Add course")
        self.sub.marks = 9
        self.sub.save()
        r = self.client.get("/instructorCourses/")
        self.assertEqual(r.context["total_to_grade"], 0)


class PasswordTests(TestCase):
    def test_save_hashes_once(self):
        s = Student.objects.create(name="Sam", email="s@x.edu", password="secret1")
        self.assertNotEqual(s.password, "secret1")
        stored = s.password
        s.name = "Samuel"
        s.save()  # saving again must not hash the hash
        s.refresh_from_db()
        self.assertEqual(s.password, stored)
        self.assertTrue(check_password("secret1", s.password))

    def test_login_needs_real_password_not_the_stored_hash(self):
        s = Student.objects.create(name="Sam", email="s@x.edu", password="secret1")
        for pw, ok in (("secret1", True), ("wrong", False), (s.password, False)):
            self.client.cookies.clear()
            r = self.client.post("/login/", {"email": "s@x.edu", "password": pw})
            self.assertEqual(r.status_code == 302, ok, pw)

    def test_change_password_checks_old_and_hashes_new(self):
        s = Student.objects.create(name="Sam", email="s@x.edu", password="secret1")
        sess = self.client.session
        sess["student_id"], sess["student_email"] = str(s.student_id), s.email
        sess.save()
        self.client.cookies[settings.SESSION_COOKIE_NAME] = sess.session_key
        self.client.post("/changePassword/", {"oldPassword": "nope", "newPassword": "new-pass-9"})
        s.refresh_from_db()
        self.assertTrue(check_password("secret1", s.password))
        self.client.post("/changePassword/", {"oldPassword": "secret1", "newPassword": "new-pass-9"})
        s.refresh_from_db()
        self.assertTrue(check_password("new-pass-9", s.password))

    def test_migration_hashes_plain_rows_and_leaves_hashes(self):
        import importlib
        mig = importlib.import_module("main.migrations.0004_hash_plain_passwords")
        hashed = Student.objects.create(name="A", email="a@x.edu", password="keep-me").password
        plain = Student.objects.create(name="B", email="b@x.edu", password="x")
        Student.objects.filter(pk=plain.pk).update(password="old-plain")  # as legacy data would be
        Instructor.objects.create(name="I", email="i@x.edu", password="x")
        Instructor.objects.update(password="legacy-pw")
        mig.hash_plain(django_apps, None)
        self.assertEqual(Student.objects.get(email="a@x.edu").password, hashed)
        self.assertTrue(check_password("old-plain", Student.objects.get(email="b@x.edu").password))
        self.assertTrue(check_password("legacy-pw", Instructor.objects.get().password))


class QAFixtures(TestCase):
    """Shared users, a course and session helpers for the QA regression tests."""

    def setUp(self):
        self.owner = Instructor.objects.create(name="Owen", email="owen@x.edu", password="pw-owner-1")
        self.other = Instructor.objects.create(name="Olga", email="olga@x.edu", password="pw-other-1")
        self.student = Student.objects.create(name="Sam", email="s@x.edu", password="secret-pass-1")
        self.course = Course.objects.create(
            code=7, title="Secret Course", Instructor=self.owner, studentKey=71, InstructorKey=72)
        self.student.course.add(self.course)

    def login(self, **session):
        s = self.client.session
        for k, v in session.items():
            s[k] = v
        s.save()
        self.client.cookies[settings.SESSION_COOKIE_NAME] = s.session_key

    def as_instructor(self, i):
        self.login(instructor_email=i.email, instructor_id=str(i.instructor_id))

    def as_student(self):
        self.login(student_email=self.student.email, student_id=str(self.student.student_id))


class CriticalFixTests(QAFixtures):
    """Regression tests for the QA findings B1-B4."""

    # B1
    def test_only_the_courses_own_instructor_sees_the_instructor_page(self):
        self.as_instructor(self.other)
        r = self.client.get("/instructor/7/")
        self.assertNotEqual(r.status_code, 200)
        self.assertNotContains(r, "Secret Course", status_code=r.status_code)
        self.as_instructor(self.owner)
        self.assertContains(self.client.get("/instructor/7/"), "Secret Course")

    def test_instructor_page_for_unknown_course_is_not_a_server_error(self):
        self.as_instructor(self.owner)
        self.assertLess(self.client.get("/instructor/999/").status_code, 500)
        self.client.cookies.clear()
        self.assertLess(self.client.get("/instructor/999/").status_code, 500)

    # B2
    def test_announcement_script_and_handlers_are_removed_but_formatting_stays(self):
        from .models import Announcement
        Announcement.objects.create(
            course_code=self.course,
            description='<p>Hello <b>class</b></p><img src=x onerror="alert(1)"><script>alert(2)</script>'
                        '<a href="javascript:alert(3)">go</a>')
        self.as_student()
        r = self.client.get("/my/7/")
        self.assertContains(r, "<b>class</b>")
        for bad in ("onerror", "<script>alert(2)", "javascript:alert(3)"):
            self.assertNotContains(r, bad)
        self.as_instructor(self.owner)
        r = self.client.get("/instructor/7/")
        self.assertContains(r, "<b>class</b>")
        self.assertNotContains(r, "onerror")

    # B3
    def test_withdraw_needs_post(self):
        self.as_student()
        self.assertEqual(self.client.get("/withdraw/7/").status_code, 405)
        self.assertTrue(self.student.course.filter(code=7).exists())
        self.client.post("/withdraw/7/")
        self.assertFalse(self.student.course.filter(code=7).exists())

    def test_withdraw_button_is_a_csrf_protected_form(self):
        self.as_student()
        r = self.client.get("/my/7/")
        self.assertContains(r, 'method="post" action="/withdraw/7/"')
        self.assertContains(r, "csrfmiddlewaretoken")

    # B4
    def test_weak_or_empty_new_passwords_are_refused_for_students_and_instructors(self):
        for pw in ("", "a", "short1", "mismatch-pass-1"):
            self.as_student()
            data = {"oldPassword": "secret-pass-1", "newPassword": pw}
            if pw == "mismatch-pass-1":
                data["confirmPassword"] = "something-else-9"
            self.client.post("/changePassword/", data)
            self.student.refresh_from_db()
            self.assertTrue(check_password("secret-pass-1", self.student.password), repr(pw))
            self.as_instructor(self.owner)
            data["oldPassword"] = "pw-owner-1"
            self.client.post("/changePasswordInstructor/", data)
            self.owner.refresh_from_db()
            self.assertTrue(check_password("pw-owner-1", self.owner.password), repr(pw))

    def test_a_good_new_password_with_matching_confirmation_is_accepted(self):
        self.as_student()
        self.client.post("/changePassword/", {
            "oldPassword": "secret-pass-1", "newPassword": "Brand-new-pass-42", "confirmPassword": "Brand-new-pass-42"})
        self.student.refresh_from_db()
        self.assertTrue(check_password("Brand-new-pass-42", self.student.password))


TMP_MEDIA = tempfile.mkdtemp()


@override_settings(MEDIA_ROOT=TMP_MEDIA)
class MajorFixTests(QAFixtures):
    """Regression tests for the QA findings B5-B9."""

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TMP_MEDIA, ignore_errors=True)

    def png(self, name="p.png"):
        import io
        from PIL import Image
        buf = io.BytesIO()
        Image.new("RGB", (2, 2)).save(buf, "PNG")
        return SimpleUploadedFile(name, buf.getvalue(), content_type="image/png")

    def assignment(self):
        return Assignment.objects.create(
            course_code=self.course, title="Lab", description="d",
            deadline=datetime.datetime.now() + datetime.timedelta(days=2), marks=10)

    # B5
    def test_instructor_dashboard_redirects_instead_of_crashing_when_not_an_instructor(self):
        self.assertEqual(self.client.get("/instructorCourses/").status_code, 302)
        self.as_student()
        self.assertEqual(self.client.get("/instructorCourses/").status_code, 302)

    # B6
    def test_guest_logins_reach_the_dashboards(self):
        Student.objects.create(name="Guest Student", email="guest.s@x.edu", password="pw")
        Instructor.objects.create(name="Guest Instructor", email="guest.i@x.edu", password="pw")
        r = self.client.get("/student/")
        self.assertEqual(r["Location"], "/my/")
        self.assertEqual(self.client.get("/my/").status_code, 200)
        r = self.client.get("/teacher/")
        self.assertEqual(r["Location"], "/instructorCourses/")
        self.assertEqual(self.client.get("/instructorCourses/").status_code, 200)

    def test_guest_login_without_guest_accounts_goes_to_login(self):
        self.assertEqual(self.client.get("/student/")["Location"], "/login/")

    # B9
    def test_bad_ids_and_empty_search_are_not_server_errors(self):
        self.as_student()
        for url in ("/assignment/7/999/", "/assignment/999/1/", "/discussion/999", "/access/999/",
                    "/search/", "/search/?q=", "/my/999/"):
            self.assertLess(self.client.get(url).status_code, 500, url)
        r = self.client.get("/search/")
        self.assertNotIn("None", r["Location"])

    def test_search_still_finds_a_course(self):
        self.as_student()
        self.assertContains(self.client.get("/search/?q=Secret"), "Secret Course")

    # B7
    def test_submissions_refuse_executables_and_oversized_files_but_take_documents(self):
        self.as_student()
        a = self.assignment()
        url = f"/addSubmission/7/{a.id}/"
        bad = [SimpleUploadedFile("evil.exe", b"MZ"),
               SimpleUploadedFile("big.txt", b"a" * (10 * 1024 * 1024 + 1))]
        for f in bad:
            self.client.post(url, {"file": f})
            self.assertEqual(Submission.objects.count(), 0, f.name)
        self.assertLess(self.client.post(url, {}).status_code, 500)
        self.client.post(url, {"file": SimpleUploadedFile("answer.PDF", b"%PDF-1.4")})
        self.assertEqual(Submission.objects.count(), 1)

    def test_assignment_and_material_attachments_are_checked(self):
        from .forms import AssignmentForm, MaterialForm
        exe = SimpleUploadedFile("evil.exe", b"MZ")
        form = MaterialForm({"description": "x"}, {"file": exe})
        self.assertFalse(form.is_valid())
        self.assertIn("file", form.errors)
        ok = MaterialForm({"description": "x"}, {"file": SimpleUploadedFile("notes.pdf", b"%PDF")})
        self.assertTrue(ok.is_valid(), ok.errors)
        data = {"title": "t", "description": "d", "deadline": "2030-01-01T10:00", "marks": "5"}
        self.assertFalse(AssignmentForm(data, {"file": SimpleUploadedFile("x.exe", b"MZ")}).is_valid())

    # B8
    def test_profile_photo_must_be_an_image(self):
        self.as_student()
        self.assertLess(self.client.post("/changePhoto/", {}).status_code, 500)
        self.client.post("/changePhoto/", {"photo": SimpleUploadedFile("notes.txt", b"hello")})
        self.client.post("/changePhoto/", {"photo": SimpleUploadedFile("fake.png", b"not really a png")})
        self.student.refresh_from_db()
        self.assertNotIn("notes", self.student.photo.name)
        self.assertNotIn("fake", self.student.photo.name)
        self.client.post("/changePhoto/", {"photo": self.png()})
        self.student.refresh_from_db()
        self.assertIn("p", self.student.photo.name)
        self.assertTrue(self.student.photo.name.endswith(".png"))

    def test_instructor_photo_must_be_an_image(self):
        self.as_instructor(self.owner)
        self.assertLess(self.client.post("/changePhotoInstructor/", {}).status_code, 500)
        self.client.post("/changePhotoInstructor/", {"photo": SimpleUploadedFile("a.exe", b"MZ")})
        self.owner.refresh_from_db()
        self.assertNotIn("a.exe", self.owner.photo.name)


class PostOnlyDeleteTests(QAFixtures):
    """Links that delete data must not work on a plain GET (cross-site image tags, prefetchers)."""

    def setUp(self):
        super().setUp()
        from .models import Announcement, Material
        self.ann = Announcement.objects.create(course_code=self.course, description="Hello")
        self.mat = Material.objects.create(course_code=self.course, description="Notes")
        self.urls = {
            "course": "/deleteCourse/7/",
            "announcement": f"/announcement/7/{self.ann.id}/",
            "material": f"/course-material/7/{self.mat.id}/",
        }

    def exists(self):
        from .models import Announcement, Material
        return (Course.objects.filter(code=7).exists(), Announcement.objects.filter(id=self.ann.id).exists(),
                Material.objects.filter(id=self.mat.id).exists())

    def test_get_is_refused_and_deletes_nothing(self):
        self.as_instructor(self.owner)
        for name, url in self.urls.items():
            self.assertEqual(self.client.get(url).status_code, 405, name)
        self.assertEqual(self.exists(), (True, True, True))

    def test_another_instructor_cannot_delete_even_with_post(self):
        self.as_instructor(self.other)
        for url in self.urls.values():
            self.client.post(url)
        self.assertEqual(self.exists(), (True, True, True))

    def test_owner_deletes_with_post(self):
        self.as_instructor(self.owner)
        self.client.post(self.urls["material"])
        self.client.post(self.urls["announcement"])
        self.assertEqual(self.exists(), (True, False, False))
        self.client.post(self.urls["course"])
        self.assertFalse(Course.objects.filter(code=7).exists())

    def test_missing_material_is_a_404_not_a_crash(self):
        self.as_instructor(self.owner)
        self.assertEqual(self.client.post("/course-material/7/99999/").status_code, 404)

    def test_pages_render_delete_buttons_as_csrf_forms(self):
        self.as_instructor(self.owner)
        r = self.client.get("/instructor/7/")
        for name in ("deleteAnnouncement", "deleteCourseMaterial"):
            self.assertNotContains(r, f'<a href="/{name}')
        body = r.content.decode()
        self.assertIn(f'action="{self.urls["announcement"]}"', body)
        self.assertIn(f'action="{self.urls["material"]}"', body)
        self.assertNotIn(f'href="{self.urls["announcement"]}"', body)
        self.assertNotIn(f'href="{self.urls["material"]}"', body)
        self.assertIn('id="confirmDelete"', self.client.get("/instructorCourses/").content.decode())


class InstructorAnnouncementsTests(DashboardTests):
    def setUp(self):
        super().setUp()
        self.other = Instructor.objects.create(name="Oto", email="o@x.edu", password="x")
        self.theirs = Course.objects.create(code=2, title="Theirs", Instructor=self.other, studentKey=21, InstructorKey=22)
        Announcement.objects.create(course_code=self.theirs, description="<p>SECRET-OTHER</p>")
        self.mine = Announcement.objects.create(course_code=self.course, description="<p>Midterm moved</p>")

    def as_ins(self, who=None):
        who = who or self.instructor
        self.client.cookies.clear()
        self.login(instructor_email=who.email, instructor_id=str(who.instructor_id))

    def test_lists_only_own_courses_announcements(self):
        self.as_ins()
        r = self.client.get("/announcements/")
        self.assertContains(r, "Midterm moved")
        self.assertNotContains(r, "SECRET-OTHER")
        self.assertContains(r, "Post announcement")

    def test_post_escapes_text_and_is_limited_to_own_courses(self):
        self.as_ins()
        self.client.post("/announcements/post/", {"course": "1", "message": "<script>alert(1)</script>\nsecond"})
        a = Announcement.objects.filter(course_code=self.course).order_by("-id").first()
        self.assertIn("&lt;script&gt;", a.description)
        self.assertNotIn("<script>", a.description)
        before = Announcement.objects.count()
        self.client.post("/announcements/post/", {"course": "2", "message": "hi"})  # not their course
        self.client.post("/announcements/post/", {"course": "abc", "message": "hi"})
        self.client.post("/announcements/post/", {"course": "1", "message": "   "})
        self.assertEqual(Announcement.objects.count(), before)

    def test_signed_out_and_students_are_refused(self):
        self.client.cookies.clear()
        self.assertEqual(self.client.get("/announcements/").status_code, 302)
        self.assertEqual(self.client.post("/announcements/post/", {"course": "1", "message": "x"}).status_code, 302)
        self.login(student_email=self.student.email, student_id=str(self.student.student_id))
        self.assertEqual(self.client.get("/announcements/").status_code, 302)
        self.assertEqual(self.client.post("/announcements/post/", {"course": "1", "message": "x"}).status_code, 302)
        self.assertEqual(Announcement.objects.filter(course_code=self.course).count(), 1)
        self.assertEqual(self.client.get("/announcements/post/").status_code, 405)

    def test_delete_can_return_to_the_announcements_page(self):
        self.as_ins()
        r = self.client.post("/announcement/1/%d/" % self.mine.id, {"next": "announcements"})
        self.assertRedirects(r, "/announcements/", fetch_redirect_response=False)
        self.assertFalse(Announcement.objects.filter(id=self.mine.id).exists())
        self.assertTrue(Announcement.objects.filter(course_code=self.theirs).exists())
