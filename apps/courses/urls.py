"""courses/urls.py"""

from django.urls import path
from . import views

app_name = 'courses'

urlpatterns = [
    path('', views.course_list_view, name='list'),
    path('create/', views.create_course_view, name='create'),
    path('library/', views.literary_library_view, name='library'),
    path('library/<int:pk>/', views.literary_text_view, name='literary_text'),
    path('forum/', views.forum_list_view, name='forum'),
    path('forum/thread/<int:thread_id>/', views.forum_thread_view, name='forum_thread'),
    path('forum/new/', views.create_thread_view, name='create_thread'),
    path('<slug:slug>/', views.course_detail_view, name='detail'),
    path('<slug:slug>/enroll/', views.enroll_view, name='enroll'),
    path('<slug:slug>/edit/', views.edit_course_view, name='edit'),
    path('<slug:slug>/add-lesson/', views.add_lesson_view, name='add_lesson'),
    path('<slug:slug>/lesson/<int:lesson_id>/', views.lesson_view, name='lesson'),
    path('<slug:slug>/forum/', views.forum_list_view, name='course_forum'),
    path('<slug:slug>/forum/new/', views.create_thread_view, name='course_create_thread'),
    path('exercise/<int:exercise_id>/submit/', views.submit_exercise_view, name='submit_exercise'),
    path('<slug:slug>/quiz/', views.quiz_list_view, name='quiz_list'),
    path('<slug:slug>/quiz/<int:quiz_id>/take/', views.quiz_take_view, name='quiz_take'),
    path('<slug:slug>/quiz/<int:quiz_id>/result/', views.quiz_result_view, name='quiz_result'),
    path('<slug:slug>/quiz/<int:quiz_id>/certificate/', views.quiz_certificate_view, name='quiz_certificate'),
    path('search/', views.course_search, name='course_search'),
    path('flashcards/', views.flashcard_list_view, name='flashcard_list'),
    path('flashcard/<int:flashcard_id>/', views.flashcard_view, name='flashcard_detail'),
    path('flashcard/<int:flashcard_id>/respond/', views.flashcard_respond_view, name='flashcard_respond'),
    path('dictionary/', views.dictionary_view, name='dictionary'),
    path('review/', views.review_view, name='review'),
]
