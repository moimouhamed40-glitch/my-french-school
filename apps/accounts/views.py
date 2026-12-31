import json
from django.contrib.auth.decorators import login_required
from django.contrib.auth import authenticate, login, logout
from django.contrib import messages
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
"""
accounts/views.py
"""

import json
from datetime import datetime
from time import strftime
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.utils.translation import gettext_lazy as _
from django.contrib.auth import login, authenticate, logout
from django.views.decorators.http import require_POST
from django.db.models import Avg, Count, Q, Sum
from django.utils import timezone
from .decorators import teacher_required

from .models import User, StudentProfile, TeacherProfile, Notification, Progress, DictationSession
from .forms import (
    UserRegistrationForm, UserLoginForm, UserProfileForm,
    StudentProfileForm, TeacherProfileForm,
)
from apps.courses.models import Course, Lesson, Exercise, ExerciseSubmission


def home_view(request):
    from apps.courses.models import Course
    featured_courses = Course.objects.filter(is_published=True).order_by('-created_at')[:6]
    stats = {
        'total_students': User.objects.filter(role=User.Role.STUDENT).count(),
        'total_courses': Course.objects.filter(is_published=True).count(),
        'total_teachers': User.objects.filter(role=User.Role.TEACHER).count(),
    }
    return render(request, 'home.html', {
        'featured_courses': featured_courses,
        'stats': stats,
        'levels': Course.Level.choices,
    })


def register_view(request):
    if request.user.is_authenticated:
        return redirect('accounts:dashboard')

    form = UserRegistrationForm(request.POST or None)
    if form.is_valid():
        user = form.save()
        if user.role == User.Role.STUDENT:
            StudentProfile.objects.create(user=user)
        elif user.role == User.Role.TEACHER:
            TeacherProfile.objects.create(user=user)
        login(request, user)
        messages.success(request, 'Bienvenue sur la plateforme !')
        return redirect('accounts:dashboard')

    return render(request, 'accounts/register.html', {'form': form})


def login_view(request):
    if request.user.is_authenticated:
        return redirect('accounts:dashboard')

    if request.method == 'POST':
        username = request.POST.get('username')
        password = request.POST.get('password')
        user = authenticate(request, username=username, password=password)
        if user is not None:
            login(request, user)
            messages.success(request, f'Bonjour, {user.first_name or user.username} !')
            return redirect('accounts:dashboard')
        else:
            messages.error(request, 'Identifiants invalides.')

    return render(request, 'accounts/login.html')


def logout_view(request):
    logout(request)
    messages.info(request, 'Vous avez été déconnecté.')
    return redirect('accounts:login')


@login_required
def dashboard_view(request):
    user = request.user
    if user.is_staff or user.is_superuser:
        return admin_dashboard(request)
    elif hasattr(user, 'teacher_profile'):
        return teacher_dashboard(request)
    else:
        return student_dashboard(request)


