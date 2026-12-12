import datetime
import uuid
from . import error_pages
from django.shortcuts import get_object_or_404, redirect, render
from django.contrib import messages
from .models import Student, Course, Announcement, Assignment, Submission, Material, Instructor
from django.views.generic import TemplateView
from django.db.models import Count, Q
from django.http import HttpResponseRedirect
from django.views.decorators.http import require_POST
from .uploads import image_problem, upload_problem
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from .forms import AnnouncementForm, AssignmentForm, CourseForm, MaterialForm, RegisterForm
from django.contrib.auth.hashers import make_password, check_password
from django import forms
from django.core import validators
import logging

from throttle import utils as throttle

from django import forms


logger = logging.getLogger(__name__)


class LoginForm(forms.Form):
    email = forms.EmailField(label='Email', max_length=100)
    password = forms.CharField(widget=forms.PasswordInput)

def is_student_authorised(request, code):
    email = request.session.get('student_email')
    if email and Student.objects.filter(email=email, course__code=code).exists():
        return True
    else:
        return False

def is_instructor_authorised(request, code):
    if request.session.get('instructor_email') and code in Course.objects.filter(Instructor_id=request.session['instructor_id']).values_list('code', flat=True):
        return True
    else:
        return False

@require_POST
def deleteCourse(request, code):
    if request.session.get('instructor_email'):
        try:
            instructor = Instructor.objects.get(email=request.session['instructor_email'])
            course = Course.objects.get(code=code, Instructor=instructor)
            course.delete()
            messages.success(request, 'Course deleted successfully.')
            return redirect('instructorCourses')
        except Course.DoesNotExist:
            messages.error(request, 'Course does not exist or you do not have permission to delete this course.')
            return redirect('instructorCourses')
    else:
        return redirect('std_login')

def landing(request):
    return render(request, 'landing.html')

# register view
def register(request):
    if request.method == 'POST':
        form = RegisterForm(request.POST)
        if form.is_valid():
            user = form.save(commit=False)
            user.password = make_password(form.cleaned_data['password'])
            user.save()
            return redirect('std_login')  # Redirect to login page after successful registration
    else:
        form = RegisterForm()

    return render(request, 'registration_page.html', {'form': form})

# Custom Login page for both student and instructor
def std_login(request):
    error_messages = []

    if request.method == 'POST':
        form = LoginForm(request.POST)

        if form.is_valid():
            email = form.cleaned_data['email']
            password = form.cleaned_data['password']

            keys = throttle.user_keys(email, throttle.client_ip(request))
            wait = throttle.longest_wait(keys)
            student = None if wait else Student.objects.filter(email=email).first()
            instructor = None if wait else Instructor.objects.filter(email=email).first()

            if wait:
                error_messages.append(throttle.message(wait))
            elif student and student.suspended and check_password(password, student.password):
                error_messages.append('This account is suspended. Contact support.')
            elif instructor and instructor.suspended and check_password(password, instructor.password):
                error_messages.append('This account is suspended. Contact support.')
            elif student and check_password(password, student.password):
                throttle.clear(keys[0][0])
                request.session['student_email'] = email
                request.session['student_id'] = str(student.student_id)  # Convert UUID to string
                return redirect('myCourses')
            elif instructor and check_password(password, instructor.password):
                throttle.clear(keys[0][0])
                request.session['instructor_email'] = email
                request.session['instructor_id'] = str(instructor.instructor_id)  # Convert UUID to string
                return redirect('instructorCourses')
            else:
                for key, _ in keys:
                    throttle.record_failure(key)
                error_messages.append('Invalid login credentials.')
        else:
            error_messages.append('Invalid form data.')
    else:
        form = LoginForm()

    if 'student_email' in request.session:
        return redirect('/my/')
    elif 'instructor_email' in request.session:
        return redirect('/instructorCourses/')

    context = {'form': form, 'error_messages': error_messages}
    return render(request, 'login_page.html', context)

# Clears the session on logout
def std_logout(request):
    request.session.flush()
    return redirect('std_login')


