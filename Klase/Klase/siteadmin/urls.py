from django.urls import path

from . import views

urlpatterns = [
    path('manage/', views.users, name='siteadmin_users'),
    path('manage/reports/', views.reports, name='siteadmin_reports'),
    path('manage/login/', views.admin_login, name='siteadmin_login'),
    path('manage/logout/', views.admin_logout, name='siteadmin_logout'),
    path('manage/students/<uuid:user_id>/', views.student_detail, name='siteadmin_student'),
    path('manage/instructors/<uuid:user_id>/', views.instructor_detail, name='siteadmin_instructor'),
]