def student_dashboard(request):
    user = request.user
    from apps.courses.models import Enrollment, ExerciseSubmission, Lesson
    from apps.live_stream.models import LiveSession
    from .models import Progress

    enrollments = Enrollment.objects.filter(student=user).select_related('course')[:5]
    recent_submissions = ExerciseSubmission.objects.filter(student=user).order_by('-submitted_at')[:5]
    upcoming_sessions = LiveSession.objects.filter(is_active=True).order_by('scheduled_at')[:3]
    profile, _ = StudentProfile.objects.get_or_create(user=user)
    notifications = Notification.objects.filter(user=user, is_read=False)[:5]

    # Overall progress stats
    total_lessons = Lesson.objects.filter(
        course__in=Enrollment.objects.filter(student=user).values('course').values('course')
    ).count()
    completed_lessons_count = Progress.objects.filter(
        student=user, completed_at__isnull=False
    ).count()
    overall_progress_pct = int((completed_lessons_count / total_lessons * 100) if total_lessons else 0)

    # Recent activity (last 5 actions)
    recent_activity = Progress.objects.filter(student=user).order_by('-completed_at')[:5]

    # === Chart data for dashboard ===

    # Line chart: lessons completed per week (last 4 weeks)
    from datetime import date, timedelta
    from django.db.models import Count
    from django.utils import timezone

    today = timezone.now().date()
    weeks_ago = [today - timedelta(weeks=i) for i in range(4)]
    weeks_data = []
    for w in weeks_ago:
        week_start = w - timedelta(days=w.weekday())
        week_end = week_start + timedelta(days=6)
        completed = Progress.objects.filter(
            student=user,
            completed_at__isnull=False,
            completed_at__gte=week_start,
            completed_at__lte=week_end
        ).count()
        weeks_data.append(completed)

    # Pie chart: progress by category
    from apps.courses.models import Course, Category

    enrolled_courses = Enrollment.objects.filter(student=user, is_completed_at__isnull=False)
    category_progress = {}
    for enrollment in enrolled_courses:
        cat = enrollment.course.category
        if cat:
            cat_name = cat.name
        else:
            cat_name = 'Non catégorisé'
        if cat_name not in category_progress:
            category_progress[cat_name] = {'completed': 0, 'total': 0}
        category_progress[cat_name]['total'] += 1

    # Count lessons per course
    for enrollment in enrolled_courses:
        course = enrollment.course
        completed_in_course = Progress.objects.filter(
            student=user,
            course=course,
            completed_at__isnull=False
        ).count()
        total_in_course = course.lessons.count()
        # Add to the category we already found
        if cat:
            cat_name = cat.name
        else:
            cat_name = 'Non catégorisé'
        if cat_name in category_progress:
            category_progress[cat_name]['completed'] += completed_in_course
        else:
            category_progress[cat_name] = {'completed': completed_in_course, 'total': total_in_course}

    # Bar chart: quiz scores
    from apps.courses.models import QuizAttempt

    quiz_scores = QuizAttempt.objects.filter(
        user=user
    ).values('quiz__lesson__course__title').annotate(
        avg_score=Avg('score')
    ).order_by('-avg_score')[:5]

    # Prepare chart data
    chart_data = {
        'weeks_data': weeks_data,
        'categories': list(category_progress.keys()),
        'completed_values': [v['completed'] for v in category_progress.values()],
        'total_values': [v['total'] for v in category_progress.values()],
        'quiz_scores': list(quiz_scores),
    }

    context = {
        'enrollments': enrollments,
        'recent_submissions': recent_submissions,
        'upcoming_sessions': upcoming_sessions,
        'profile': profile,
        'notifications': notifications,
        'unread_count': notifications.count(),
        'overall_progress_pct': overall_progress_pct,
        'completed_lessons_count': completed_lessons_count,
        'total_lessons': total_lessons,
        'recent_activity': recent_activity,
        'chart_data': json.dumps(chart_data),
        'weeks_data_json': json.dumps(weeks_data),
        'categories_json': json.dumps(list(category_progress.keys())),
        'completed_values_json': json.dumps([v['completed'] for v in category_progress.values()]),
        'total_values_json': json.dumps([v['total'] for v in category_progress.values()]),
    }
    return render(request, 'accounts/dashboard_student.html', context)


def teacher_dashboard(request):
    user = request.user
    from apps.courses.models import Course
    from apps.live_stream.models import LiveSession

    my_courses = Course.objects.filter(teacher=user).annotate(
        student_count=Count('enrollments'),
    ).order_by('-created_at')
    my_sessions = LiveSession.objects.filter(host=user).order_by('-created_at')[:5]
    profile, _ = TeacherProfile.objects.get_or_create(user=user)

    context = {
        'my_courses': my_courses,
        'my_sessions': my_sessions,
        'profile': profile,
        'total_students': sum(c.student_count for c in my_courses),
    }
    return render(request, 'accounts/dashboard_teacher.html', context)


def admin_dashboard(request):
    from apps.courses.models import Course
    from apps.live_stream.models import LiveSession

    stats = {
        'users': User.objects.values('role').annotate(count=Count('id')),
        'total_courses': Course.objects.count(),
        'published_courses': Course.objects.filter(is_published=True).count(),
        'active_sessions': LiveSession.objects.filter(is_active=True).count(),
        'recent_users': User.objects.order_by('-date_joined')[:10],
    }
    return render(request, 'accounts/dashboard_admin.html', {'stats': stats})


