import datetime

from django.contrib import messages
from django.db import transaction
from django.db.models import Count, Max, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from main.models import Course, Instructor, Student
from main.views import is_instructor_authorised, is_student_authorised

from .forms import QuestionForm, QuizForm
from .models import Attempt, Choice, Question, Quiz


def _access(request, code):
    """Return (role, course, person); role is None when the visitor has no access to the course."""
    course = get_object_or_404(Course, code=code)
    if is_instructor_authorised(request, code):
        person = Instructor.objects.get(email=request.session['instructor_email'])
        return 'instructor', course, person
    if is_student_authorised(request, code):
        person = Student.objects.get(email=request.session['student_email'])
        return 'student', course, person
    return None, course, None


def _page(role, course, person, **extra):
    return {'role': role, 'course': course, 'person': person, **extra}


def _deny(request):
    return redirect('std_login') if not (request.session.get('student_email') or request.session.get('instructor_email')) else redirect('error')


def quiz_list(request, code):
    role, course, person = _access(request, code)
    if not role:
        return _deny(request)
    if role == 'instructor':
        quizzes = course.quizzes.annotate(
            question_count=Count('questions', distinct=True),
            submitted_count=Count('attempts', filter=Q(attempts__submitted_at__isnull=False), distinct=True))
    else:
        quizzes = list(course.quizzes.filter(published=True).annotate(question_count=Count('questions', distinct=True)))
        for quiz in quizzes:
            mine = quiz.attempts.filter(student=person, submitted_at__isnull=False)
            quiz.attempts_used = quiz.attempts.filter(student=person).count()
            quiz.best_score = mine.aggregate(m=Max('score'))['m']
            quiz.in_progress = quiz.attempts.filter(student=person, submitted_at__isnull=True).exists()
    return render(request, 'quizzes/list.html', _page(role, course, person, quizzes=quizzes))


def quiz_overview(request, code, quiz_id):
    """What a student sees before starting: rules and details. Nothing is created until Start is pressed."""
    role, course, person = _access(request, code)
    if role != 'student':
        return _deny(request)
    quiz = get_object_or_404(Quiz, id=quiz_id, course=course, published=True)
    attempts = quiz.attempts.filter(student=person)
    used = attempts.count()
    in_progress = attempts.filter(submitted_at__isnull=True).exists()
    best = attempts.filter(submitted_at__isnull=False).aggregate(m=Max('score'))['m']
    if in_progress:
        state = 'In progress'
    elif used >= quiz.max_attempts:
        state = 'Completed'
    else:
        state = 'Not started' if not used else 'Retry available'
    return render(request, 'quizzes/overview.html', _page(
        role, course, person, quiz=quiz, question_count=quiz.questions.count(), total_points=quiz.total_points(),
        used=used, in_progress=in_progress, best=best, state=state,
        can_start=(in_progress or used < quiz.max_attempts) and quiz.questions.exists()))


def quiz_create(request, code):
    role, course, person = _access(request, code)
    if role != 'instructor':
        return _deny(request)
    form = QuizForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        quiz = form.save(commit=False)
        quiz.course = course
        quiz.save()
        messages.success(request, 'Quiz created. Add questions, then publish it.')
        return redirect('quiz_detail', code=code, quiz_id=quiz.id)
    return render(request, 'quizzes/create.html', _page(role, course, person, form=form))


def quiz_detail(request, code, quiz_id):
    role, course, person = _access(request, code)
    if role != 'instructor':
        return _deny(request)
    quiz = get_object_or_404(Quiz, id=quiz_id, course=course)
    form = QuestionForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        data = form.cleaned_data
        with transaction.atomic():
            question = Question.objects.create(
                quiz=quiz, text=data['text'], kind=data['kind'], points=data['points'],
                order=quiz.questions.count())
            for i, text in enumerate(data['choice_list']):
                Choice.objects.create(question=question, text=text, is_correct=(i == data['correct_index']))
        messages.success(request, 'Question added.')
        return redirect('quiz_detail', code=code, quiz_id=quiz.id)
    questions = quiz.questions.prefetch_related('choices')
    return render(request, 'quizzes/detail.html', _page(
        role, course, person, quiz=quiz, questions=questions, form=form,
        attempt_count=quiz.attempts.filter(submitted_at__isnull=False).count()))


