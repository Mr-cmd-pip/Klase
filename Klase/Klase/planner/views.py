import datetime

from django import forms
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from main.models import Assignment, Student

from .models import Task


class TaskForm(forms.ModelForm):
    class Meta:
        model = Task
        fields = ['title', 'due']
        widgets = {
            'title': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. Read chapter 4'}),
            'due': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
        }


def _student(request):
    email = request.session.get('student_email')
    return Student.objects.filter(email=email).first() if email else None


def _bucket(day, today):
    if day is None:
        return 'later'
    if day < today:
        return 'overdue'
    if day == today:
        return 'today'
    return 'week' if day <= today + datetime.timedelta(days=7) else 'later'


def planner(request):
    student = _student(request)
    if not student:
        return redirect('std_login')
    form = TaskForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        task = form.save(commit=False)
        task.student = student
        task.save()
        return redirect('planner')

    now = datetime.datetime.now()
    today = now.date()
    entries = []
    # assignments from enrolled courses that the student has not submitted yet
    for a in (Assignment.objects.filter(course_code__in=student.course.all())
              .exclude(submission__student=student).select_related('course_code')):
        entries.append({'kind': 'assignment', 'title': a.title, 'sub': a.course_code.title, 'day': a.deadline.date(),
                        'when': a.deadline, 'url_args': (a.course_code.code, a.id)})
    for t in student.planner_tasks.all():
        entries.append({'kind': 'task', 'title': t.title, 'sub': 'My task', 'day': t.due, 'when': t.due, 'task': t})
    entries = [e for e in entries if not (e['kind'] == 'task' and e['task'].done)]
    entries.sort(key=lambda e: (e['day'] is None, e['day'] or today, e['title']))
    groups = [(key, label, []) for key, label in
              (('overdue', 'Overdue'), ('today', 'Today'), ('week', 'Next 7 days'), ('later', 'Later'))]
    for e in entries:
        next(g for g in groups if g[0] == _bucket(e['day'], today))[2].append(e)
    done = student.planner_tasks.filter(done=True)[:10]
    return render(request, 'planner/planner.html', {
        'student': student, 'form': form, 'groups': [g for g in groups if g[2]], 'done': done,
        'count': len(entries)})


@require_POST
def task_toggle(request, task_id):
    student = _student(request)
    if not student:
        return redirect('std_login')
    task = get_object_or_404(Task, id=task_id, student=student)
    task.done = not task.done
    task.save(update_fields=['done'])
    return redirect('planner')


@require_POST
def task_delete(request, task_id):
    student = _student(request)
    if not student:
        return redirect('std_login')
    get_object_or_404(Task, id=task_id, student=student).delete()
    messages.success(request, 'Task removed.')
    return redirect('planner')
