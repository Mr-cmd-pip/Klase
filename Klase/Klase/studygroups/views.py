from django import forms
from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from main.models import Student

from .models import Group, Membership, Post


class GroupForm(forms.ModelForm):
    class Meta:
        model = Group
        fields = ['name', 'description']
        widgets = {'name': forms.TextInput(attrs={'class': 'form-control'}),
                   'description': forms.TextInput(attrs={'class': 'form-control'})}


class PostForm(forms.ModelForm):
    class Meta:
        model = Post
        fields = ['body']
        labels = {'body': 'Message'}
        widgets = {'body': forms.Textarea(attrs={'class': 'form-control', 'rows': 3})}


def _student(request):
    email = request.session.get('student_email')
    return Student.objects.filter(email=email).first() if email else None


def _member_group(student, group_id):
    """A group the student belongs to; anyone else gets a 404 so group ids are not discoverable."""
    return get_object_or_404(Group, id=group_id, membership__student=student)


def group_list(request):
    student = _student(request)
    if not student:
        return redirect('std_login')
    form = GroupForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            group = form.save(commit=False)
            group.owner = student
            group.save()
            Membership.objects.create(group=group, student=student)
        return redirect('group_detail', group_id=group.id)
    return render(request, 'studygroups/list.html', {
        'student': student, 'form': form, 'groups': student.study_groups.all()})


def group_join(request):
    student = _student(request)
    if not student:
        return redirect('std_login')
    if request.method != 'POST':  # a bookmarked or mistyped link lands back on the list, not on an error page
        return redirect('group_list')
    code = request.POST.get('code', '').strip()
    group = Group.objects.filter(code=code).first() if code else None
    if group is None:
        messages.error(request, 'No group matches that invite code.')
        return redirect('group_list')
    Membership.objects.get_or_create(group=group, student=student)
    return redirect('group_detail', group_id=group.id)


def group_detail(request, group_id):
    student = _student(request)
    if not student:
        return redirect('std_login')
    group = _member_group(student, group_id)
    form = PostForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        post = form.save(commit=False)
        post.group, post.author = group, student
        post.save()
        return redirect('group_detail', group_id=group.id)
    return render(request, 'studygroups/detail.html', {
        'student': student, 'group': group, 'form': form,
        'members': group.membership_set.select_related('student'),
        'posts': group.posts.select_related('author')[:50]})


@require_POST
def group_leave(request, group_id):
    student = _student(request)
    if not student:
        return redirect('std_login')
    group = _member_group(student, group_id)
    with transaction.atomic():
        group.membership_set.filter(student=student).delete()
        successor = group.membership_set.first()
        if successor is None:
            group.delete()  # last member out
        elif group.owner_id == student.student_id:
            group.owner = successor.student
            group.save(update_fields=['owner'])
    return redirect('group_list')


@require_POST
def group_delete(request, group_id):
    student = _student(request)
    if not student:
        return redirect('std_login')
    get_object_or_404(Group, id=group_id, owner=student).delete()
    return redirect('group_list')


@require_POST
def post_delete(request, group_id, post_id):
    student = _student(request)
    if not student:
        return redirect('std_login')
    group = _member_group(student, group_id)
    post = get_object_or_404(Post, id=post_id, group=group)
    if post.author_id == student.student_id or group.owner_id == student.student_id:
        post.delete()
    return redirect('group_detail', group_id=group.id)
