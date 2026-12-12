import datetime

from django import forms
from django.db.models import Count, Max, Q
from django.shortcuts import get_object_or_404, redirect, render

from main.models import Course, Instructor, Student

from .models import Message


class MessageForm(forms.ModelForm):
    class Meta:
        model = Message
        fields = ['body']
        labels = {'body': 'Message'}
        widgets = {'body': forms.Textarea(attrs={'class': 'form-control', 'rows': 3})}


def _me(request):
    """(role, person); instructors are checked first, as elsewhere in the app."""
    email = request.session.get('instructor_email')
    if email and (p := Instructor.objects.filter(email=email).first()):
        return 'instructor', p
    email = request.session.get('student_email')
    if email and (p := Student.objects.filter(email=email).first()):
        return 'student', p
    return None, None


def _contacts(role, person):
    """People this user may message: instructors of the student's courses, or students in the instructor's courses."""
    if role == 'student':
        return Instructor.objects.filter(course__students=person).distinct().order_by('name')
    return Student.objects.filter(course__Instructor=person).distinct().order_by('name')


def inbox(request):
    role, person = _me(request)
    if not role:
        return redirect('std_login')
    mine = Message.objects.filter(**{role: person})
    other = 'instructor_id' if role == 'student' else 'student_id'
    stats = {r[other]: r for r in mine.values(other).annotate(
        last=Max('created'),
        unread=Count('id', filter=Q(read_at__isnull=True, from_student=(role == 'instructor'))))}
    rows = [{'person': c, 'last': stats.get(c.pk, {}).get('last'), 'unread': stats.get(c.pk, {}).get('unread', 0)}
            for c in _contacts(role, person)]
    rows.sort(key=lambda r: (r['last'] is None, -(r['last'].timestamp() if r['last'] else 0), r['person'].name))
    return render(request, 'messaging/inbox.html', {'role': role, 'person': person, 'rows': rows})


def thread(request, other_id):
    role, person = _me(request)
    if not role:
        return redirect('std_login')
    other = get_object_or_404(_contacts(role, person), pk=other_id)  # outside your courses: 404
    student, instructor = (person, other) if role == 'student' else (other, person)
    convo = Message.objects.filter(student=student, instructor=instructor)
    form = MessageForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        msg = form.save(commit=False)
        msg.student, msg.instructor, msg.from_student = student, instructor, role == 'student'
        msg.save()
        return redirect('thread', other_id=other.pk)
    # opening the thread marks what the other side sent as read
    convo.filter(read_at__isnull=True, from_student=(role == 'instructor')).update(read_at=datetime.datetime.now())
    return render(request, 'messaging/thread.html', {
        'role': role, 'person': person, 'other': other, 'form': form,
        'messages_list': [{'m': m, 'mine': m.from_student == (role == 'student')} for m in convo[:200]]})
