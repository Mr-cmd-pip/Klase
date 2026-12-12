import datetime

from django import forms
from django.db.models import Count, F, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from main.models import Student

from .models import Card, Deck


class DeckForm(forms.ModelForm):
    class Meta:
        model = Deck
        fields = ['title']
        widgets = {'title': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. Databases: normal forms'})}


class CardForm(forms.ModelForm):
    class Meta:
        model = Card
        fields = ['front', 'back']
        widgets = {
            'front': forms.TextInput(attrs={'class': 'form-control'}),
            'back': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
        }


def _student(request):
    email = request.session.get('student_email')
    return Student.objects.filter(email=email).first() if email else None


def _own_deck(request, deck_id):
    """(student, deck); a deck of another student is a 404. student is None when not logged in."""
    student = _student(request)
    if not student:
        return None, None
    return student, get_object_or_404(Deck, id=deck_id, student=student)


def deck_list(request):
    student = _student(request)
    if not student:
        return redirect('std_login')
    form = DeckForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        deck = form.save(commit=False)
        deck.student = student
        deck.save()
        return redirect('deck_detail', deck_id=deck.id)
    decks = student.decks.annotate(total=Count('cards'), known_count=Count('cards', filter=Q(cards__known=True)))
    return render(request, 'flashcards/decks.html', {'student': student, 'decks': decks, 'form': form})


def deck_detail(request, deck_id):
    student, deck = _own_deck(request, deck_id)
    if not student:
        return redirect('std_login')
    form = CardForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        card = form.save(commit=False)
        card.deck = deck
        card.save()
        return redirect('deck_detail', deck_id=deck.id)
    cards = deck.cards.all()
    return render(request, 'flashcards/deck.html', {
        'student': student, 'deck': deck, 'cards': cards, 'form': form,
        'known': sum(c.known for c in cards)})


@require_POST
def deck_delete(request, deck_id):
    student, deck = _own_deck(request, deck_id)
    if not student:
        return redirect('std_login')
    deck.delete()
    return redirect('deck_list')


@require_POST
def card_delete(request, card_id):
    student = _student(request)
    if not student:
        return redirect('std_login')
    card = get_object_or_404(Card, id=card_id, deck__student=student)
    deck_id = card.deck_id
    card.delete()
    return redirect('deck_detail', deck_id=deck_id)


def study(request, deck_id):
    student, deck = _own_deck(request, deck_id)
    if not student:
        return redirect('std_login')
    # cards not yet known, least recently seen first, so "again" cards come back after the others
    queue = deck.cards.filter(known=False).order_by(F('reviewed_at').asc(nulls_first=True), 'id')
    total = deck.cards.count()
    return render(request, 'flashcards/study.html', {
        'student': student, 'deck': deck, 'card': queue.first(), 'remaining': queue.count(), 'total': total})


@require_POST
def card_review(request, card_id):
    student = _student(request)
    if not student:
        return redirect('std_login')
    card = get_object_or_404(Card, id=card_id, deck__student=student)
    card.known = request.POST.get('result') == 'known'
    card.reviewed_at = datetime.datetime.now()
    card.save(update_fields=['known', 'reviewed_at'])
    return redirect('study', deck_id=card.deck_id)


@require_POST
def study_reset(request, deck_id):
    student, deck = _own_deck(request, deck_id)
    if not student:
        return redirect('std_login')
    deck.cards.update(known=False, reviewed_at=None)
    return redirect('study', deck_id=deck.id)