@login_required
def profile_view(request):
    user = request.user
    form = UserProfileForm(request.POST or None, request.FILES or None, instance=user)
    if form.is_valid():
        form.save()
        messages.success(request, 'Profil mis à jour.')
        return redirect('accounts:profile')

    role_form = None
    if hasattr(user, 'student_profile'):
        profile = user.student_profile
        role_form = StudentProfileForm(request.POST or None, instance=profile)
    elif hasattr(user, 'teacher_profile'):
        profile = user.teacher_profile
        role_form = TeacherProfileForm(request.POST or None, instance=profile)

    if role_form and request.method == 'POST' and role_form.is_valid():
        role_form.save()
        messages.success(request, 'Profil mis à jour.')
        return redirect('accounts:profile')

    return render(request, 'accounts/profile.html', {'form': form, 'role_form': role_form})


@login_required
def notifications_view(request):
    notifs = Notification.objects.filter(user=request.user).order_by('-created_at')
    notifs.filter(is_read=False).update(is_read=True)
    return render(request, 'accounts/notifications.html', {'notifications': notifs})


@login_required
def user_list_view(request):
    if not request.user.is_staff:
        messages.error(request, 'Accès refusé.')
        return redirect('accounts:dashboard')

    users = User.objects.all().order_by('-date_joined')
    return render(request, 'accounts/user_list.html', {'users': users})


@login_required
def profile_view(request):
    """User profile page with edit form and stats."""
    user = request.user
    profile = user.student_profile if user.is_student else user.teacher_profile

    # Count completed lessons across all courses
    from apps.courses.models import CourseProgress, Enrollment
    completed_lessons = CourseProgress.objects.filter(
        student=user, completed_at__isnull=False
    ).count()
    total_lessons = Lesson.objects.filter(
        course__in=Enrollment.objects.filter(student=user).values('course')
    ).count()
    overall_progress = int((completed_lessons / total_lessons * 100) if total_lessons else 0)

    # Count completed courses
    courses_completed = CourseProgress.objects.filter(
        student=user, completed_at__isnull=False
    ).values('lesson__course').distinct().count()

    # Streak days
    streak_days = profile.streak_days if hasattr(profile, 'streak_days') else 0

    # Badges earned
    from .models import StudentBadge, Badge
    badges = StudentBadge.objects.filter(student=user).select_related('badge')

    if request.method == 'POST':
        form = UserProfileForm(request.POST or None, request.FILES or None, instance=user)
        if form.is_valid():
            form.save()
            messages.success(request, 'Profil mis à jour.')
            return redirect('accounts:profile')
    else:
        form = UserProfileForm(instance=user)

    context = {
        'user': user,
        'profile': profile,
        'form': form,
        'completed_lessons': completed_lessons,
        'total_lessons': total_lessons,
        'overall_progress': overall_progress,
        'courses_completed': courses_completed,
        'streak_days': streak_days,
        'badges': badges,
    }
    return render(request, 'accounts/profile.html', context)


@login_required
def account_settings_view(request):
    """Account settings: theme and notification preferences."""
    user = request.user

    if request.method == 'POST':
        # Update theme and notification preferences
        theme = request.POST.get('theme_preference', 'dark')
        notifications = 'email_notifications' in request.POST
        user.theme_preference = theme
        user.email_notifications = notifications
        user.save()
        messages.success(request, 'Préférences enregistrées.')
        return redirect('accounts:account_settings')
    else:
        context = {
            'user': user,
            'theme_preference': user.theme_preference,
            'email_notifications': user.email_notifications,
        }
        return render(request, 'accounts/account_settings.html', context)


@login_required
def delete_account_view(request):
    """Delete account with password confirmation."""
    user = request.user

    if request.method == 'POST':
        password = request.POST.get('password')
        if user.check_password(password):
            user.delete()
            messages.success(request, 'Votre compte a été supprimé avec succès.')
            return redirect('accounts:home')
        else:
            messages.error(request, 'Mot de passe incorrect.')
    return render(request, 'accounts/delete_account.html')


