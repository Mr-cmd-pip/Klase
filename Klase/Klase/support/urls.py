from django.urls import path

from . import views

urlpatterns = [
    path('support/', views.ticket_list, name='ticket_list'),
    path('support/<int:ticket_id>/', views.ticket_detail, name='ticket_detail'),
]
