"""
accounts/models.py

Custom User model with role-based access control.
Roles: admin, teacher, student, guest
"""

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils.translation import gettext_lazy as _


class User(AbstractUser):
    """Extended user model with educational platform roles."""

    class Role(models.TextChoices):
        ADMIN = 'admin', _('Administrateur')
        TEACHER = 'teacher', _('Enseignant')
        STUDENT = 'student', _('Élève')
        GUEST = 'guest', _('Visiteur')

    class Level(models.TextChoices):
        A1 = 'A1', 'A1 - Débutant'
        A2 = 'A2', 'A2 - Élémentaire'
        B1 = 'B1', 'B1 - Intermédiaire'

    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.STUDENT,
        verbose_name=_('Rôle'),
    )
    bio = models.TextField(blank=True, verbose_name=_('Biographie'))
    avatar = models.ImageField(
        upload_to='avatars/',
        null=True,
        blank=True,
        verbose_name=_('Avatar'),
    )
    level = models.CharField(
        max_length=5,
        choices=Level.choices,
        default=Level.A1,
        blank=True,
        verbose_name=_('Niveau'),
    )
    phone = models.CharField(max_length=20, blank=True, verbose_name=_('Téléphone'))
    date_of_birth = models.DateField(null=True, blank=True, verbose_name=_('Date de naissance'))
    preferred_language = models.CharField(
        max_length=5,
        choices=[('fr', 'Français'), ('ar', 'العربية'), ('en', 'English')],
        default='fr',
        verbose_name=_('Langue préférée'),
    )
    theme_preference = models.CharField(
        max_length=10,
        choices=[('dark', 'Sombre'), ('light', 'Clair'), ('auto', 'Automatique')],
        default='dark',
        verbose_name=_('Thème préféré'),
    )
    email_notifications = models.BooleanField(
        default=True,
        verbose_name=_('Notifications par email'),
    )
    is_email_verified = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    # Teacher-specific fields
    specialization = models.CharField(max_length=200, blank=True, verbose_name=_('Spécialisation'))
    years_experience = models.PositiveSmallIntegerField(null=True, blank=True)

    class Meta:
        verbose_name = _('Utilisateur')
        verbose_name_plural = _('Utilisateurs')
        ordering = ['-date_joined']

    def __str__(self):
        return f"{self.get_full_name() or self.username} ({self.get_role_display()})"

    @property
    def is_teacher(self):
        return self.role == self.Role.TEACHER

    @property
    def is_student(self):
        return self.role == self.Role.STUDENT

    @property
    def is_platform_admin(self):
        return self.role == self.Role.ADMIN or self.is_superuser

    def get_avatar_url(self):
        if self.avatar:
            return self.avatar.url
        return '/static/images/default-avatar.png'


class StudentProfile(models.Model):
    """Extended profile for students with progress tracking."""

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name='student_profile',
    )
    total_points = models.PositiveIntegerField(default=0)
    completed_courses = models.ManyToManyField(
        'courses.Course',
        blank=True,
        related_name='completed_by',
    )
    streak_days = models.PositiveIntegerField(default=0)
    last_activity = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True, verbose_name=_('Notes personnelles'))

    class Meta:
        verbose_name = _('Profil élève')

    def __str__(self):
        return f"Profil de {self.user.username}"


class Progress(models.Model):
    """Track student progress through courses and lessons."""

    class ProgressStatus(models.TextChoices):
        IN_PROGRESS = 'in_progress', _('En cours')
        COMPLETED = 'completed', _('Terminé')
        NOT_STARTED = 'not_started', _('Non commencé')

    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='progress',
    )
    course = models.ForeignKey(
        'courses.Course',
        on_delete=models.CASCADE,
        related_name='progress',
    )
    lesson = models.ForeignKey(
        'courses.Lesson',
        on_delete=models.CASCADE,
        related_name='progress',
    )
    completed = models.BooleanField(default=False)
    completed_at = models.DateTimeField(null=True, blank=True)
    time_spent_seconds = models.PositiveIntegerField(default=0)

    class Meta:
        unique_together = ['student', 'course', 'lesson']
        ordering = ['-completed_at']
        verbose_name = _('Progression')

    def __str__(self):
        return f"{self.student.username} → {self.course.title} - {self.lesson.title} {'✓' if self.completed else '○'}"

    @property
    def status(self):
        return self.ProgressStatus.COMPLETED if self.completed else self.ProgressStatus.IN_PROGRESS

    @property
    def description(self):
        status_text = _('Terminé') if self.completed else _('En cours')
        return f"{self.course.title} — {self.lesson.title} ({status_text})"


