from django import forms

from .models import Question, Quiz


class QuizForm(forms.ModelForm):
    class Meta:
        model = Quiz
        fields = ['title', 'instructions', 'time_limit_minutes', 'max_attempts']
        labels = {'time_limit_minutes': 'Time limit (minutes)'}
        widgets = {
            'title': forms.TextInput(attrs={'class': 'form-control'}),
            'instructions': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
            'time_limit_minutes': forms.NumberInput(attrs={'class': 'form-control', 'min': 1}),
            'max_attempts': forms.NumberInput(attrs={'class': 'form-control', 'min': 1}),
        }


class QuestionForm(forms.Form):
    text = forms.CharField(label='Question', widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 2}))
    kind = forms.ChoiceField(label='Type', choices=Question.KINDS, initial=Question.MULTIPLE_CHOICE,
                             widget=forms.Select(attrs={'class': 'form-select'}))
    points = forms.IntegerField(min_value=1, max_value=100, initial=1,
                                widget=forms.NumberInput(attrs={'class': 'form-control'}))
    choices = forms.CharField(
        label='Choices (multiple choice only)', required=False,
        help_text='One choice per line, 2 to 6 choices.',
        widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 4}))
    correct = forms.IntegerField(
        label='Correct choice number (multiple choice only)', required=False, min_value=1,
        widget=forms.NumberInput(attrs={'class': 'form-control'}))
    correct_tf = forms.ChoiceField(
        label='Correct answer (true / false only)', choices=[('true', 'True'), ('false', 'False')],
        required=False, widget=forms.Select(attrs={'class': 'form-select'}))

    def clean(self):
        data = super().clean()
        if data.get('kind') == Question.TRUE_FALSE:
            if not data.get('correct_tf'):
                self.add_error('correct_tf', 'Choose the correct answer.')
            data['choice_list'] = ['True', 'False']
            data['correct_index'] = 0 if data.get('correct_tf') == 'true' else 1
            return data
        lines = [line.strip() for line in (data.get('choices') or '').splitlines() if line.strip()]
        if not 2 <= len(lines) <= 6:
            self.add_error('choices', 'Enter between 2 and 6 choices, one per line.')
        correct = data.get('correct')
        if correct is None or not 1 <= correct <= max(len(lines), 1):
            self.add_error('correct', 'Enter the number of the correct choice.')
        data['choice_list'] = lines
        data['correct_index'] = (correct or 1) - 1
        return data