# Display all courses (student view)
def myCourses(request):
    try:
        if request.session.get('student_email'):
            student = Student.objects.get(email=request.session['student_email'])
            
            courses = student.course.all().annotate(
                total_assignments=Count('assignment', distinct=True),
                done_assignments=Count(
                    'assignment__submission',
                    filter=Q(assignment__submission__student=student),
                    distinct=True))

            instructor = student.course.all().values_list('Instructor_id', flat=True)

            # not yet submitted, deadline still ahead
            due = Assignment.objects.filter(
                course_code__in=courses, deadline__gte=datetime.datetime.now()
            ).exclude(submission__student=student).order_by('deadline')

            context = {
                'courses': courses,
                'student': student,
                'instructor': instructor,
                'due_count': due.count(),
                'next_due': due.select_related('course_code')[:4],
                'week_events': due.select_related('course_code').filter(
                    deadline__lte=datetime.datetime.now() + datetime.timedelta(days=7))[:3],
                'recent_grades': Submission.objects.filter(
                    student=student, marks__isnull=False).select_related(
                    'assignment__course_code').order_by('-datetime')[:3],
                'announcements': Announcement.objects.filter(
                    course_code__in=courses).select_related('course_code')[:2],
                'greeting': ('morning', 'afternoon', 'evening')[
                    0 if datetime.datetime.now().hour < 12 else 1 if datetime.datetime.now().hour < 18 else 2],
                'overall_progress': round(100 * sum(c.done_assignments for c in courses) / total)
                    if (total := sum(c.total_assignments for c in courses)) else 0,
                'submitted_count': Submission.objects.filter(student=student).count(),
                'graded_count': Submission.objects.filter(
                    student=student, marks__isnull=False).count(),
            }

            return render(request, 'main/myCourses.html', context)
        else:
            return redirect('std_login')
    except Exception as e:
        print(f"Error: {e}")
        return render(request, 'error.html')


# Display all courses (instructor view)
def instructorCourses(request):
    try:
        if request.session['instructor_email']:
            instructor = Instructor.objects.get(
                email=request.session['instructor_email'])
            print(f"Instructor ID: {instructor.instructor_id}")
            courses = Course.objects.filter(Instructor=instructor).annotate(
                student_count=Count('students', distinct=True),
                to_grade=Count(
                    'assignment__submission',
                    filter=Q(assignment__submission__marks__isnull=True),
                    distinct=True))
            print(f"Courses: {courses}")
            # Student count of each course to show on the instructor page
            studentCount = Course.objects.all().annotate(student_count=Count('students'))
            print(f"Student Count: {studentCount}")
            studentCountDict = {}

            for course in studentCount:
                studentCountDict[course.code] = course.student_count
            print(f"Student Count Dict: {studentCountDict}")

            context = {
                'courses': courses,
                'instructor': instructor,
                'studentCount': studentCountDict,
                'total_students': Student.objects.filter(course__in=courses).distinct().count(),
                'total_to_grade': sum(c.to_grade for c in courses),
                'assignment_count': Assignment.objects.filter(course_code__in=courses).count(),
                'oldest_to_grade': Submission.objects.filter(
                    assignment__course_code__in=courses, marks__isnull=True).order_by('datetime').values_list('datetime', flat=True).first(),
                'needs_grading': Submission.objects.filter(
                    assignment__course_code__in=courses, marks__isnull=True).select_related(
                    'student', 'assignment__course_code').order_by('-datetime')[:4],
            }

            return render(request, 'main/instructorCourses.html', context)

        else:
            return redirect('std_login')
    except:

        return redirect('std_login')


# Particular course page (student view)
def course_page(request, code):
    try:
        print(f"Session Data: {request.session.items()}")
     
        course = Course.objects.get(code=code)
        print(f"course: {course}")
        if is_student_authorised(request, code):
            try:
                announcements = Announcement.objects.filter(course_code=course)
                print(f"Announcements: {announcements}")
                assignments = Assignment.objects.filter(course_code=course.code)
                print(f"Assignments: {assignments}")
                materials = Material.objects.filter(course_code=course.code)
                print(f"Materials: {materials}")
            except Exception as e:
                print(f"Error fetching course data: {e}")
                announcements = None
                assignments = None
                materials = None

            context = {
                'course': course,
                'announcements': announcements,
                'assignments': assignments,
                'materials': materials,
                'student': Student.objects.get(email=request.session['student_email'])
            }
            return render(request, 'main/course.html', context)
        else:
            return redirect('std_login')
    except Course.DoesNotExist:
        print("Course does not exist.")
        return redirect('std_login')
    except Exception as e:
        print(f"Unexpected error: {e}")
        return redirect('std_login')
    
