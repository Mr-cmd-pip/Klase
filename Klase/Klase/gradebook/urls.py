from django.urls import path

from . import views

urlpatterns = [
    path('gradebook/<int:code>/', views.gradebook, name='gradebook'),
    path('grades/', views.my_grades, name='my_grades'),
    path('students/', views.students, name='instructor_students'),
    path('analytics/', views.analytics, name='instructor_analytics'),
    path('students/export.csv', views.students_export, name='instructor_students_export'),
]
