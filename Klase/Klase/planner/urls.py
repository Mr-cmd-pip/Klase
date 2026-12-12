from django.urls import path

from . import views

urlpatterns = [
    path('planner/', views.planner, name='planner'),
    path('calendar/', views.calendar_month, name='calendar'),
    path('planner/<int:task_id>/toggle/', views.task_toggle, name='planner_toggle'),
    path('planner/<int:task_id>/delete/', views.task_delete, name='planner_delete'),
]