# Particular course page (instructor view)
def course_page_instructor(request, code):
    if is_instructor_authorised(request, code):
        course = Course.objects.get(code=code)
        try:
            announcements = Announcement.objects.filter(course_code=course)
            assignments = Assignment.objects.filter(course_code=course.code)
            materials = Material.objects.filter(course_code=course.code)
            studentCount = Student.objects.filter(course=course).count()

            context = {
                'course': course,
                'announcements': announcements,
                'assignments': assignments[:3],
                'materials': materials,
                'instructor': Instructor.objects.get(email=request.session['instructor_email']),
                'studentCount': studentCount
            }

            return render(request, 'main/instructor_course.html', context)
        except Exception as e:
            print(f"Error: {e}")
            return redirect('std_login')
    else:
        return redirect('std_login')


def error(request):
    return error_pages.session_ended(request)


# Display user profile(student & instructor)
def profile(request, email):
    try:
        if 'student_email' in request.session and request.session['student_email'] == email:
            student = Student.objects.get(email=email)
            return render(request, 'main/profile.html', {'student': student})
        elif 'instructor_email' in request.session and request.session['instructor_email'] == email:
            instructor = Instructor.objects.get(email=email)
            return render(request, 'main/instructor_profile.html', {'instructor': instructor})
        else:
            return redirect('std_login')
    except Student.DoesNotExist:
        logger.error(f"Student with email {email} does not exist.")
        return render(request, 'error.html', {'message': 'Student not found.'})
    except Instructor.DoesNotExist:
        logger.error(f"Instructor with email {email} does not exist.")
        return render(request, 'error.html', {'message': 'Instructor not found.'})
    except Exception as e:
        logger.error(f"An unexpected error occurred: {e}")
        return render(request, 'error.html', {'message': 'An unexpected error occurred.'})


def addAnnouncement(request, code):
    if is_instructor_authorised(request, code):
        print('passed')
        if request.method == 'POST':
            form = AnnouncementForm(request.POST)
            form.instance.course_code = Course.objects.get(code=code)
            if form.is_valid():
                form.save()
                messages.success(
                    request, 'Announcement added successfully.')
                return redirect('/instructor/' + str(code))
        else:
            form = AnnouncementForm()
        return render(request, 'main/announcement.html', {'course': Course.objects.get(code=code), 'instructor': Instructor.objects.get(instructor_id=request.session['instructor_id']), 'form': form})
    else:
        return redirect('std_login')


@require_POST
def deleteAnnouncement(request, code, id):
    if is_instructor_authorised(request, code):
        try:
            announcement = Announcement.objects.get(course_code=code, id=id)
            announcement.delete()
            messages.warning(request, 'Announcement deleted successfully.')
            if request.POST.get('next') == 'announcements':  # whitelisted value, never a free URL
                return redirect('instructor_announcements')
            return redirect('/instructor/' + str(code))
        except:
            return redirect('/instructor/' + str(code))
    else:
        return redirect('std_login')


def _signed_in_instructor(request):
    email = request.session.get('instructor_email')
    return Instructor.objects.filter(email=email).first() if email else None


def announcements(request):
    instructor = _signed_in_instructor(request)
    if not instructor:
        return redirect('std_login')
    courses = list(Course.objects.filter(Instructor=instructor).order_by('title'))
    items = Announcement.objects.filter(course_code__in=courses).select_related('course_code')[:50]
    return render(request, 'main/announcements.html', {
        'instructor': instructor, 'courses': courses, 'items': items,
        'selected': request.GET.get('course', '')})


