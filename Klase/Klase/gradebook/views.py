from decimal import Decimal

from django.db.models import Max
import datetime

from django.shortcuts import redirect, render

from main.models import Assignment, Course, Instructor, Student, Submission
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


def _roster(course, q=''):
    """One row per enrolled student: progress (assignments submitted), grade (same maths as the gradebook), status."""
    items = _items(course)
    students = list(course.students.order_by('name'))
    if q:
        q = q.lower()
        students = [s for s in students if q in s.name.lower() or q in (s.email or '').lower()]
    ids = [s.student_id for s in students]
    scores = _scores(course, ids)
    assignments = list(Assignment.objects.filter(course_code=course))
    submitted = {}
    for sub in Submission.objects.filter(assignment__course_code=course, student_id__in=ids):
        submitted.setdefault(sub.student_id, set()).add(sub.assignment_id)
    attempted = set(Attempt.objects.filter(quiz__course=course, student_id__in=ids).values_list('student_id', flat=True))
    now = datetime.datetime.now()
    rows = []
    for st in students:
        done = submitted.get(st.student_id, set())
        overdue = sum(1 for a in assignments if a.id not in done and a.deadline < now)
        percent = _row(st, items, scores)['percent']
        if not done and st.student_id not in attempted:
            status = 'Not started'
        elif (percent is not None and percent < 60) or overdue >= 2:
            status = 'At risk'
        else:
            status = 'On track'
        rows.append({'student': st, 'progress': round(len(done) / len(assignments) * 100) if assignments else 0,
                     'percent': percent, 'status': status})
    return rows


def _my_course(request):
    """(instructor, their courses, the chosen course); a course code that is not theirs falls back to their first."""
    email = request.session.get('instructor_email')
    instructor = Instructor.objects.filter(email=email).first() if email else None
    if not instructor:
        return None, [], None
    courses = list(Course.objects.filter(Instructor=instructor).order_by('title'))
    raw = request.GET.get('course', '')
    chosen = next((c for c in courses if str(c.code) == raw), courses[0] if courses else None)
    return instructor, courses, chosen


def students(request):
    instructor, courses, course = _my_course(request)
    if not instructor:
        return redirect('std_login')
    q, tab = request.GET.get('q', '').strip(), request.GET.get('tab', 'all')
    rows = _roster(course, q) if course else []
    counts = {'all': len(rows), 'attention': sum(r['status'] == 'At risk' for r in rows),
              'notstarted': sum(r['status'] == 'Not started' for r in rows)}
    if tab == 'attention':
        rows = [r for r in rows if r['status'] == 'At risk']
    elif tab == 'notstarted':
        rows = [r for r in rows if r['status'] == 'Not started']
    else:
        tab = 'all'
    return render(request, 'gradebook/students.html', {
        'instructor': instructor, 'courses': courses, 'course': course, 'rows': rows, 'q': q, 'tab': tab, 'counts': counts})


def students_export(request):
    import csv
    from django.http import HttpResponse
    instructor, courses, course = _my_course(request)
    if not instructor:
        return redirect('std_login')
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = 'attachment; filename="students-%s.csv"' % (course.code if course else 'none')
    response['Cache-Control'] = 'no-store'
    writer = csv.writer(response)
    writer.writerow(['Name', 'Email', 'Progress %', 'Grade %', 'Status'])
    for r in (_roster(course) if course else []):
        cells = [r['student'].name, r['student'].email or '', r['progress'], '' if r['percent'] is None else r['percent'], r['status']]
        writer.writerow(["'" + str(c) if str(c)[:1] in ('=', '+', '-', '@', '\t', '\r') else c for c in cells])
    return response


def analytics(request):
    instructor, courses, course = _my_course(request)
    if not instructor:
        return redirect('std_login')
    ctx = {'instructor': instructor, 'courses': courses, 'course': course}
    if course:
        rows = _roster(course)
        graded = [r['percent'] for r in rows if r['percent'] is not None]
        items = _items(course)
        scores = _scores(course, [r['student'].student_id for r in rows])
        bars = []
        for it in items:
            got = list(scores.get(it['key'], {}).values())
            if got and it['max']:
                bars.append({'title': it['title'], 'pct': round(float(sum(got) / len(got) / it['max'] * 100))})
        subs = Submission.objects.filter(assignment__course_code=course).select_related('assignment')
        on_time = sum(1 for x in subs if x.datetime <= x.assignment.deadline)
        today = datetime.date.today()
        start = today - datetime.timedelta(days=today.weekday())
        weeks = [start - datetime.timedelta(weeks=i) for i in range(7, -1, -1)]
        counts = {w: set() for w in weeks}
        for x in subs.filter(datetime__gte=datetime.datetime.combine(weeks[0], datetime.time.min)):
            w = x.datetime.date() - datetime.timedelta(days=x.datetime.weekday())
            if w in counts:
                counts[w].add(x.student_id)
        series = [len(counts[w]) for w in weeks]
        top = max(series) or 1
        trend = [{'x': round(20 + i * 440 / 7), 'y': round(150 - n / top * 140), 'n': n, 'label': w} for i, (w, n) in enumerate(zip(weeks, series))]
        bands = [('90–100%', 90, 101), ('80–89%', 80, 90), ('70–79%', 70, 80), ('Below 70%', 0, 70)]  # en dashes, as in Figma
        dist = [{'label': l, 'n': sum(lo <= p < hi for p in graded)} for l, lo, hi in bands]
        peak = max((d['n'] for d in dist), default=0) or 1
        for d in dist:
            d['pct'] = round(d['n'] / peak * 100)
        ctx.update({
            'n': len(rows), 'average': round(sum(graded) / len(graded)) if graded else None,
            'completion': round(sum(r['progress'] for r in rows) / len(rows)) if rows else None,
            'on_time': round(on_time / len(subs) * 100) if subs else None, 'late': len(subs) - on_time,
            'submitting': len({x.student_id for x in subs}), 'bars': bars, 'dist': dist,
            'trend': trend, 'trend_line': ' '.join('%s,%s' % (t['x'], t['y']) for t in trend),
            'attention': [r for r in rows if r['status'] != 'On track'][:5]})
    return render(request, 'gradebook/analytics.html', ctx)
