from django.urls import path

from . import views

urlpatterns = [
    path('manage/', views.users, name='siteadmin_users'),
    path('manage/export/users.csv', views.users_export, name='siteadmin_users_export'),
    path('manage/courses/', views.courses, name='siteadmin_courses'),
    path('manage/export/courses.csv', views.courses_export, name='siteadmin_courses_export'),
    path('manage/courses/<int:code>/', views.course_detail, name='siteadmin_course'),
    path('manage/courses/<int:code>/instructor/', views.course_instructor, name='siteadmin_course_instructor'),
    path('manage/courses/<int:code>/unenrol/', views.course_unenrol, name='siteadmin_course_unenrol'),
    path('manage/moderation/', views.moderation, name='siteadmin_moderation'),
    path('manage/moderation/<str:kind>/<int:obj_id>/delete/', views.moderation_delete, name='siteadmin_moderation_delete'),
    path('manage/support/', views.tickets, name='siteadmin_tickets'),
    path('manage/support/<int:ticket_id>/', views.ticket_detail, name='siteadmin_ticket'),
    path('manage/support/<int:ticket_id>/status/', views.ticket_status, name='siteadmin_ticket_status'),
    path('manage/academics/', views.academics, name='siteadmin_academics'),
    path('manage/academics/<str:kind>/new/', views.academic_form, name='siteadmin_academic_new'),
    path('manage/academics/<str:kind>/<int:obj_id>/edit/', views.academic_form, name='siteadmin_academic_edit'),
    path('manage/academics/<str:kind>/<int:obj_id>/delete/', views.academic_delete, name='siteadmin_academic_delete'),
    path('manage/reports/', views.reports, name='siteadmin_reports'),
    path('manage/login-activity/', views.login_activity, name='siteadmin_login_activity'),
    path('manage/login/', views.admin_login, name='siteadmin_login'),
    path('manage/logout/', views.admin_logout, name='siteadmin_logout'),
    path('manage/students/<uuid:user_id>/', views.student_detail, name='siteadmin_student'),
    path('manage/instructors/<uuid:user_id>/', views.instructor_detail, name='siteadmin_instructor'),
    path('manage/<str:role>/<uuid:user_id>/suspend/', views.user_suspend, name='siteadmin_user_suspend'),
]
