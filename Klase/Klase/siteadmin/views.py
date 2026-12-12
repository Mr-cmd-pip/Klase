import datetime
import uuid
from functools import wraps

from django import forms
from django.contrib import messages
from django.contrib.admin.models import ADDITION, CHANGE, DELETION, LogEntry
from django.contrib.contenttypes.models import ContentType
from django.conf import settings
from django.contrib.auth import login, logout
from django.contrib.sessions.models import Session
from django.utils import timezone
from django.contrib.auth.forms import AuthenticationForm
from django.core.paginator import Paginator
from django.views.decorators.cache import never_cache
from django.http import Http404, HttpResponseBadRequest
from django.db.models import Count, ProtectedError, Q
from django.db.models.functions import TruncWeek
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from throttle import utils as throttle
from throttle.models import AdminLoginEvent
from academics import forms as academic_forms
from academics.models import Department, Program, Section, Term
from discussion.models import InstructorDiscussion, StudentDiscussion
from main.models import Assignment, Course, Instructor, Student, Submission
from messaging.models import Message
from quizzes.models import Attempt, Quiz
from studygroups.models import Group
from support.models import Reply, Ticket
from support.views import ReplyForm
from studygroups.models import Post as GroupPost

PAGE_SIZE = 25


SEEN_COOKIE = 'klase_admin_seen'  # not a credential: only says an admin session existed, to explain a timeout


def staff_required(view):
    """Only Django staff users pass. Student and instructor sessions are separate and never qualify."""
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not (request.user.is_authenticated and request.user.is_staff and request.user.is_active):
            # A visitor who held an admin session recently gets told why they are back at the login page.
            return redirect(reverse('siteadmin_login') + ('?expired=1' if request.COOKIES.get(SEEN_COOKIE) else ''))
        request.session.modified = True  # saving renews the idle timeout (see admin_login)
        return never_cache(view)(request, *args, **kwargs)  # no-store: the Back button must not redisplay an admin page after logout
    return wrapper


class StaffLoginForm(AuthenticationForm):
    # One message for a wrong password, an unknown username and a non-admin account, so the page never confirms a valid login.
    error_messages = {**AuthenticationForm.error_messages, 'invalid_login': 'Username or password is incorrect.'}
    not_staff = False  # lets the view record the real reason in the audit log

    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if not user.is_staff:
            self.not_staff = True
            raise forms.ValidationError(self.error_messages['invalid_login'], code='invalid_login')


@never_cache
def admin_login(request):
    if request.user.is_authenticated and request.user.is_staff:
        return redirect('siteadmin_users')
    form = StaffLoginForm(request, data=request.POST or None)
    locked_for, lock_message, notice = 0, None, None
    if request.method == 'POST':
        username = request.POST.get('username', '')
        keys = throttle.admin_keys(username, throttle.client_ip(request))
        locked_for = throttle.longest_wait(keys)
        if locked_for:
            lock_message = throttle.message(locked_for)
            form = StaffLoginForm(request, initial={'username': username})  # fresh form: do not even check the password while blocked
            throttle.log_admin_event(request, username, AdminLoginEvent.LOCKED)
        elif form.is_valid():
            throttle.clear(keys[0][0])
            request.session.flush()  # drop any student or instructor keys before the admin session starts
            login(request, form.get_user())
            request.session.set_expiry(settings.ADMIN_IDLE_MINUTES * 60)  # admin sessions are short; staff_required renews it on use
            Session.objects.filter(expire_date__lt=timezone.now()).delete()  # keep the sessions table small
            throttle.log_admin_event(request, username, AdminLoginEvent.SUCCESS)
            response = redirect('siteadmin_users')
            response.set_cookie(SEEN_COOKIE, '1', max_age=86400, httponly=True, samesite='Lax', secure=settings.SESSION_COOKIE_SECURE)
            return response
        else:
            for key, _ in keys:
                throttle.record_failure(key)
            throttle.log_admin_event(request, username, AdminLoginEvent.NOT_ADMIN if form.not_staff else AdminLoginEvent.FAILED)
    if request.method == 'GET' and request.GET.get('expired'):
        notice = f'Your session ended, usually after {settings.ADMIN_IDLE_MINUTES} minutes of inactivity. Please log in again.'
    response = render(request, 'siteadmin/login.html', {'form': form, 'locked_for': locked_for, 'lock_message': lock_message, 'notice': notice})
    if notice:
        response.delete_cookie(SEEN_COOKIE)
    return response