@login_required
def notifications_view(request):
    """Notification list page with mark-as-read functionality."""
    user = request.user
    notifs = Notification.objects.filter(user=user).order_by('-created_at')

    if request.method == 'POST':
        notif_ids = request.POST.getlist('notif_ids')
        if notif_ids:
            Notification.objects.filter(pk__in=notif_ids, user=user).update(is_read=True)
        # Mark all as read if no specific IDs
        if not notif_ids:
            Notification.objects.filter(user=user, is_read=False).update(is_read=True)
        return redirect('accounts:notifications')

    # Mark first batch as read on load
    notifs.filter(is_read=False).update(is_read=True)

    context = {
        'notifications': notifs,
    }
    return render(request, 'accounts/notifications.html', context)


@login_required
def activity_feed(request):
    """Activity feed page: recent comments, completions, quiz passes."""
    from apps.courses.models import CourseProgress, QuizAttempt
    from apps.accounts.models import User

    user = request.user

    # Recent completions
    recent_completions = CourseProgress.objects.filter(
        student=user, completed_at__isnull=False
    ).select_related('course', 'lesson').order_by('-completed_at')[:10]

    # Recent quiz passes
    recent_quiz_passes = QuizAttempt.objects.filter(
        user=user, passed=True
    ).select_related('quiz').order_by('-completed_at')[:10]

    # Recent comments
    recent_comments = Comment.objects.filter(
        lesson__isnull=False
    ).select_related('user', 'lesson').order_by('-created_at')[:10]

    context = {
        'recent_completions': recent_completions,
        'recent_quiz_passes': recent_quiz_passes,
        'recent_comments': recent_comments,
    }
    return render(request, 'accounts/activity_feed.html', context)


def public_profile(request, username):
    """Public profile view showing user info, badges, and statistics."""
    user = get_object_or_404(User, username=username)
    profile = getattr(user, 'student_profile', None) or getattr(user, 'teacher_profile', None)

    # Badges earned
    from .models import StudentBadge
    badges = StudentBadge.objects.filter(student=user).select_related('badge')

    # Courses completed count
    from apps.courses.models import CourseProgress
    completed_courses_count = CourseProgress.objects.filter(
        student=user, completed_at__isnull=False
    ).values('lesson__course').distinct().count()

    context = {
        'profile_user': user,
        'profile': profile,
        'badges': badges,
        'completed_courses_count': completed_courses_count,
    }
    return render(request, 'accounts/public_profile.html', context)


def leaderboard(request):
    """Leaderboard page showing top 10 students by XP/points."""
    from django.db.models import Sum
    from apps.courses.models import QuizAttempt

    # Get top 10 students by total quiz scores
    top_students = User.objects.filter(
        role=User.Role.STUDENT
    ).annotate(
        total_score=Sum('quiz_attempts__score')
    ).order_by('-total_score')[:10]

    context = {
        'top_students': top_students,
    }
    return render(request, 'accounts/leaderboard.html', context)


# ─── PASSWORD RESET VIEWS ───────────────────────────────────────────────────────────────────

from django.contrib.auth.views import PasswordResetView, PasswordResetDoneView, PasswordResetConfirmView, PasswordResetCompleteView


class CustomPasswordResetView(PasswordResetView):
    """Password reset request page."""
    template_name = 'accounts/password_reset_form.html'
    email_template_name = 'accounts/emails/password_reset_email.html'
    subject_template_name = 'accounts/emails/password_reset_subject.txt'
    success_url = '/accounts/password-reset/done/'
    template_name_suffix = '_reset'


class CustomPasswordResetDoneView(PasswordResetDoneView):
    """Password reset done page."""
    template_name = 'accounts/password_reset_done.html'


class CustomPasswordResetConfirmView(PasswordResetConfirmView):
    """Password reset confirm page with new password form."""
    template_name = 'accounts/password_reset_confirm.html'
    success_url = '/accounts/password-reset/complete/'


