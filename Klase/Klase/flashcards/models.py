from django.db import models


class Deck(models.Model):
    student = models.ForeignKey('main.Student', on_delete=models.CASCADE, related_name='decks')
    title = models.CharField(max_length=120)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['title']

    def __str__(self):
        return self.title


class Card(models.Model):
    deck = models.ForeignKey(Deck, on_delete=models.CASCADE, related_name='cards')
    front = models.CharField(max_length=500)
    back = models.TextField(max_length=2000)
    known = models.BooleanField(default=False)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['id']