@require_POST
def post_announcement(request):
    instructor = _signed_in_instructor(request)
    if not instructor:
        return redirect('std_login')
    from django.utils.html import escape, linebreaks
    text = request.POST.get('message', '').strip()
    course = Course.objects.filter(Instructor=instructor, code=request.POST.get('course', '').strip() or 0).first() \
        if request.POST.get('course', '').strip().isdigit() else None
    if not course or not text:
        messages.error(request, 'Choose one of your courses and write a message.')
        return redirect('instructor_announcements')
    # stored as HTML like the editor's output, so plain text is escaped first
    Announcement.objects.create(course_code=course, description=linebreaks(escape(text)))
    messages.success(request, 'Announcement posted to %s.' % course.title)
    return redirect('instructor_announcements')


def editAnnouncement(request, code, id):
    if is_instructor_authorised(request, code):
        announcement = Announcement.objects.get(course_code_id=code, id=id)
        form = AnnouncementForm(instance=announcement)
        context = {
            'announcement': announcement,
            'course': Course.objects.get(code=code),
            'instructor': Instructor.objects.get(instructor_id=request.session['instructor_id']),
            'form': form
        }
        return render(request, 'main/update-announcement.html', context)
    else:
        return redirect('std_login')


def updateAnnouncement(request, code, id):
    if is_instructor_authorised(request, code):
        try:
            announcement = Announcement.objects.get(course_code_id=code, id=id)
            form = AnnouncementForm(request.POST, instance=announcement)
            if form.is_valid():
                form.save()
                messages.info(request, 'Announcement updated successfully.')
                return redirect('/instructor/' + str(code))
        except:
            return redirect('/instructor/' + str(code))

    else:
        return redirect('std_login')


def addAssignment(request, code):
    if is_instructor_authorised(request, code):
        if request.method == 'POST':
            form = AssignmentForm(request.POST, request.FILES)
            form.instance.course_code = Course.objects.get(code=code)
            if form.is_valid():
                form.save()
                messages.success(request, 'Assignment added successfully.')
                return redirect('/instructor/' + str(code))
        else:
            form = AssignmentForm()
        return render(request, 'main/assignment.html', {'course': Course.objects.get(code=code), 'instructor': Instructor.objects.get(instructor_id=request.session['instructor_id']), 'form': form})
    else:
        return redirect('std_login')


def assignmentPage(request, code, id):
    course = get_object_or_404(Course, code=code)
    if is_student_authorised(request, code):
        assignment = get_object_or_404(Assignment, course_code=course.code, id=id)
        try:

            submission = Submission.objects.get(assignment=assignment, student=Student.objects.get(
                student_id=request.session['student_id']))

            context = {
                'assignment': assignment,
                'course': course,
                'submission': submission,
                'time': datetime.datetime.now(),
                'student': Student.objects.get(student_id=request.session['student_id']),
                'courses': Student.objects.get(student_id=request.session['student_id']).course.all()
            }

            return render(request, 'main/assignment-portal.html', context)

        except:
            submission = None

        context = {
            'assignment': assignment,
            'course': course,
            'submission': submission,
            'time': datetime.datetime.now(),
            'student': Student.objects.get(student_id=request.session['student_id']),
            'courses': Student.objects.get(student_id=request.session['student_id']).course.all()
        }

        return render(request, 'main/assignment-portal.html', context)
    else:

        return redirect('std_login')


def allAssignments(request, code):
    if is_instructor_authorised(request, code):
        course = Course.objects.get(code=code)
        assignments = Assignment.objects.filter(course_code=course)
        studentCount = Student.objects.filter(course=course).count()

        context = {
            'assignments': assignments,
            'course': course,
            'instructor': Instructor.objects.get(instructor_id=request.session['instructor_id']),
            'studentCount': studentCount

        }
        return render(request, 'main/all-assignments.html', context)
    else:
        return redirect('std_login')


def allAssignmentsSTD(request, code):
    if is_student_authorised(request, code):
        course = Course.objects.get(code=code)
        assignments = Assignment.objects.filter(course_code=course)
        context = {
            'assignments': assignments,
            'course': course,
            'student': Student.objects.get(student_id=request.session['student_id']),

        }
        return render(request, 'main/all-assignments-std.html', context)
    else:
        return redirect('std_login')