class CustomPasswordResetCompleteView(PasswordResetCompleteView):
    """Password reset complete page."""
    template_name = 'accounts/password_reset_complete.html'


@login_required
@require_POST
def mark_lesson_complete_view(request, lesson_id):
    """Mark a lesson as completed and handle progress/streak/badge logic."""
    lesson = get_object_or_404(Lesson, pk=lesson_id)
    course = lesson.course
    user = request.user

    # Get or create progress for this student-lesson pair
    progress, created = Progress.objects.get_or_create(
        student=user,
        course=course,
        lesson=lesson,
        defaults={'completed': True, 'completed_at': timezone.now()},
    )

    if not progress.completed:
        progress.completed = True
        progress.completed_at = timezone.now()
        progress.save()

        # Update StudentProfile streak
        profile, _ = StudentProfile.objects.get_or_create(user=user)

        last_activity = profile.last_activity
        today = timezone.now().date()

        if last_activity:
            delta = today - last_activity.date()
            if delta.days == 1:
                # Consecutive day
                profile.streak_days += 1
            elif delta.days > 1:
                # Streak broken, reset to 1
                profile.streak_days = 1
        else:
            profile.streak_days = 1

        profile.last_activity = timezone.now()
        profile.save()

        # Award badges based on milestones
        award_badges(user, profile.streak_days)

        messages.success(request, _('Leçon marquée comme terminée !'))
    else:
        messages.info(request, _('Cette leçon était déjà marquée comme terminée.'))

    return redirect('courses:lesson', slug=course.slug, lesson_id=lesson.id)


def award_badges(user, streak_days):
    """Auto-award badges on milestones."""
    from .models import Badge, StudentBadge

    # Count completed lessons across all courses
    completed_lessons = Progress.objects.filter(student=user, completed_at__isnull=False).count()
    completed_courses = Progress.objects.filter(
        student=user, course__in=user.student_profile.completed_courses.all(), completed_at__isnull=False
    ).values('lesson__course').distinct().count()

    badge_specs = [
        ('first_lesson', Badge.BadgeType.FIRST_LESSON, completed_lessons >= 1),
        ('five_lessons', Badge.BadgeType.FIVE_LESSONS, completed_lessons >= 5),
        ('ten_lessons', Badge.BadgeType.TEN_LESSONS, completed_lessons >= 10),
        ('one_course', Badge.BadgeType.ONE_COURSE, completed_courses >= 1),
        ('seven_day_streak', Badge.BadgeType.SEVEN_DAY_STREAK, streak_days >= 7),
        ('fifteen_day_streak', Badge.BadgeType.FIFTEEN_DAY_STREAK, streak_days >= 15),
        ('thirty_day_streak', Badge.BadgeType.THIRTY_DAY_STREAK, streak_days >= 30),
    ]

    for badge_type, _, earned in badge_specs:
        if not earned:
            continue
        badge, created = Badge.objects.get_or_create(
            name=badge_type,
            defaults={
                'name': badge_type.replace('_', ' ').capitalize(),
                'badge_type': badge_type,
                'description': _('Badge automatique'),
                'icon': 'fa-solid fa-star',
            },
        )
        if not StudentBadge.objects.filter(student=user, badge=badge).exists():
            StudentBadge.objects.create(student=user, badge=badge)


@login_required
def statistics_view(request):
    """Statistics page: total time spent, lessons completed, courses completed, average score."""
    from django.db.models import Avg
    from apps.courses.models import CourseProgress

    user = request.user
    profile, _ = StudentProfile.objects.get_or_create(user=user)

    # Total time spent across all lessons
    total_time_progress = Progress.objects.filter(
        student=user, completed_at__isnull=False
    ).aggregate(total=Sum('time_spent_seconds'))

    # Lessons completed
    lessons_completed = Progress.objects.filter(student=user, completed_at__isnull=False).count()

    # Courses completed
    courses_completed = Progress.objects.filter(
        student=user, completed_at__isnull=False
    ).values('lesson__course').distinct().count()

    # Average score from exercise submissions
    avg_score = ExerciseSubmission.objects.filter(
        student=user
    ).aggregate(avg=Avg('score'))

    # Recent activity (last 5 actions)
    recent_activity = Progress.objects.filter(student=user).order_by('-completed_at')[:5]

    context = {
        'profile': profile,
        'lessons_completed': lessons_completed,
        'courses_completed': courses_completed,
        'total_time_minutes': (total_time_progress.get('total') or 0) // 60,
        'avg_score': round(avg_score.get('avg') or 0, 2),
        'recent_activity': recent_activity,
    }
    return render(request, 'accounts/dashboard_student_statistics.html', context)