@require_POST
def admin_logout(request):
    logout(request)
    request.session.flush()  # deletes the session row, so a copied cookie stops working
    response = redirect('siteadmin_login')
    response.delete_cookie(SEEN_COOKIE)
    return response


def _users_qs(role, q):
    model, pk = (Instructor, 'instructor_id') if role == 'instructor' else (Student, 'student_id')
    qs = model.objects.annotate(course_count=Count('course', distinct=True)).order_by('name')
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(email__icontains=q))
    return qs, pk


@staff_required
def users(request):
    role = 'instructor' if request.GET.get('role') == 'instructor' else 'student'
    q = request.GET.get('q', '').strip()
    qs, pk = _users_qs(role, q)
    page = Paginator(qs, PAGE_SIZE).get_page(request.GET.get('page'))
    return render(request, 'siteadmin/users.html', {
        'role': role, 'q': q, 'page': page, 'pk_name': pk,
        'student_total': Student.objects.count(), 'instructor_total': Instructor.objects.count()})


def _csv_cell(value):
    """Spreadsheet formula injection guard: a cell that starts with = + - @ (or tab/CR) is prefixed so it stays text."""
    text = '' if value is None else str(value)
    return "'" + text if text[:1] in ('=', '+', '-', '@', '\t', '\r') else text


def _csv_response(request, filename, header, rows, what):
    import csv
    from django.http import HttpResponse
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = 'attachment; filename="%s"' % filename
    response['Cache-Control'] = 'no-store'
    writer = csv.writer(response)
    writer.writerow(header)
    for row in rows:
        writer.writerow([_csv_cell(c) for c in row])
    _log(request, request.user, 'Exported %s to CSV' % what)
    return response


@staff_required
def users_export(request):
    role = 'instructor' if request.GET.get('role') == 'instructor' else 'student'
    qs, _ = _users_qs(role, request.GET.get('q', '').strip())
    return _csv_response(request, '%ss.csv' % role, ['Name', 'Email', 'Role', 'Courses'],
                         ((u.name, u.email, role.title(), u.course_count) for u in qs), '%ss' % role)


@staff_required
def student_detail(request, user_id):
    student = get_object_or_404(Student, pk=user_id)
    return render(request, 'siteadmin/user_detail.html', {
        'role': 'student', 'person': student,
        'courses': student.course.select_related('Instructor'),
        'submission_count': student.submission_set.count(),
        'attempt_count': Attempt.objects.filter(student=student, submitted_at__isnull=False).count()})


@staff_required
def instructor_detail(request, user_id):
    instructor = get_object_or_404(Instructor, pk=user_id)
    courses = instructor.course_set.annotate(student_count=Count('students', distinct=True))
    return render(request, 'siteadmin/user_detail.html', {
        'role': 'instructor', 'person': instructor, 'courses': courses,
        'student_total': sum(c.student_count for c in courses)})


def _end_sessions(key, email):
    """Sign a suspended person out everywhere. Sessions store the email, so decode each live one (small table)."""
    for session in Session.objects.filter(expire_date__gt=timezone.now()):
        if session.get_decoded().get(key) == email:
            session.delete()


@staff_required
@require_POST
def user_suspend(request, role, user_id):
    if role not in ('student', 'instructor'):
        raise Http404
    model, key = (Student, 'student_email') if role == 'student' else (Instructor, 'instructor_email')
    person = get_object_or_404(model, pk=user_id)
    action = request.POST.get('action')
    if action not in ('suspend', 'restore'):
        return HttpResponseBadRequest('Unknown action')
    suspend = action == 'suspend'
    person.suspended = suspend
    person.save(update_fields=['suspended'])
    if suspend and person.email:
        _end_sessions(key, person.email)
    _log(request, person, ('Suspended %s (signed out everywhere).' if suspend else 'Restored %s.') % person.email)
    messages.success(request, '%s %s.' % (person.name, 'suspended and signed out' if suspend else 'restored'))
    return redirect('siteadmin_%s' % role, user_id=person.pk)


