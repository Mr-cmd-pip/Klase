from django import forms
from django.shortcuts import get_object_or_404, redirect, render

from messaging.views import _me

from .models import Reply, Ticket


class TicketForm(forms.ModelForm):
    class Meta:
        model = Ticket
        fields = ['subject', 'body']
        labels = {'body': 'Describe the problem'}
        widgets = {'subject': forms.TextInput(attrs={'class': 'form-control'}),
                   'body': forms.Textarea(attrs={'class': 'form-control', 'rows': 5})}


class ReplyForm(forms.ModelForm):
    class Meta:
        model = Reply
        fields = ['body']
        labels = {'body': 'Reply'}
        widgets = {'body': forms.Textarea(attrs={'class': 'form-control', 'rows': 3})}


def _mine(role, person):
    return Ticket.objects.filter(**{role: person})


def ticket_list(request):
    role, person = _me(request)
    if not role:
        return redirect('std_login')
    form = TicketForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        ticket = form.save(commit=False)
        setattr(ticket, role, person)
        ticket.save()
        return redirect('ticket_detail', ticket_id=ticket.id)
    return render(request, 'support/list.html', {
        'role': role, 'person': person, 'form': form, 'tickets': _mine(role, person)})


def ticket_detail(request, ticket_id):
    role, person = _me(request)
    if not role:
        return redirect('std_login')
    ticket = get_object_or_404(_mine(role, person), pk=ticket_id)  # someone else's ticket: 404
    form = ReplyForm(request.POST or None)
    if request.method == 'POST' and ticket.status == Ticket.OPEN and form.is_valid():
        Reply.objects.create(ticket=ticket, from_staff=False, body=form.cleaned_data['body'])
        ticket.save(update_fields=['updated'])
        return redirect('ticket_detail', ticket_id=ticket.id)
    return render(request, 'support/detail.html', {
        'role': role, 'person': person, 'ticket': ticket, 'form': form, 'replies': ticket.replies.select_related('staff')})