def addSubmission(request, code, id):
    try:
        course = Course.objects.get(code=code)
        if is_student_authorised(request, code):
            # check if assignment is open
            assignment = Assignment.objects.get(course_code=course.code, id=id)
            if assignment.deadline < datetime.datetime.now():

                return redirect('/assignment/' + str(code) + '/' + str(id))

            if request.method == 'POST' and request.FILES.get('file'):
                problem = upload_problem(request.FILES['file'])
                if problem:
                    messages.error(request, problem)
                    return HttpResponseRedirect(request.path_info)
                assignment = Assignment.objects.get(
                    course_code=course.code, id=id)
                submission = Submission(assignment=assignment, student=Student.objects.get(
                    student_id=request.session['student_id']), file=request.FILES['file'],)
                submission.status = 'Submitted'
                submission.save()
                return HttpResponseRedirect(request.path_info)
            else:
                assignment = Assignment.objects.get(
                    course_code=course.code, id=id)
                submission = Submission.objects.get(assignment=assignment, student=Student.objects.get(
                    student_id=request.session['student_id']))
                context = {
                    'assignment': assignment,
                    'course': course,
                    'submission': submission,
                    'time': datetime.datetime.now(),
                    'student': Student.objects.get(student_id=request.session['student_id']),
                    'courses': Student.objects.get(student_id=request.session['student_id']).course.all()
                }

                return render(request, 'main/assignment-portal.html', context)
        else:
            return redirect('std_login')
    except:
        return HttpResponseRedirect(request.path_info)


def viewSubmission(request, code, id):
    try:
        course = Course.objects.get(code=code)
    except Course.DoesNotExist:
        messages.error(request, 'Course does not exist.')
        return redirect('instructorCourses')

    if is_instructor_authorised(request, code):
        try:
            assignment = Assignment.objects.get(course_code_id=code, id=id)
            submissions = Submission.objects.filter(assignment_id=assignment.id)

            context = {
                'course': course,
                'submissions': submissions,
                'assignment': assignment,
                'totalStudents': Student.objects.filter(course=course).count(),
                'instructor': Instructor.objects.get(email=request.session['instructor_email']),
                'courses': Course.objects.filter(Instructor__email=request.session['instructor_email'])
            }

            return render(request, 'main/assignment-view.html', context)

        except Assignment.DoesNotExist:
            messages.error(request, 'Assignment does not exist.')
            return redirect('/instructor/' + str(code))
        except Instructor.DoesNotExist:
            messages.error(request, 'Instructor does not exist.')
            return redirect('std_login')
        except Exception as e:
            messages.error(request, f'Unexpected error: {e}')
            return redirect('/instructor/' + str(code))
    else:
        return redirect('std_login')


def gradeSubmission(request, code, id, sub_id):
    try:
        course = Course.objects.get(code=code)
    except Course.DoesNotExist:
        messages.error(request, 'Course does not exist.')
        return redirect('instructorCourses')

    if is_instructor_authorised(request, code):
        try:
            assignment = Assignment.objects.get(course_code_id=code, id=id)
            submission = Submission.objects.get(assignment_id=assignment.id, id=sub_id)

            if request.method == 'POST':
                submission.marks = request.POST['marks']
                if request.POST['marks'] == '0':
                    submission.marks = 0
                submission.save()
                return HttpResponseRedirect(request.path_info)
            else:
                submissions = Submission.objects.filter(assignment_id=assignment.id)

                context = {
                    'course': course,
                    'submissions': submissions,
                    'assignment': assignment,
                    'totalStudents': Student.objects.filter(course=course).count(),
                    'instructor': Instructor.objects.get(instructor_id=request.session['instructor_id']),
                    'courses': Course.objects.filter(Instructor__instructor_id=request.session['instructor_id'])
                }

                return render(request, 'main/assignment-view.html', context)

        except Assignment.DoesNotExist:
            messages.error(request, 'Assignment does not exist.')
            return redirect('/instructor/' + str(code))
        except Submission.DoesNotExist:
            messages.error(request, 'Submission does not exist.')
            return redirect('/instructor/' + str(code))
        except Instructor.DoesNotExist:
            messages.error(request, 'Instructor does not exist.')
            return redirect('std_login')
        except Exception as e:
            messages.error(request, f'Unexpected error: {e}')
            return redirect('/error/')
    else:
        return redirect('std_login')

