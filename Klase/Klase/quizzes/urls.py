from django.urls import path

from . import views

urlpatterns = [
    path('quizzes/<int:code>/', views.quiz_list, name='quiz_list'),
    path('quizzes/<int:code>/new/', views.quiz_create, name='quiz_create'),
    path('quizzes/<int:code>/<int:quiz_id>/', views.quiz_detail, name='quiz_detail'),
    path('quizzes/<int:code>/<int:quiz_id>/publish/', views.quiz_publish, name='quiz_publish'),
    path('quizzes/<int:code>/<int:quiz_id>/delete/', views.quiz_delete, name='quiz_delete'),
    path('quizzes/<int:code>/<int:quiz_id>/question/<int:question_id>/delete/', views.question_delete, name='question_delete'),
    path('quizzes/<int:code>/<int:quiz_id>/results/', views.quiz_results, name='quiz_results'),
    path('quizzes/<int:code>/<int:quiz_id>/overview/', views.quiz_overview, name='quiz_overview'),
    path('quizzes/<int:code>/<int:quiz_id>/take/', views.quiz_take, name='quiz_take'),
    path('quizzes/<int:code>/<int:quiz_id>/attempt/<int:attempt_id>/', views.attempt_result, name='quiz_attempt'),
]