WEEKS = 8


def _weekly(qs, field, since):
    """{week start date: count} for rows of qs whose datetime field is >= since."""
    rows = (qs.filter(**{f'{field}__gte': since}).annotate(week=TruncWeek(field))
            .values('week').annotate(n=Count('id')))
    return {r['week'].date() if hasattr(r['week'], 'date') else r['week']: r['n'] for r in rows}


@staff_required
def reports(request):
    today = datetime.date.today()
    this_week = today - datetime.timedelta(days=today.weekday())  # Monday
    starts = [this_week - datetime.timedelta(weeks=i) for i in range(WEEKS - 1, -1, -1)]
    since = datetime.datetime.combine(starts[0], datetime.time.min)
    series = {
        'Submissions': _weekly(Submission.objects, 'datetime', since),
        'Quiz attempts': _weekly(Attempt.objects.filter(submitted_at__isnull=False), 'submitted_at', since),
        'Messages': _weekly(Message.objects, 'created', since),
    }
    peak = max((n for counts in series.values() for n in counts.values()), default=0) or 1
    weeks = [{'start': d, 'cells': [{'name': k, 'n': series[k].get(d, 0), 'pct': round(series[k].get(d, 0) / peak * 100)}
                                    for k in series]} for d in starts]

    courses = (Course.objects.select_related('Instructor')
               .annotate(students_n=Count('students', distinct=True),
                         assignments_n=Count('assignment', distinct=True),
                         submissions_n=Count('assignment__submission', distinct=True))
               .order_by('-students_n', 'title'))
    for c in courses:
        expected = c.students_n * c.assignments_n
        c.rate = round(min(c.submissions_n / expected, 1) * 100) if expected else None

    # trend line: all three series added, one point per week (viewBox 0 0 480 180, plot area x 20..460, y 10..150)
    sums = [sum(c['n'] for c in w['cells']) for w in weeks]
    top = max(sums) or 1
    trend = [{'x': round(20 + i * 440 / max(len(sums) - 1, 1)), 'y': round(150 - n / top * 140), 'n': n, 'label': w['start']}
             for i, (n, w) in enumerate(zip(sums, weeks))]
    trend_line = ' '.join('%s,%s' % (t['x'], t['y']) for t in trend)
    trend_area = '20,150 %s 460,150' % trend_line
    by_dept = [{'name': d.name, 'n': Student.objects.filter(course__departments=d).distinct().count()}
               for d in Department.objects.all()]
    by_dept = sorted(by_dept, key=lambda d: -d['n'])[:8]
    dept_top = max((d['n'] for d in by_dept), default=0) or 1
    for d in by_dept:
        d['pct'] = round(d['n'] / dept_top * 100)

    totals = [
        ('Students', Student.objects.count()), ('Instructors', Instructor.objects.count()),
        ('Courses', Course.objects.count()), ('Enrollments', Student.course.through.objects.count()),
        ('Assignments', Assignment.objects.count()), ('Submissions', Submission.objects.count()),
        ('Quizzes', Quiz.objects.count()), ('Quiz attempts', Attempt.objects.filter(submitted_at__isnull=False).count()),
        ('Study groups', Group.objects.count()), ('Messages', Message.objects.count()),
    ]
    attention = [
        ('Courses without an instructor', Course.objects.filter(Instructor__isnull=True).count()),
        ('Courses with no students', Course.objects.filter(students__isnull=True).count()),
        ('Submissions waiting for a grade', Submission.objects.filter(marks__isnull=True).count()),
        ('Students in no course', Student.objects.filter(course__isnull=True).count()),
    ]
    return render(request, 'siteadmin/reports.html', {
        'totals': totals, 'attention': attention, 'trend': trend, 'trend_line': trend_line, 'trend_area': trend_area, 'by_dept': by_dept, 'series_names': list(series), 'weeks': weeks, 'courses': courses})


def _uuid_or_404(raw):
    """A malformed id from a form is a 404, not a server error."""
    try:
        return uuid.UUID(str(raw))
    except ValueError:
        raise Http404