def addCourse(request):
    if request.session.get('instructor_email'):
        instructor = Instructor.objects.get(email=request.session['instructor_email'])
        
        if request.method == 'POST':
            form = CourseForm(request.POST)
            if form.is_valid():
                course = form.save(commit=False)
                course.Instructor = instructor
                course.save()
                messages.success(request, 'Course created successfully.')
                return redirect('instructorCourses')
        else:
            form = CourseForm()
        
        context = {
            'form': form,
            'instructor': instructor
        }
        
        return render(request, 'main/addCourse.html', context)
    else:
        return redirect('std_login')

def addCourseMaterial(request, code):
    if is_instructor_authorised(request, code):
        if request.method == 'POST':
            form = MaterialForm(request.POST, request.FILES)
            form.instance.course_code = Course.objects.get(code=code)
            if form.is_valid():
                form.save()
                messages.success(request, 'New course material added')
                return redirect('/instructor/' + str(code))
            else:
                return render(request, 'main/course-material.html', {'course': Course.objects.get(code=code), 'instructor': Instructor.objects.get(instructor_id=request.session['instructor_id']), 'form': form})
        else:
            form = MaterialForm()
            return render(request, 'main/course-material.html', {'course': Course.objects.get(code=code), 'instructor': Instructor.objects.get(instructor_id=request.session['instructor_id']), 'form': form})
    else:
        return redirect('std_login')


@require_POST
def deleteCourseMaterial(request, code, id):
    if is_instructor_authorised(request, code):
        get_object_or_404(Material, course_code__code=code, id=id).delete()
        messages.warning(request, 'Course material deleted')
        return redirect('/instructor/' + str(code))
    else:
        return redirect('std_login')
    
def edit_course(request, code):
    if request.session.get('instructor_email'):
        try:
            course = Course.objects.get(code=code, Instructor__email=request.session['instructor_email'])
        except Course.DoesNotExist:
            messages.error(request, 'Course does not exist or you do not have permission to edit this course.')
            return redirect('instructorCourses')

        if request.method == 'POST':
            form = CourseForm(request.POST, instance=course)
            if form.is_valid():
                form.save()
                messages.success(request, 'Course updated successfully.')
                return redirect('instructorCourses')
            else:
                messages.error(request, 'Please correct the errors below.')
        else:
            form = CourseForm(instance=course)

        context = {
            'form': form,
            'instructor': Instructor.objects.get(email=request.session['instructor_email'])
        }
        return render(request, 'main/editCourse.html', context)
    else:
        return redirect('std_login')

@require_POST
def withdraw_course(request, code):
    if request.session.get('student_email'):
        try:
            student = Student.objects.get(email=request.session['student_email'])
            course = Course.objects.get(code=code)
            student.course.remove(course)
            student.save()
            messages.success(request, 'You have successfully withdrawn from the course.')
            return redirect('myCourses')
        except Course.DoesNotExist:
            messages.error(request, 'Course does not exist.')
            return redirect('myCourses')
        except Student.DoesNotExist:
            messages.error(request, 'Student does not exist.')
            return redirect('std_login')
    else:
        return redirect('std_login')

