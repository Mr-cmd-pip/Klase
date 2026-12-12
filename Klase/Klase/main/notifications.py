import datetime

from django.shortcuts import redirect, render
from django.utils.dateformat import format as date_format
from django.views.decorators.http import require_POST

from messaging.models import Message
from support.models import Reply

from .models import Announcement, Assignment, Student

WINDOW_DAYS = 14
TABS = [('all', 'All'), ('unread', 'Unread'), ('assignment', 'Assignments'),
        ('announcement', 'Announcements'), ('message', 'Messages')]


def _student(request):
    email = request.session.get('student_email')
    return Student.objects.filter(email=email).first() if email else None


def feed(student):
    """Derived from existing records, newest first. Unread = newer than the last 'mark all as read'."""
    since = datetime.datetime.now() - datetime.timedelta(days=WINDOW_DAYS)
    items = []
    courses = list(student.course.all())
    for a in Assignment.objects.filter(course_code__in=courses, datetime__gte=since).select_related('course_code'):
        items.append({'kind': 'assignment', 'when': a.datetime, 'title': 'New assignment: ' + a.title,
                      'detail': '%s · Due %s' % (a.course_code.title, date_format(a.deadline, 'M j, g:i A')),
                      'url': '/assignment/%s/%s/' % (a.course_code_id, a.id)})
    for n in Announcement.objects.filter(course_code__in=courses, datetime__gte=since).select_related('course_code'):
        items.append({'kind': 'announcement', 'when': n.datetime, 'title': 'New announcement in ' + n.course_code.title,
                      'detail': n.course_code.title, 'url': '/my/%s/' % n.course_code_id})
    for m in Message.objects.filter(student=student, from_student=False, created__gte=since).select_related('instructor'):
        items.append({'kind': 'message', 'when': m.created, 'title': 'Message from ' + m.instructor.name,
                      'detail': m.body[:80], 'url': '/messages/%s/' % m.instructor_id})
    for r in Reply.objects.filter(ticket__student=student, from_staff=True, created__gte=since).select_related('ticket'):
        items.append({'kind': 'message', 'when': r.created, 'title': 'Support replied: ' + r.ticket.subject,
                      'detail': r.body[:80], 'url': '/support/%s/' % r.ticket_id})
    seen = student.notifications_seen_at
    for i in items:
        i['unread'] = seen is None or i['when'] > seen
    return sorted(items, key=lambda i: i['when'], reverse=True)


def notifications(request):
    student = _student(request)
    if not student:
        return redirect('std_login')
    items = feed(student)
    unread = sum(i['unread'] for i in items)
    tab = request.GET.get('tab', 'all')
    if tab == 'unread':
        shown = [i for i in items if i['unread']]
    elif tab in ('assignment', 'announcement', 'message'):
        shown = [i for i in items if i['kind'] == tab]
    else:
        tab, shown = 'all', items
    today = datetime.date.today()
    return render(request, 'main/notifications.html', {
        'student': student, 'tab': tab, 'unread': unread,
        'tabs': TABS, 'today': [i for i in shown if i['when'].date() == today],
        'earlier': [i for i in shown if i['when'].date() != today], 'total': len(shown)})


@require_POST
def notifications_read(request):
    student = _student(request)
    if not student:
        return redirect('std_login')
    student.notifications_seen_at = datetime.datetime.now()
    student.save(update_fields=['notifications_seen_at'])
    return redirect('notifications')