def _log(request, obj, message, flag=CHANGE):
    """Record an admin change in Django's own admin history (visible at /admin/ under History)."""
    LogEntry.objects.log_action(
        user_id=request.user.pk, content_type_id=ContentType.objects.get_for_model(obj).pk,
        object_id=obj.pk, object_repr=str(obj)[:200], action_flag=flag, change_message=message)


def _courses_qs(q, flt, department):
    qs = (Course.objects.select_related('Instructor').prefetch_related('departments')
          .annotate(students_n=Count('students', distinct=True), assignments_n=Count('assignment', distinct=True))
          .order_by('title'))
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(code__icontains=q))
    if flt == 'no_instructor':
        qs = qs.filter(Instructor__isnull=True)
    elif flt == 'no_students':
        qs = qs.filter(students_n=0)
    if department.isdigit():
        qs = qs.filter(departments__id=int(department))
    return qs


@staff_required
def courses(request):
    q, flt, department = request.GET.get('q', '').strip(), request.GET.get('filter', ''), request.GET.get('department', '')
    page = Paginator(_courses_qs(q, flt, department), PAGE_SIZE).get_page(request.GET.get('page'))
    return render(request, 'siteadmin/courses.html', {
        'page': page, 'q': q, 'filter': flt, 'department': department, 'departments': Department.objects.all()})


@staff_required
def courses_export(request):
    qs = _courses_qs(request.GET.get('q', '').strip(), request.GET.get('filter', ''), request.GET.get('department', ''))
    return _csv_response(request, 'courses.csv', ['Course', 'Code', 'Instructor', 'Department', 'Students', 'Assignments'],
                         ((c.title, c.code, c.Instructor.name if c.Instructor else '',
                           ', '.join(d.name for d in c.departments.all()), c.students_n, c.assignments_n) for c in qs), 'courses')


@staff_required
def course_detail(request, code):
    course = get_object_or_404(Course.objects.select_related('Instructor'), code=code)
    return render(request, 'siteadmin/course_detail.html', {
        'course': course, 'students': course.students.order_by('name'),
        'instructors': Instructor.objects.order_by('name'), 'q': ''})


@staff_required
@require_POST
def course_instructor(request, code):
    course = get_object_or_404(Course, code=code)
    raw = request.POST.get('instructor_id', '')
    instructor = get_object_or_404(Instructor, pk=_uuid_or_404(raw)) if raw else None
    if instructor != course.Instructor:
        before = course.Instructor.name if course.Instructor else 'none'
        course.Instructor = instructor
        course.save(update_fields=['Instructor'])
        _log(request, course, f"Instructor changed from {before} to {instructor.name if instructor else 'none'}.")
    return redirect('siteadmin_course', code=code)


@staff_required
@require_POST
def course_unenrol(request, code):
    course = get_object_or_404(Course, code=code)
    student = get_object_or_404(course.students, pk=_uuid_or_404(request.POST.get('student_id')))
    student.course.remove(course)
    _log(request, course, f"Removed student {student.name} ({student.email}) from the course. Their submissions were kept.")
    return redirect('siteadmin_course', code=code)


# What staff can remove. Direct messages are deliberately absent: admins never read or delete them.
MODERATION = {
    'student-discussion': {
        'label': 'Student discussion', 'model': StudentDiscussion, 'text': 'content', 'search': ['content', 'sent_by__name'],
        'qs': lambda: StudentDiscussion.objects.select_related('sent_by', 'course'),
        'order': '-sent_at', 'row': lambda o: (o.content, o.sent_by.name, o.course.title, o.sent_at)},
    'instructor-discussion': {
        'label': 'Instructor discussion', 'model': InstructorDiscussion, 'text': 'content', 'search': ['content', 'sent_by__name'],
        'qs': lambda: InstructorDiscussion.objects.select_related('sent_by', 'course'),
        'order': '-sent_at', 'row': lambda o: (o.content, o.sent_by.name, o.course.title, o.sent_at)},
    'group-posts': {
        'label': 'Study group posts', 'model': GroupPost, 'text': 'body', 'search': ['body', 'author__name'],
        'qs': lambda: GroupPost.objects.select_related('author', 'group'),
        'order': '-created', 'row': lambda o: (o.body, o.author.name, o.group.name, o.created)},
    'quizzes': {
        'label': 'Quizzes', 'model': Quiz, 'text': 'title', 'search': ['title', 'course__title'],
        'qs': lambda: Quiz.objects.select_related('course').annotate(attempts_n=Count('attempts', distinct=True)),
        'order': '-created', 'row': lambda o: (o.title, 'Instructor', o.course.title, o.created)},
}