def courses(request):
    if request.session.get('student_email') or request.session.get('instructor_email'):

        from academics.models import Department
        from django.core.paginator import Paginator
        courses = Course.objects.select_related('Instructor').prefetch_related('departments').order_by('title')
        q = request.GET.get('q', '').strip()
        if q:
            courses = courses.filter(Q(title__icontains=q) | Q(Instructor__name__icontains=q)
                                     | (Q(code=int(q)) if q.isdigit() and len(q) < 10 else Q(pk__in=[])))
        department = request.GET.get('department', '')
        if department.isdigit():
            courses = courses.filter(departments__id=int(department))
        instructor_id = request.GET.get('instructor', '')
        if instructor_id:
            try:
                courses = courses.filter(Instructor__instructor_id=uuid.UUID(instructor_id))
            except ValueError:
                courses = courses.none()
        total = courses.count()
        page = Paginator(courses, 8).get_page(request.GET.get('page'))
        student = None
        instructor = None

        if request.session.get('student_email'):
            student = Student.objects.get(email=request.session['student_email'])
        if request.session.get('instructor_email'):
            instructor = Instructor.objects.get(email=request.session['instructor_email'])

        enrolled = student.course.all() if student else None
        accessed = Course.objects.filter(Instructor=instructor) if instructor else None

        keep = '&'.join('%s=%s' % (k, v) for k, v in (('q', q), ('department', department), ('instructor', instructor_id)) if v)
        context = {
            'instructor': instructor,
            'courses': page,
            'page': page,
            'total': total,
            'filters': {'q': q, 'department': department, 'instructor': instructor_id},
            'departments': Department.objects.all(),
            'instructors': Instructor.objects.filter(course__isnull=False).distinct().order_by('name'),
            'keep': keep,
            'student': student,
            'enrolled': enrolled,
            'accessed': accessed
        }

        return render(request, 'main/all-courses.html', context)

    else:
        return redirect('std_login')



def access(request, code):
    if request.session.get('student_email'):
        course = get_object_or_404(Course, code=code)
        print(course)
        student = Student.objects.get(email=request.session['student_email'])
        print(student.email)
        if request.method == 'POST':
            if (request.POST['key']) == str(course.studentKey):
                student.course.add(course)
                student.save()
                return redirect('/my/')
            else:
                messages.error(request, 'Invalid key')
                return HttpResponseRedirect(request.path_info)
        else:
            return render(request, 'main/access.html', {'course': course, 'student': student})

    else:
        return redirect('std_login')


def search(request):
    if request.session.get('student_id') or request.session.get('instructor_id'):
        q = request.GET.get('q', '').strip()
        if request.method == 'GET' and q:
            courses = Course.objects.filter(
                Q(code__icontains=q) | 
                Q(title__icontains=q) | 
                Q(Instructor__name__icontains=q) | # Correct field name
                Q(description__icontains=q) 
            )

            student = None
            instructor = None
            if request.session.get('student_id'):
                student = Student.objects.get(student_id=request.session['student_id'])
            if request.session.get('instructor_id'):
                instructor = Instructor.objects.get(instructor_id=request.session['instructor_id'])

            enrolled = student.course.all() if student else None
            accessed = Course.objects.filter(Instructor=instructor) if instructor else None

            context = {
                'courses': courses,
                'instructor': instructor,
                'student': student,
                'enrolled': enrolled,
                'accessed': accessed,
                'q': q
            }
            return render(request, 'main/search.html', context)
        else:
            return HttpResponseRedirect(request.META.get('HTTP_REFERER') or '/')
    else:
        return redirect('std_login')

def changePasswordPrompt(request):
    if request.session.get('student_email'):
        student = Student.objects.get(email=request.session['student_email'])
        return render(request, 'main/changePassword.html', {'student': student})
    elif request.session.get('instructor_id'):
        instructor = Instructor.objects.get(instructor_id=request.session['instructor_id'])
        return render(request, 'main/changePasswordInstructor.html', {'instructor': instructor})
    else:
        return redirect('std_login')


def changePhotoPrompt(request):
    if request.session.get('student_email'):
        student = Student.objects.get(email=request.session['student_email'])
        return render(request, 'main/changePhoto.html', {'student': student})
    elif request.session.get('instructor_email'):
        instructor = Instructor.objects.get(email=request.session['instructor_email'])
        return render(request, 'main/changePhotoInstructor.html', {'instructor': instructor})
    else:
        return redirect('std_login')


def new_password_error(request):
    """Returns a message if the submitted new password is not acceptable, else None."""
    new = request.POST.get('newPassword', '')
    if 'confirmPassword' in request.POST and request.POST['confirmPassword'] != new:
        return 'Passwords do not match.'
    try:
        validate_password(new)
    except ValidationError as e:
        return ' '.join(e.messages)
    return None


