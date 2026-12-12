from functools import wraps

from django import forms
from django.contrib.auth import login, logout
from django.contrib.auth.forms import AuthenticationForm
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from main.models import Instructor, Student
from quizzes.models import Attempt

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