@staff_required
def moderation(request):
    kind = request.GET.get('kind')
    kind = kind if kind in MODERATION else 'student-discussion'
    cfg = MODERATION[kind]
    q = request.GET.get('q', '').strip()
    qs = cfg['qs']().order_by(cfg['order'])
    if q:
        cond = Q()
        for f in cfg['search']:
            cond |= Q(**{f'{f}__icontains': q})
        qs = qs.filter(cond)
    page = Paginator(qs, PAGE_SIZE).get_page(request.GET.get('page'))
    rows = []
    for o in page:
        text, who, where, when = cfg['row'](o)
        rows.append({'id': o.pk, 'text': text, 'who': who, 'where': where, 'when': when,
                     'attempts': getattr(o, 'attempts_n', None)})
    return render(request, 'siteadmin/moderation.html', {
        'kind': kind, 'kinds': [(k, c['label']) for k, c in MODERATION.items()], 'label': cfg['label'],
        'page': page, 'rows': rows, 'q': q})


@staff_required
@require_POST
def moderation_delete(request, kind, obj_id):
    cfg = MODERATION.get(kind) or None
    if cfg is None:
        raise Http404
    obj = get_object_or_404(cfg['qs'](), pk=obj_id)
    text, who, where, when = cfg['row'](obj)
    reason = request.POST.get('reason', '').strip()[:200]
    LogEntry.objects.log_action(
        user_id=request.user.pk, content_type_id=ContentType.objects.get_for_model(cfg['model']).pk,
        object_id=obj.pk, object_repr=str(text)[:200], action_flag=DELETION,
        change_message=f"Removed an item from {cfg['label']} (by {who}, in {where}): \"{str(text)[:300]}\"."
                       + (f" Reason: {reason}" if reason else ""))
    obj.delete()
    return redirect(f"{reverse('siteadmin_moderation')}?kind={kind}")


@staff_required
def tickets(request):
    status = request.GET.get('status', Ticket.OPEN)
    status = status if status in (Ticket.OPEN, Ticket.CLOSED, 'all') else Ticket.OPEN
    qs = Ticket.objects.select_related('student', 'instructor').annotate(replies_n=Count('replies'))
    if status != 'all':
        qs = qs.filter(status=status)
    page = Paginator(qs, PAGE_SIZE).get_page(request.GET.get('page'))
    return render(request, 'siteadmin/tickets.html', {
        'page': page, 'status': status, 'open_n': Ticket.objects.filter(status=Ticket.OPEN).count()})


@staff_required
def ticket_detail(request, ticket_id):
    ticket = get_object_or_404(Ticket.objects.select_related('student', 'instructor'), pk=ticket_id)
    form = ReplyForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        Reply.objects.create(ticket=ticket, from_staff=True, staff=request.user, body=form.cleaned_data['body'])
        ticket.save(update_fields=['updated'])
        return redirect('siteadmin_ticket', ticket_id=ticket.pk)
    return render(request, 'siteadmin/ticket_detail.html', {
        'ticket': ticket, 'form': form, 'replies': ticket.replies.select_related('staff')})


@staff_required
@require_POST
def ticket_status(request, ticket_id):
    ticket = get_object_or_404(Ticket, pk=ticket_id)
    new = Ticket.CLOSED if request.POST.get('status') == Ticket.CLOSED else Ticket.OPEN
    if new != ticket.status:
        ticket.status = new
        ticket.save(update_fields=['status', 'updated'])
        _log(request, ticket, f"Ticket status set to {new}.")
    return redirect('siteadmin_ticket', ticket_id=ticket.pk)