def changePassword(request):
    if request.session.get('student_id'):
        student = Student.objects.get(
            student_id=request.session['student_id'])
        if request.method == 'POST':
            if check_password(request.POST['oldPassword'], student.password):
                problem = new_password_error(request)
                if problem:
                    messages.error(request, problem)
                    return redirect('/changePassword/')
                student.password = request.POST['newPassword']
                student.save()
                messages.success(request, 'Password was changed successfully')
                return redirect('/profile/' + str(student.student_id))
            else:
                messages.error(
                    request, 'Password is incorrect. Please try again')
                return redirect('/changePassword/')
        else:
            return render(request, 'main/changePassword.html', {'student': student})
    else:
        return redirect('std_login')


def changePasswordInstructor(request):
    if request.session.get('instructor_id'):
        instructor = Instructor.objects.get(
            instructor_id=request.session['instructor_id'])
        if request.method == 'POST':
            if check_password(request.POST['oldPassword'], instructor.password):
                problem = new_password_error(request)
                if problem:
                    messages.error(request, problem)
                    return redirect('/changePasswordInstructor/')
                instructor.password = request.POST['newPassword']
                instructor.save()
                messages.success(request, 'Password was changed successfully')
                return redirect('/instructorProfile/' + str(instructor.instructor_id))
            else:
                print('error')
                messages.error(
                    request, 'Password is incorrect. Please try again')
                return redirect('/changePasswordInstructor/')
        else:
            print(instructor)
            return render(request, 'main/changePasswordInstructor.html', {'instructor': instructor})
    else:
        return redirect('std_login')


def changePhoto(request):
    if request.session.get('student_id'):
        student = Student.objects.get(
            student_id=request.session['student_id'])
        if request.method == 'POST':
            photo = request.FILES.get('photo')
            problem = image_problem(photo) if photo else 'Please select a photo'
            if problem:
                messages.error(request, problem)
                return redirect('/changePhoto/')
            student.photo = photo
            student.save()
            messages.success(request, 'Photo was changed successfully')
            return redirect('/profile/' + str(student.student_id))
        else:
            return render(request, 'main/changePhoto.html', {'student': student})
    else:
        return redirect('std_login')


def changePhotoInstructor(request):
    if request.session.get('instructor_id'):
        instructor = Instructor.objects.get(
            instructor_id=request.session['instructor_id'])
        if request.method == 'POST':
            photo = request.FILES.get('photo')
            problem = image_problem(photo) if photo else 'Please select a photo'
            if problem:
                messages.error(request, problem)
                return redirect('/changePhotoInstructor/')
            instructor.photo = photo
            instructor.save()
            messages.success(request, 'Photo was changed successfully')
            return redirect('/instructorProfile/' + str(instructor.instructor_id))
        else:
            return render(request, 'main/changePhotoInstructor.html', {'instructor': instructor})
    else:
        return redirect('std_login')


def guestStudent(request):
    request.session.flush()
    try:
        student = Student.objects.get(name='Guest Student', email__isnull=False)
        request.session['student_email'] = student.email
        request.session['student_id'] = str(student.student_id)
        return redirect('myCourses')
    except:
        return redirect('std_login')


def guestInstructor(request):
    request.session.flush()
    try:
        instructor = Instructor.objects.get(name='Guest Instructor', email__isnull=False)
        request.session['instructor_email'] = instructor.email
        request.session['instructor_id'] = str(instructor.instructor_id)
        return redirect('instructorCourses')
    except:
        return redirect('std_login')


@require_POST
def join_by_code(request):
    """Enroll with a class code alone. Wrong codes are rate-limited so the code space cannot be swept."""
    email = request.session.get('student_email')
    student = Student.objects.filter(email=email).first() if email else None
    if not student:
        return redirect('std_login')
    keys = [(throttle.key_for('join', str(student.student_id)), throttle.LIMIT),
            (throttle.key_for('join-ip', throttle.client_ip(request)), 20)]
    wait = throttle.longest_wait(keys)
    code = request.POST.get('key', '').strip()
    course = Course.objects.filter(studentKey=int(code)).first() if code.isdigit() and len(code) < 10 and not wait else None
    if wait:
        messages.error(request, throttle.message(wait))
    elif course:
        student.course.add(course)
        throttle.clear(keys[0][0])
        return redirect('course', code=course.code)
    else:
        for key, _ in keys:
            throttle.record_failure(key)
        messages.error(request, 'Invalid key')
    return redirect('courses')
