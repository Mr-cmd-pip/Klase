from django.conf import settings
from django.test import TestCase

from main.models import Student

from .models import Card, Deck


class FlashcardTests(TestCase):
    def setUp(self):
        self.sam = Student.objects.create(name="Sam", email="s@x.edu", password="x")
        self.pat = Student.objects.create(name="Pat", email="p@x.edu", password="x")
        self.login(self.sam)

    def login(self, student):
        s = self.client.session
        s["student_email"], s["student_id"] = student.email, str(student.student_id)
        s.save()
        self.client.cookies[settings.SESSION_COOKIE_NAME] = s.session_key

    def make_deck(self):
        self.client.post("/flashcards/", {"title": "Norms"})
        deck = Deck.objects.get()
        for f in ("1NF", "2NF", "3NF"):
            self.client.post(f"/flashcards/{deck.id}/", {"front": f, "back": f"about {f}"})
        return deck

    def test_build_and_study_queue(self):
        deck = self.make_deck()
        self.assertEqual(deck.cards.count(), 3)
        first, second, third = deck.cards.all()
        r = self.client.get(f"/flashcards/{deck.id}/study/")
        self.assertEqual(r.context["card"], first)
        self.client.post(f"/flashcards/card/{first.id}/review/", {"result": "again"})
        self.assertEqual(self.client.get(f"/flashcards/{deck.id}/study/").context["card"], second)  # "again" goes to the back
        self.client.post(f"/flashcards/card/{second.id}/review/", {"result": "known"})
        self.client.post(f"/flashcards/card/{third.id}/review/", {"result": "known"})
        r = self.client.get(f"/flashcards/{deck.id}/study/")
        self.assertEqual((r.context["card"], r.context["remaining"]), (first, 1))
        self.client.post(f"/flashcards/card/{first.id}/review/", {"result": "known"})
        self.assertIsNone(self.client.get(f"/flashcards/{deck.id}/study/").context["card"])
        self.client.post(f"/flashcards/{deck.id}/reset/")
        self.assertEqual(deck.cards.filter(known=False).count(), 3)

    def test_other_students_cannot_touch_a_deck(self):
        deck = self.make_deck()
        card = deck.cards.first()
        self.login(self.pat)
        for method, url in (("get", f"/flashcards/{deck.id}/"), ("get", f"/flashcards/{deck.id}/study/"),
                            ("post", f"/flashcards/{deck.id}/delete/"), ("post", f"/flashcards/card/{card.id}/delete/"),
                            ("post", f"/flashcards/card/{card.id}/review/")):
            self.assertEqual(getattr(self.client, method)(url).status_code, 404, url)
        self.assertEqual(Deck.objects.count(), 1)
        self.assertEqual(self.client.get("/flashcards/").context["decks"].count(), 0)

    def test_delete_and_login_required(self):
        deck = self.make_deck()
        self.client.post(f"/flashcards/card/{deck.cards.first().id}/delete/")
        self.assertEqual(deck.cards.count(), 2)
        self.client.post(f"/flashcards/{deck.id}/delete/")
        self.assertFalse(Card.objects.exists())
        self.client.cookies.clear()
        self.assertEqual(self.client.get("/flashcards/").status_code, 302)

    def test_empty_card_rejected(self):
        self.client.post("/flashcards/", {"title": "D"})
        deck = Deck.objects.get()
        self.client.post(f"/flashcards/{deck.id}/", {"front": "", "back": "x"})
        self.assertEqual(deck.cards.count(), 0)