@login_required
def dictation_view(request):
    """Interactive dictation page with TTS audio."""
    from django.utils import timezone

    # Get or create active session
    session, created = DictationSession.objects.get_or_create(
        user=request.user,
        status=DictationSession.Status.IN_PROGRESS,
        defaults={'started_at': timezone.now()},
    )

    if request.method == 'POST':
        data = request.POST
        user_answer = data.get('answer', '').strip()
        correct_word = data.get('correct_word', '').strip()

        is_correct = user_answer.lower() == correct_word.lower()
        session.correct_words += 1 if is_correct else 0
        session.total_words += 1
        session.status = DictationSession.Status.COMPLETED if session.total_words >= 10 else DictationSession.Status.IN_PROGRESS
        if session.status == DictationSession.Status.COMPLETED:
            session.completed_at = timezone.now()
        session.save()

        return JsonResponse({
            'is_correct': is_correct,
            'correct': correct_word,
            'user_answer': user_answer,
            'score': session.correct_words,
            'total': session.total_words,
            'progress_percent': session.progress_percent,
            'completed': session.status == DictationSession.Status.COMPLETED,
        })

    # Generate a random word for dictation from common French words
    import random
    dictionary_words = [
        {'fr': 'bonjour', 'ar': 'مرحبا', 'pron': '/bɔ̃.ʒuʁ/'},
        {'fr': 'merci', 'ar': 'شكراً', 'pron': '/mɛʁ.si/'},
        {'fr': "s'il vous plaît", 'ar': 'من فضلك', 'pron': '/sil vu plɛ/'},
        {'fr': 'au revoir', 'ar': 'مع السلامة', 'pron': '/o ʁə.vwar/'},
        {'fr': 'oui', 'ar': 'نعم', 'pron': '/wi/'},
        {'fr': 'non', 'ar': 'لا', 'pron': '/nɔ̃/'},
        {'fr': 'monsieur', 'ar': 'سيد', 'pron': '/məsjø/'},
        {'fr': 'madame', 'ar': 'Mrs', 'pron': '/madam/'},
        {'fr': 'enfant', 'ar': 'طفل', 'pron': '/ɑ̃.fɑ̃/'},
        {'fr': 'maison', 'ar': 'منزل', 'pron': '/mɛ.zɔ̃/'},
        {'fr': 'eau', 'ar': 'مياه', 'pron': '/o/'},
        {'fr': 'pain', 'ar': 'خبز', 'pron': '/pɛ̃/'},
        {'fr': 'vin', 'ar': 'خل', 'pron': '/vɛ̃/'},
        {'fr': 'viande', 'ar': 'لحم', 'pron': '/vɛ̃d/'},
        {'fr': 'salade', 'ar': 'سلطة', 'pron': '/sala.d/'},
        {'fr': 'fromage', 'ar': 'جبن', 'pron': '/fʁɔmaʒ/'},
        {'fr': 'pomme', 'ar': 'تفاحة', 'pron': '/ɔ̃.pɛ/'},
        {'fr': 'poireau', 'ar': 'بصل', 'pron': '/pwaʁ.o/'},
        {'fr': 'carotte', 'ar': 'جزر', 'pron': '/kɔ.ʁot/'},
        {'fr': 'poisson', 'ar': 'سمك', 'pron': '/pwɔ̃.sɔ̃/'},
        {'fr': 'poulet', 'ar': 'دجاج', 'pron': '/pulɛ/'},
        {'fr': 'riz', 'ar': 'أرز', 'pron': '/ʁi/'},
        {'fr': 'pâtes', 'ar': 'معكرونة', 'pron': '/pɑ.t/'},
        {'fr': 'sucre', 'ar': 'سكر', 'pron': '/sykʀ/'},
        {'fr': 'sel', 'ar': 'ملح', 'pron': '/sɛl/'},
        {'fr': 'poivre', 'ar': 'فلفل', 'pron': '/pwa.vʀ/'},
        {'fr': 'huile', 'ar': 'زيت', 'pron': '/ɥil/'},
        {'fr': 'citron', 'ar': 'ليمون', 'pron': '/sitrɔ̃/'},
        {'fr': 'orange', 'ar': 'برتقالة', 'pron': '/ɔʀɑ̃ʒ/'},
        {'fr': 'pain complet', 'ar': 'خبز whole', 'pron': '/pɑ̃ kɔ̃plɛ/'},
        {'fr': 'viande rouge', 'ar': 'لحم أحمر', 'pron': '/vɛ̃ ʁuʒ/'},
        {'fr': 'thé', 'ar': 'شاي', 'pron': '/te/'},
        {'fr': 'café', 'ar': 'قهوة', 'pron': '/ka.fe/'},
        {'fr': 'bon appétit', 'ar': 'بالهجة', 'pron': '/bɔ̃.ap.eti/'},
        {'fr': 'excusez-moi', 'ar': 'أنا آسف', 'pron': '/ek.syzmwa/'},
        {'fr': 'pardon', 'ar': 'عفواً', 'pron': '/paʀdɔ̃/'},
        {'fr': 'comment ça va', 'ar': 'كيف الحال', 'pron': '/kɔmɑ̃ sa va/'},
        {"fr": "je m'appelle", "ar": "اسمي", "pron": "/ʒe mapɛl/"},
        {'fr': 'enchanté', 'ar': 'تعرفت', 'pron': '/ɑ̃.ʃɑ̃te/'},
    ]

    word = random.choice(dictionary_words)

    return render(request, 'accounts/dictation.html', {
        'word': word,
        'score': session.correct_words,
        'total': session.total_words,
        'progress_percent': session.progress_percent,
    })


