from decimal import Decimal

from django.db.models import Max
from django.shortcuts import render

from main.models import Assignment, Submission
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
