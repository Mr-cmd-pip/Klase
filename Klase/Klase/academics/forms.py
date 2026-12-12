from django import forms

from .models import Department, Program, Section, Term

CTL = {'class': 'form-control'}
SEL = {'class': 'form-select'}


class DepartmentForm(forms.ModelForm):
    class Meta:
        model = Department
        fields = ['name', 'code', 'courses']
        widgets = {'name': forms.TextInput(attrs=CTL), 'code': forms.TextInput(attrs=CTL),
                   'courses': forms.SelectMultiple(attrs={**SEL, 'size': 8})}


class ProgramForm(forms.ModelForm):
    class Meta:
        model = Program
        fields = ['department', 'name', 'courses']
        widgets = {'department': forms.Select(attrs=SEL), 'name': forms.TextInput(attrs=CTL),
                   'courses': forms.SelectMultiple(attrs={**SEL, 'size': 8})}


class TermForm(forms.ModelForm):
    class Meta:
        model = Term
        fields = ['name', 'start_date', 'end_date']
        widgets = {'name': forms.TextInput(attrs=CTL), 'start_date': forms.DateInput(attrs={**CTL, 'type': 'date'}),
                   'end_date': forms.DateInput(attrs={**CTL, 'type': 'date'})}

    def clean(self):
        data = super().clean()
        if data.get('start_date') and data.get('end_date') and data['end_date'] < data['start_date']:
            self.add_error('end_date', 'The end date cannot be before the start date.')
        return data


class SectionForm(forms.ModelForm):
    class Meta:
        model = Section
        fields = ['course', 'term', 'name']
        widgets = {'course': forms.Select(attrs=SEL), 'term': forms.Select(attrs=SEL), 'name': forms.TextInput(attrs=CTL)}
