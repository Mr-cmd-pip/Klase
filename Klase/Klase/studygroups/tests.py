from django.conf import settings
from django.test import TestCase

from main.models import Student

from .models import Group, Membership, Post


class StudyGroupTests(TestCase):
    def setUp(self):
        self.sam = Student.objects.create(name="Sam", email="s@x.edu", password="x")
        self.pat = Student.objects.create(name="Pat", email="p@x.edu", password="x")
        self.out = Student.objects.create(name="Out", email="o@x.edu", password="x")
        self.login(self.sam)
        self.client.post("/groups/", {"name": "DB crew", "description": "exam prep"})
        self.group = Group.objects.get()
        self.url = f"/groups/{self.group.id}/"
        self.login(self.pat)
        self.client.post("/groups/join/", {"code": self.group.code})

    def login(self, student):
        s = self.client.session
        s["student_email"], s["student_id"] = student.email, str(student.student_id)
        s.save()
        self.client.cookies[settings.SESSION_COOKIE_NAME] = s.session_key

    def test_create_join_and_post(self):
        self.assertEqual(self.group.owner, self.sam)
        self.assertEqual(self.group.membership_set.count(), 2)
        self.client.post("/groups/join/", {"code": self.group.code})  # joining twice is harmless
        self.assertEqual(self.group.membership_set.count(), 2)
        self.client.post(self.url, {"body": "Who has the notes?"})
        self.client.post(self.url, {"body": ""})
        self.assertEqual(Post.objects.count(), 1)
        self.assertContains(self.client.get(self.url), "Who has the notes?")

    def test_bad_code_and_non_member_access(self):
        self.login(self.out)
        r = self.client.post("/groups/join/", {"code": "nope"}, follow=True)
        self.assertContains(r, "No group matches")
        self.assertEqual(self.group.membership_set.count(), 2)
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.assertEqual(self.client.post(self.url, {"body": "hi"}).status_code, 404)
        self.assertEqual(self.client.post(f"{self.url}leave/").status_code, 404)

    def test_only_owner_deletes_group_and_authors_or_owner_delete_posts(self):
        self.client.post(self.url, {"body": "pat post"})
        post = Post.objects.get()
        self.assertEqual(self.client.post(f"{self.url}delete/").status_code, 404)  # pat is not owner
        self.login(self.out)
        self.client.post("/groups/join/", {"code": self.group.code})
        self.client.post(f"{self.url}post/{post.id}/delete/")  # a third member cannot delete it
        self.assertTrue(Post.objects.filter(id=post.id).exists())
        self.login(self.sam)  # owner can
        self.client.post(f"{self.url}post/{post.id}/delete/")
        self.assertFalse(Post.objects.exists())
        self.client.post(f"{self.url}delete/")
        self.assertFalse(Group.objects.exists())

    def test_owner_leaving_transfers_then_last_member_deletes(self):
        self.login(self.sam)
        self.client.post(f"{self.url}leave/")
        self.group.refresh_from_db()
        self.assertEqual(self.group.owner, self.pat)
        self.login(self.pat)
        self.client.post(f"{self.url}leave/")
        self.assertFalse(Group.objects.exists())
        self.assertFalse(Membership.objects.exists())

    def test_login_required(self):
        self.client.cookies.clear()
        self.assertEqual(self.client.get("/groups/").status_code, 302)
