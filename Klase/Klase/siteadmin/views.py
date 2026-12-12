import datetime
import uuid
from functools import wraps

from django import forms
from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.contenttypes.models import ContentType
from django.contrib.auth import login, logout
from django.contrib.auth.forms import AuthenticationForm
from django.core.paginator import Paginator
from django.http import Http404
from django.db.models import Count, Q
from django.db.models.functions import TruncWeek
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from main.models import Assignment, Course, Instructor, Student, Submission
from messaging.models import Message
from quizzes.models import Attempt, Quiz
from studygroups.models import Group

PAGE_SIZE = 25


def staff_required(view):
    """Only Django staff users pass. Student and instructor sessions are separate and never qualify."""
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not (request.user.is_authenticated and request.user.is_staff and request.user.is_active):
            return redirect('siteadmin_login')
        return view(request, *args, **kwargs)
    return wrapper


class StaffLoginForm(AuthenticationForm):
    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if not user.is_staff:
            raise forms.ValidationError('This account is not an administrator.', code='not_staff')


def admin_login(request):
    if request.user.is_authenticated and request.user.is_staff:
        return redirect('siteadmin_users')
    form = StaffLoginForm(request, data=request.POST or None)
    if request.method == 'POST' and form.is_valid():
        request.session.flush()  # drop any student or instructor keys before the admin session starts
        login(request, form.get_user())
        return redirect('siteadmin_users')
    return render(request, 'siteadmin/login.html', {'form': form})


@require_POST
def admin_logout(request):
    logout(request)
    request.session.flush()
    return redirect('siteadmin_login')


@staff_required
def users(request):
    role = 'instructor' if request.GET.get('role') == 'instructor' else 'student'
    q = request.GET.get('q', '').strip()
    if role == 'student':
        qs = Student.objects.annotate(course_count=Count('course', distinct=True)).order_by('name')
        pk = 'student_id'
    else:
        qs = Instructor.objects.annotate(course_count=Count('course', distinct=True)).order_by('name')
        pk = 'instructor_id'
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(email__icontains=q))
    page = Paginator(qs, PAGE_SIZE).get_page(request.GET.get('page'))
    return render(request, 'siteadmin/users.html', {
        'role': role, 'q': q, 'page': page, 'pk_name': pk,
        'student_total': Student.objects.count(), 'instructor_total': Instructor.objects.count()})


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

    totals = [
        ('Students', Student.objects.count()), ('Instructors', Instructor.objects.count()),
        ('Courses', Course.objects.count()), ('Enrolments', Student.course.through.objects.count()),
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
        'totals': totals, 'attention': attention, 'series_names': list(series), 'weeks': weeks, 'courses': courses})


def _uuid_or_404(raw):
    """A malformed id from a form is a 404, not a server error."""
    try:
        return uuid.UUID(str(raw))
    except ValueError:
        raise Http404


def _log(request, obj, message):
    """Record an admin change in Django's own admin history (visible at /admin/ under History)."""
    LogEntry.objects.log_action(
        user_id=request.user.pk, content_type_id=ContentType.objects.get_for_model(obj).pk,
        object_id=obj.pk, object_repr=str(obj)[:200], action_flag=CHANGE, change_message=message)


@staff_required
def courses(request):
    q = request.GET.get('q', '').strip()
    flt = request.GET.get('filter', '')
    qs = (Course.objects.select_related('Instructor')
          .annotate(students_n=Count('students', distinct=True), assignments_n=Count('assignment', distinct=True))
          .order_by('title'))
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(code__icontains=q))
    if flt == 'no_instructor':
        qs = qs.filter(Instructor__isnull=True)
    elif flt == 'no_students':
        qs = qs.filter(students_n=0)
    page = Paginator(qs, PAGE_SIZE).get_page(request.GET.get('page'))
    return render(request, 'siteadmin/courses.html', {'page': page, 'q': q, 'filter': flt})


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
