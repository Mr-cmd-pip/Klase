from decimal import Decimal

from django.db.models import Max
import datetime

from django.shortcuts import redirect, render

from main.models import Assignment, Student, Submission
from quizzes.models import Attempt, Quiz
from quizzes.views import _access, _deny, _page


def _items(course):
    """Gradable columns: every assignment, plus quizzes that are published and have questions."""
    items = [{'kind': 'Assignment', 'id': a.id, 'title': a.title, 'max': a.marks}
             for a in Assignment.objects.filter(course_code=course).order_by('deadline')]
    for q in Quiz.objects.filter(course=course, published=True).order_by('created'):
        total = q.total_points()
        if total:
            items.append({'kind': 'Quiz', 'id': q.id, 'title': q.title, 'max': Decimal(total)})
    for i in items:
        i['key'] = (i['kind'], i['id'])
    return items


def _scores(course, student_ids):
    """{(kind, item_id): {student_id: score}}; quizzes use the best submitted attempt."""
    scores = {}
    for s in Submission.objects.filter(assignment__course_code=course, student_id__in=student_ids,
                                       marks__isnull=False):
        scores.setdefault(('Assignment', s.assignment_id), {})[s.student_id] = s.marks
    best = (Attempt.objects.filter(quiz__course=course, student_id__in=student_ids, submitted_at__isnull=False)
            .values('quiz_id', 'student_id').annotate(best=Max('score')))
    for row in best:
        scores.setdefault(('Quiz', row['quiz_id']), {})[row['student_id']] = row['best']
    return scores


def _row(student, items, scores):
    cells, earned, possible = [], Decimal(0), Decimal(0)
    for item in items:
        score = scores.get(item['key'], {}).get(student.student_id)
        cells.append(score)
        if score is not None and item['max']:
            earned += score
            possible += item['max']
    # percent covers graded items only, so a missing grade never counts as zero
    percent = round(earned / possible * 100, 1) if possible else None
    return {'student': student, 'cells': cells, 'pairs': list(zip(items, cells)), 'percent': percent}


def gradebook(request, code):
    role, course, person = _access(request, code)
    if not role:
        return _deny(request)
    items = _items(course)
    students = [person] if role == 'student' else list(course.students.order_by('name'))
    scores = _scores(course, [s.student_id for s in students])
    rows = [_row(s, items, scores) for s in students]
    return render(request, 'gradebook/gradebook.html', _page(role, course, person, items=items, rows=rows))


LETTERS = [(93, 'A'), (90, 'A-'), (87, 'B+'), (83, 'B'), (80, 'B-'), (77, 'C+'), (73, 'C'), (70, 'C-'), (60, 'D')]


def letter(percent):
    if percent is None:
        return None
    return next((l for floor, l in LETTERS if percent >= floor), 'F')


def my_grades(request):
    """Student overview across all enrolled courses; reuses the per-course gradebook maths."""
    email = request.session.get('student_email')
    student = Student.objects.filter(email=email).first() if email else None
    if not student:
        return redirect('std_login')
    courses = []
    for course in student.course.select_related('Instructor').order_by('title'):
        items = _items(course)
        row = _row(student, items, _scores(course, [student.student_id]))
        courses.append({'course': course, 'percent': row['percent'], 'letter': letter(row['percent']),
                        'graded': sum(c is not None for c in row['cells'])})
    percents = [c['percent'] for c in courses if c['percent'] is not None]
    average = round(sum(percents) / len(percents)) if percents else None
    subs = Submission.objects.filter(student=student, assignment__course_code__in=[c['course'] for c in courses])
    late = sum(1 for s in subs.select_related('assignment') if s.is_late())
    now = datetime.datetime.now()
    attention = []
    for a in (Assignment.objects.filter(course_code__in=[c['course'] for c in courses],
                                        deadline__lte=now + datetime.timedelta(days=7))
              .exclude(submission__student=student).select_related('course_code').order_by('deadline')[:5]):
        attention.append({'title': a.title, 'course': a.course_code.title, 'overdue': a.deadline < now,
                          'deadline': a.deadline})
    return render(request, 'gradebook/my_grades.html', {
        'student': student, 'courses': courses, 'average': average,
        'graded': sum(c['graded'] for c in courses), 'submitted': subs.count(), 'late': late,
        'on_time': round((subs.count() - late) / subs.count() * 100) if subs.count() else None,
        'attention': attention})