# Placement test views

def placement_take_view(request):
    """Placement test with 20 adaptive questions."""
    import json
    from django.db.models import Count, Q
    from apps.accounts.models import User, StudentProfile, Progress
    from apps.courses.models import Course, Lesson, Enrollment

    # Get user's current level
    user_level = request.user.level if hasattr(request.user, 'level') and request.user.level else 'A1'

    # Count completed quizzes to determine level
    completed_quizzes = 0
    if request.user.is_authenticated:
        from apps.courses.models import QuizAttempt
        completed_quizzes = QuizAttempt.objects.filter(
            user=request.user, passed=True
        ).count()

    # Determine starting level based on performance
    if completed_quizzes >= 5:
        user_level = 'B1'
    elif completed_quizzes >= 2:
        user_level = 'A2'
    else:
        user_level = 'A1'

    # Select 20 questions from the appropriate level range
    all_questions = PLACEMENT_QUESTIONS

    # Filter questions by level range (A1-B2 adaptive)
    if user_level == 'A1':
        filtered_questions = [q for q in all_questions if q['level'] in ['A1', 'A2']][:20]
    elif user_level == 'A2':
        filtered_questions = [q for q in all_questions if q['level'] in ['A2', 'B1']][:20]
    elif user_level == 'B1':
        filtered_questions = [q for q in all_questions if q['level'] in ['B1', 'B2']][:20]
    else:
        filtered_questions = all_questions[:20]

    if request.method == 'POST':
        data = request.POST
        score = 0
        total = min(len(filtered_questions), 20)

        for i in range(total):
            question_id = str(filtered_questions[i]['id'])
            selected = data.get(f'question_{question_id}')
            if selected is not None:
                try:
                    choice_index = int(selected)
                    if choice_index == filtered_questions[i]['correct_index']:
                        score += 1
                except (ValueError, IndexError):
                    pass

        # Estimate level based on score
        percentage = (score / 20) * 100
        if percentage >= 80:
            estimated_level = 'B2'
        elif percentage >= 65:
            estimated_level = 'B1'
        elif percentage >= 50:
            estimated_level = 'A2'
        else:
            estimated_level = 'A1'

        # Save progress
        profile, _ = StudentProfile.objects.get_or_create(user=request.user)
        # Store results in notes or create a record
        notes = profile.notes or ''
        notes += f'\nPlacement test taken on {strftime("%Y-%m-%d")}: Score {score}/20 ({percentage:.0f}%), Estimated level: {estimated_level}'
        profile.notes = notes[-500:]  # Keep last 500 chars
        profile.save()

        return render(request, 'accounts/placement_result.html', {
            'score': score,
            'total': 20,
            'percentage': percentage,
            'estimated_level': estimated_level,
            'user_level': user_level,
            'retake_url': '/placement-test/',
        })

    # Shuffle questions for the test
    import random
    questions = filtered_questions.copy()
    random.shuffle(questions)

    return render(request, 'accounts/placement_test.html', {
        'questions': questions,
        'user_level': user_level,
        'total_questions': len(questions),
    })