class Badge(models.Model):
    """Platform badges/achievements awarded to students."""

    class BadgeType(models.TextChoices):
        FIRST_LESSON = 'first_lesson', _('Première leçon')
        FIVE_LESSONS = 'five_lessons', _('5 leçons')
        TEN_LESSONS = 'ten_lessons', _('10 leçons')
        ONE_COURSE = 'one_course', _('1er cours')
        SEVEN_DAY_STREAK = 'seven_day_streak', _('7 jours de connexion')
        FIFTEEN_DAY_STREAK = 'fifteen_day_streak', _('15 jours de connexion')
        THIRTY_DAY_STREAK = 'thirty_day_streak', _('30 jours de connexion')

    name = models.CharField(max_length=100, verbose_name=_('Nom'))
    badge_type = models.CharField(
        max_length=30,
        choices=BadgeType.choices,
        verbose_name=_('Type de badge'),
    )
    description = models.TextField(verbose_name=_('Description'))
    icon = models.CharField(max_length=50, verbose_name=_('Icône'))
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ['order', 'name']
        verbose_name = _('Badge')
        verbose_name_plural = _('Badges')

    def __str__(self):
        return f"{self.name} ({self.get_badge_type_display()})"


class StudentBadge(models.Model):
    """Link between a student and an awarded badge."""

    student = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='student_badges',
    )
    badge = models.ForeignKey(
        Badge,
        on_delete=models.CASCADE,
    )
    earned_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ['student', 'badge']
        verbose_name = _('Badge élève')

    def __str__(self):
        return f"{self.student.username} → {self.badge.name}"


class TeacherProfile(models.Model):
    """Extended profile for teachers."""

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name='teacher_profile',
    )
    certification = models.CharField(max_length=300, blank=True)
    institution = models.CharField(max_length=300, blank=True)
    ai_training_completed = models.BooleanField(default=False)
    total_students_taught = models.PositiveIntegerField(default=0)

    class Meta:
        verbose_name = _('Profil enseignant')

    def __str__(self):
        return f"Profil enseignant: {self.user.username}"


class Notification(models.Model):
    """Platform notifications for users."""

    class NotifType(models.TextChoices):
        INFO = 'info', _('Information')
        SUCCESS = 'success', _('Succès')
        WARNING = 'warning', _('Avertissement')
        COURSE = 'course', _('Cours')
        LIVE = 'live', _('Session Live')
        GRADE = 'grade', _('Note')

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='notifications')
    title = models.CharField(max_length=200)
    message = models.TextField()
    notif_type = models.CharField(max_length=20, choices=NotifType.choices, default=NotifType.INFO)
    is_read = models.BooleanField(default=False)
    link = models.URLField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = _('Notification')

    def __str__(self):
        return f"{self.title} → {self.user.username}"


class DictationSession(models.Model):
    """Track dictation practice sessions."""

    class Status(models.TextChoices):
        IN_PROGRESS = 'in_progress', _('En cours')
        COMPLETED = 'completed', _('Terminé')
        ABANDONED = 'abandoned', _('Abandonné')

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='dictation_sessions',
    )
    score = models.PositiveIntegerField(default=0, verbose_name='Score')
    total_words = models.PositiveIntegerField(default=0, verbose_name='Total mots')
    correct_words = models.PositiveIntegerField(default=0, verbose_name='Mots justes')
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.IN_PROGRESS,
    )
    started_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = _('Session de dictée')
        verbose_name_plural = _('Sessions de dictée')
        ordering = ['-started_at']

    def __str__(self):
        return f"Dictée de {self.user.username} - {self.get_status_display()} ({self.score}/{self.total_words})"

    @property
    def progress_percent(self):
        if self.total_words == 0:
            return 0
        return int((self.correct_words / self.total_words) * 100)
