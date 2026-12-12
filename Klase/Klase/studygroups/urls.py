from django.urls import path

from . import views

urlpatterns = [
    path('groups/', views.group_list, name='group_list'),
    path('groups/join/', views.group_join, name='group_join'),
    path('groups/<int:group_id>/', views.group_detail, name='group_detail'),
    path('groups/<int:group_id>/leave/', views.group_leave, name='group_leave'),
    path('groups/<int:group_id>/delete/', views.group_delete, name='group_delete'),
    path('groups/<int:group_id>/post/<int:post_id>/delete/', views.post_delete, name='post_delete'),
]
