from django.urls import path

from . import views

urlpatterns = [
    path('flashcards/', views.deck_list, name='deck_list'),
    path('flashcards/<int:deck_id>/', views.deck_detail, name='deck_detail'),
    path('flashcards/<int:deck_id>/delete/', views.deck_delete, name='deck_delete'),
    path('flashcards/<int:deck_id>/study/', views.study, name='study'),
    path('flashcards/<int:deck_id>/reset/', views.study_reset, name='study_reset'),
    path('flashcards/card/<int:card_id>/delete/', views.card_delete, name='card_delete'),
    path('flashcards/card/<int:card_id>/review/', views.card_review, name='card_review'),
]
