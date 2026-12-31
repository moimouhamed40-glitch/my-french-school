from django.urls import path
from . import views

app_name = 'accounts'

urlpatterns = [
    path('', views.home_view, name='home'),
    path('register/', views.register_view, name='register'),
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('dashboard/', views.dashboard_view, name='dashboard'),
    path('profile/', views.profile_view, name='profile'),
    path('notifications/', views.notifications_view, name='notifications'),
    path('users/', views.user_list_view, name='user_list'),
    path('lesson/<int:lesson_id>/complete/', views.mark_lesson_complete_view, name='mark_lesson_complete'),
    path('statistics/', views.statistics_view, name='statistics'),
    path('teacher/', views.teacher_dashboard, name='teacher_dashboard'),
    path('course/<int:course_id>/', views.teacher_course_detail, name='teacher_course_detail'),
    path('course/<int:course_id>/delete/', views.delete_course, name='delete_course'),
    path('account-settings/', views.account_settings_view, name='account_settings'),
    path('delete-account/', views.delete_account_view, name='delete_account'),
    # Password reset URLs (using Django built-in views with custom templates)
    path('password-reset/', views.CustomPasswordResetView.as_view(), name='password_reset'),
    path('password-reset/done/', views.CustomPasswordResetDoneView.as_view(), name='password_reset_done'),
    path('password-reset/<uidb64>/<token>/', views.CustomPasswordResetConfirmView.as_view(), name='password_reset_confirm'),
    path('password-reset/complete/', views.CustomPasswordResetCompleteView.as_view(), name='password_reset_complete'),
    # Activity & social URLs
    path('activity/', views.activity_feed, name='activity_feed'),
    path('leaderboard/', views.leaderboard, name='leaderboard'),
    path('u/<str:username>/', views.public_profile, name='public_profile'),
    path('dictation/', views.dictation_view, name='dictation'),
    path('placement-test/', views.placement_take_view, name='placement_take'),
    path('placement-test/result/', views.placement_result_view, name='placement_result'),
]