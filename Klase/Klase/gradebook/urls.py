from django.urls import path

from . import views

urlpatterns = [
    path('gradebook/<int:code>/', views.gradebook, name='gradebook'),
    path('grades/', views.my_grades, name='my_grades'),
]
