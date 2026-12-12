from django.urls import path

from . import views

urlpatterns = [
    path('messages/', views.inbox, name='inbox'),
    path('messages/<uuid:other_id>/', views.thread, name='thread'),
]