@require_POST
def question_delete(request, code, quiz_id, question_id):
    role, course, person = _access(request, code)
    if role != 'instructor':
        return _deny(request)
    quiz = get_object_or_404(Quiz, id=quiz_id, course=course)
    if quiz.attempts.exists():
        messages.error(request, 'This quiz already has attempts, so its questions can no longer be removed.')
    else:
        get_object_or_404(Question, id=question_id, quiz=quiz).delete()
        if not quiz.questions.exists():
            Quiz.objects.filter(id=quiz.id).update(published=False)
    return redirect('quiz_detail', code=code, quiz_id=quiz.id)


@require_POST
def quiz_publish(request, code, quiz_id):
    role, course, person = _access(request, code)
    if role != 'instructor':
        return _deny(request)
    quiz = get_object_or_404(Quiz, id=quiz_id, course=course)
    if not quiz.published and not quiz.questions.exists():
        messages.error(request, 'Add at least one question before publishing.')
    else:
        quiz.published = not quiz.published
        quiz.save(update_fields=['published'])
    return redirect('quiz_detail', code=code, quiz_id=quiz.id)


@require_POST
def quiz_delete(request, code, quiz_id):
    role, course, person = _access(request, code)
    if role != 'instructor':
        return _deny(request)
    get_object_or_404(Quiz, id=quiz_id, course=course).delete()
    return redirect('quiz_list', code=code)


def quiz_results(request, code, quiz_id):
    role, course, person = _access(request, code)
    if role != 'instructor':
        return _deny(request)
    quiz = get_object_or_404(Quiz, id=quiz_id, course=course)
    attempts = quiz.attempts.filter(submitted_at__isnull=False).select_related('student').order_by('student__name', '-started_at')
    return render(request, 'quizzes/results.html', _page(
        role, course, person, quiz=quiz, attempts=attempts, total=quiz.total_points()))


def quiz_take(request, code, quiz_id):
    role, course, person = _access(request, code)
    if role != 'student':
        return _deny(request)
    quiz = get_object_or_404(Quiz, id=quiz_id, course=course, published=True)
    attempt = quiz.attempts.filter(student=person, submitted_at__isnull=True).first()

    if request.method == 'POST':
        if attempt is None:
            return redirect('quiz_list', code=code)
        selected = {}
        for key, value in request.POST.items():
            if key.startswith('q_') and key[2:].isdigit() and value.isdigit():
                selected[int(key[2:])] = int(value)
        attempt.finish(selected)
        if attempt.score == 0 and attempt.is_expired():
            messages.error(request, 'The time limit had passed, so this attempt was not graded.')
        return redirect('quiz_attempt', code=code, quiz_id=quiz.id, attempt_id=attempt.id)

    if attempt is not None and attempt.is_expired():
        attempt.finish()
        messages.error(request, 'Your previous attempt ran out of time and was not graded.')
        return redirect('quiz_attempt', code=code, quiz_id=quiz.id, attempt_id=attempt.id)
    if attempt is None:
        if quiz.attempts.filter(student=person).count() >= quiz.max_attempts:
            messages.error(request, 'You have used all attempts for this quiz.')
            return redirect('quiz_list', code=code)
        if not quiz.questions.exists():
            return redirect('quiz_list', code=code)
        attempt = Attempt.objects.create(quiz=quiz, student=person)
    questions = quiz.questions.prefetch_related('choices')
    return render(request, 'quizzes/take.html', _page(
        role, course, person, quiz=quiz, attempt=attempt, questions=questions,
        seconds_left=attempt.seconds_left()))


def attempt_result(request, code, quiz_id, attempt_id):
    role, course, person = _access(request, code)
    if not role:
        return _deny(request)
    quiz = get_object_or_404(Quiz, id=quiz_id, course=course)
    attempt = get_object_or_404(Attempt, id=attempt_id, quiz=quiz, submitted_at__isnull=False)
    if role == 'student' and attempt.student_id != person.student_id:
        return redirect('error')
    answers = {a.question_id: a.choice for a in attempt.answers.select_related('choice')}
    rows = []
    for question in quiz.questions.prefetch_related('choices'):
        chosen = answers.get(question.id)
        rows.append({
            'question': question, 'chosen': chosen, 'correct': question.correct_choice(),
            'is_right': bool(chosen and chosen.is_correct)})
    return render(request, 'quizzes/attempt.html', _page(
        role, course, person, quiz=quiz, attempt=attempt, rows=rows, total=quiz.total_points(),
        can_retry=role == 'student' and quiz.published
        and quiz.attempts.filter(student=person).count() < quiz.max_attempts))