def placement_result_view(request):
    """Show placement test results."""
    from django.utils.formats import date_format
    from apps.accounts.models import StudentProfile

    profile, _ = StudentProfile.objects.get_or_create(user=request.user)

    # Get last placement test from notes
    notes = profile.notes or ''
    estimated_level = 'Non déterminé'
    last_test_date = None
    last_score = 0

    if notes:
        for line in notes.split('\n'):
            if 'Placement test' in line:
                try:
                    parts = line.split('Placement test taken on ')
                    if len(parts) > 1:
                        date_str = parts[1].split(',')[0]
                        last_test_date = date_str
                        score_part = parts[1].split('Score ')[1].split(',')[0] if 'Score ' in parts[1] else '0'
                        percentage_part = parts[1].split('%, Estimated level:')[0]
                        estimated_level = parts[1].split('%, Estimated level:')[1] if '%, Estimated level:' in parts[1] else estimated_level
                        last_score = int(score_part)
                except:
                    pass

    return render(request, 'accounts/placement_result.html', {
        'last_test_date': last_test_date,
        'last_score': last_score,
        'estimated_level': estimated_level,
        'user': request.user,
    })


# ─── TEACHER VIEWS ───────────────────────────────────────────────────────────────────

@teacher_required
def teacher_dashboard(request):
    """Teacher dashboard with statistics."""
    user = request.user
    from apps.courses.models import Course, Quiz

    my_courses = Course.objects.filter(teacher=user).annotate(
        student_count=Count('enrollments'),
    ).order_by('-created_at')
    my_quizzes = Quiz.objects.filter(lesson__course__teacher=user).distinct().count()

    # Calculate average score across all quiz attempts
    from apps.courses.models import QuizAttempt
    avg_score = QuizAttempt.objects.filter(
        quiz__lesson__course__teacher=user
    ).aggregate(avg=Avg('score'))

    profile, _ = TeacherProfile.objects.get_or_create(user=user)

    context = {
        'profile': profile,
        'my_courses': my_courses,
        'my_quizzes': my_quizzes,
        'avg_score': round(avg_score.get('avg') or 0, 2),
    }
    return render(request, 'accounts/dashboard_teacher.html', context)


@teacher_required
def teacher_course_detail(request, course_id):
    """Teacher course detail with enrolled students and progress."""
    from apps.courses.models import CourseProgress, Enrollment

    course = get_object_or_404(Course, pk=course_id, teacher=user)
    enrollments = Enrollment.objects.filter(course=course).select_related('student')
    progress = CourseProgress.objects.filter(course=course).select_related('student', 'lesson')

    context = {
        'course': course,
        'enrollments': enrollments,
        'progress': progress,
    }
    return render(request, 'accounts/teacher_course_detail.html', context)


@require_POST
@teacher_required
def delete_course(request, course_id):
    """Delete a course (teacher can only delete their own)."""
    course = get_object_or_404(Course, pk=course_id, teacher=user)
    course.delete()
    messages.success(request, 'Cours supprimé avec succès.')
    return redirect('accounts:teacher_dashboard')