ACADEMICS = {
    'departments': {
        'label': 'Departments', 'one': 'department', 'model': Department, 'form': academic_forms.DepartmentForm,
        'qs': lambda: Department.objects.annotate(programs_n=Count('programs', distinct=True), courses_n=Count('courses', distinct=True)),
        'cols': [('Name', lambda o: o.name), ('Code', lambda o: o.code), ('Programs', lambda o: o.programs_n), ('Courses', lambda o: o.courses_n)]},
    'programs': {
        'label': 'Programs', 'one': 'program', 'model': Program, 'form': academic_forms.ProgramForm,
        'qs': lambda: Program.objects.select_related('department').annotate(courses_n=Count('courses', distinct=True)),
        'cols': [('Name', lambda o: o.name), ('Department', lambda o: o.department.name), ('Courses', lambda o: o.courses_n)]},
    'terms': {
        'label': 'Terms', 'one': 'term', 'model': Term, 'form': academic_forms.TermForm,
        'qs': lambda: Term.objects.annotate(sections_n=Count('sections')),
        'cols': [('Name', lambda o: o.name), ('Starts', lambda o: o.start_date), ('Ends', lambda o: o.end_date), ('Sections', lambda o: o.sections_n)]},
    'sections': {
        'label': 'Sections', 'one': 'section', 'model': Section, 'form': academic_forms.SectionForm,
        'qs': lambda: Section.objects.select_related('course', 'term'),
        'cols': [('Course', lambda o: o.course.title), ('Term', lambda o: o.term.name), ('Section', lambda o: o.name)]},
}


def _academic(kind):
    if kind not in ACADEMICS:
        raise Http404
    return ACADEMICS[kind]


@staff_required
def academics(request):
    kind = request.GET.get('kind')
    kind = kind if kind in ACADEMICS else 'departments'
    cfg = ACADEMICS[kind]
    page = Paginator(cfg['qs'](), PAGE_SIZE).get_page(request.GET.get('page'))
    today = datetime.date.today()
    rows = [{'id': o.pk, 'cells': [(h, fn(o)) for h, fn in cfg['cols']],
             'current': kind == 'terms' and o.start_date <= today <= o.end_date} for o in page]
    return render(request, 'siteadmin/academics.html', {
        'kind': kind, 'kinds': [(k, c['label']) for k, c in ACADEMICS.items()], 'cfg': cfg,
        'headers': [h for h, _ in cfg['cols']], 'rows': rows, 'page': page})


@staff_required
def academic_form(request, kind, obj_id=None):
    cfg = _academic(kind)
    obj = get_object_or_404(cfg['model'], pk=obj_id) if obj_id else None
    form = cfg['form'](request.POST or None, instance=obj)
    if request.method == 'POST' and form.is_valid():
        saved = form.save()
        _log(request, saved, f"{'Updated' if obj else 'Created'} {cfg['one']}: {saved}.", CHANGE if obj else ADDITION)
        return redirect(f"{reverse('siteadmin_academics')}?kind={kind}")
    return render(request, 'siteadmin/academic_form.html', {'kind': kind, 'cfg': cfg, 'form': form, 'obj': obj})


@staff_required
@require_POST
def academic_delete(request, kind, obj_id):
    cfg = _academic(kind)
    obj = get_object_or_404(cfg['model'], pk=obj_id)
    label = str(obj)
    try:
        obj.delete()
    except ProtectedError as exc:
        messages.error(request, f"Cannot delete {label}: it is still used by {len(exc.protected_objects)} other item(s). Remove those first.")
    else:
        LogEntry.objects.log_action(
            user_id=request.user.pk, content_type_id=ContentType.objects.get_for_model(cfg['model']).pk,
            object_id=obj_id, object_repr=label[:200], action_flag=DELETION, change_message=f"Deleted {cfg['one']}: {label}.")
        messages.success(request, f"Deleted {label}.")
    return redirect(f"{reverse('siteadmin_academics')}?kind={kind}")


@staff_required
def login_activity(request):
    """The latest admin login attempts: who tried, from where, and what happened."""
    return render(request, 'siteadmin/login_activity.html', {
        'events': AdminLoginEvent.objects.all()[:200], 'keep_days': throttle.AUDIT_KEEP.days})
