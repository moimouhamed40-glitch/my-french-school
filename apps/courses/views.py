"""
courses/views.py

Course listing, detail, lesson player, exercise submission, forum, and library views.
"""

import json
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.utils.translation import gettext_lazy as _
from django.utils import timezone
from django.db.models import Count, Q
from django.http import JsonResponse
from django.views.decorators.http import require_POST
from django.core.paginator import Paginator, EmptyPage, PageNotAnInteger

from .models import (
    Course, Lesson, Exercise, ExerciseSubmission,
    Enrollment, CourseProgress, LiteraryText,
    ForumThread, ForumReply, Category,
    Quiz, Question, Choice, QuizAttempt,
)
from .forms import (
    CourseForm, LessonForm, ExerciseForm,
    ForumThreadForm, ForumReplyForm,
)
from apps.accounts.models import StudentProfile, Notification


# ─── PUBLIC VIEWS ─────────────────────────────────────────────────────────────

def course_list_view(request):
    """Browse all published courses, filterable by level and category."""
    courses = Course.objects.filter(is_published=True).select_related('teacher', 'category')
    level_filter = request.GET.get('level', '')
    category_filter = request.GET.get('category', '')
    search_q = request.GET.get('q', '')

    if level_filter:
        courses = courses.filter(level=level_filter)
    if category_filter:
        courses = courses.filter(category__slug=category_filter)
    if search_q:
        courses = courses.filter(
            Q(title__icontains=search_q) | Q(description__icontains=search_q)
        )

    courses = courses.annotate(student_count=Count('enrollments'))
    categories = Category.objects.all()

    # Pagination: 10 courses per page
    paginator = Paginator(courses, 10)
    page = request.GET.get('page')
    courses_page = paginator.get_page(page)

    return render(request, 'courses/list.html', {
        'courses': courses_page,
        'categories': categories,
        'level_choices': Course.Level.choices,
        'current_level': level_filter,
        'current_category': category_filter,
        'search_q': search_q,
    })


def course_detail_view(request, slug):
    """Course detail page with enrollment CTA."""
    course = get_object_or_404(Course, slug=slug, is_published=True)
    lessons = course.lessons.all()
    is_enrolled = False
    progress_pct = 0

    if request.user.is_authenticated:
        is_enrolled = Enrollment.objects.filter(
            student=request.user, course=course
        ).exists()
        if is_enrolled:
            from apps.accounts.models import Progress
            completed = Progress.objects.filter(
                student=request.user, course=course, completed=True
            ).count()
            total = lessons.count()
            progress_pct = int((completed / total * 100) if total else 0)

    return render(request, 'courses/detail.html', {
        'course': course,
        'lessons': lessons,
        'is_enrolled': is_enrolled,
        'progress_pct': progress_pct,
    })


@login_required
def enroll_view(request, slug):
    """Enroll a student in a course."""
    course = get_object_or_404(Course, slug=slug)
    
    # ✅ استخدم get_or_create بدلاً من create
    enrollment, created = Enrollment.objects.get_or_create(
        student=request.user,
        course=course
    )
    
    if created:
        messages.success(request, f'Vous êtes inscrit au cours "{course.title}" !')
    else:
        messages.info(request, f'Vous êtes déjà inscrit à ce cours.')
    
    return redirect('courses:detail', slug=course.slug)

@login_required
def lesson_view(request, slug, lesson_id):
    """Lesson player view."""
    course = get_object_or_404(Course, slug=slug)
    lesson = get_object_or_404(Lesson, pk=lesson_id, course=course)

    # Enforce enrollment for non-free lessons
    if not lesson.is_free_preview and not request.user.is_teacher:
        enrolled = Enrollment.objects.filter(student=request.user, course=course).exists()
        if not enrolled:
            messages.warning(request, _('Inscrivez-vous au cours pour accéder à cette leçon.'))
            return redirect('courses:detail', slug=slug)

    # Mark lesson as completed
    CourseProgress.objects.get_or_create(student=request.user, lesson=lesson)

    exercises = lesson.exercises.all()
    submitted_ids = ExerciseSubmission.objects.filter(
        student=request.user,
        exercise__in=exercises,
    ).values_list('exercise_id', flat=True)

    next_lesson = Lesson.objects.filter(
        course=course, order__gt=lesson.order
    ).order_by('order').first()

    prev_lesson = Lesson.objects.filter(
        course=course, order__lt=lesson.order
    ).order_by('-order').first()

    # Progress info for this student
    is_enrolled_now = request.user.is_authenticated
    current_lesson_progress = None
    if is_enrolled_now:
        from apps.accounts.models import Progress
        current_lesson_progress = Progress.objects.filter(
            student=request.user, lesson=lesson
        ).first()

    total_lessons = course.lessons.count()
    completed_count = 0
    course_progress_pct = 0
    if is_enrolled_now:
        from apps.accounts.models import Progress
        completed_count = Progress.objects.filter(
            student=request.user,
            course=course,
            completed=True,
        ).count()
        course_progress_pct = int((completed_count / total_lessons * 100) if total_lessons else 0)

    return render(request, 'courses/lesson.html', {
        'course': course,
        'lesson': lesson,
        'exercises': exercises,
        'submitted_ids': list(submitted_ids),
        'next_lesson': next_lesson,
        'prev_lesson': prev_lesson,
        'all_lessons': course.lessons.all(),
        'current_lesson_progress': current_lesson_progress,
        'course_progress_pct': course_progress_pct,
        'total_lessons': total_lessons,
    })


@login_required
@require_POST
def submit_exercise_view(request, exercise_id):
    """Handle exercise submission and auto-correction."""
    exercise = get_object_or_404(Exercise, pk=exercise_id)
    data = json.loads(request.body)
    student_answer = data.get('answer')

    # Auto-correction logic
    is_correct = False
    score = 0
    feedback = ''

    correct = exercise.correct_answer

    if exercise.exercise_type == Exercise.ExerciseType.MCQ:
        is_correct = str(student_answer) == str(correct.get('choice'))
    elif exercise.exercise_type == Exercise.ExerciseType.FILL_BLANK:
        # Compare list of answers case-insensitively
        student_list = [a.strip().lower() for a in (student_answer or [])]
        correct_list = [a.strip().lower() for a in correct.get('answers', [])]
        is_correct = student_list == correct_list
    elif exercise.exercise_type == Exercise.ExerciseType.ORDER_SENTENCE:
        student_order = student_answer if isinstance(student_answer, list) else []
        is_correct = student_order == correct.get('order', [])
    elif exercise.exercise_type == Exercise.ExerciseType.FREE_TEXT:
        # Free text: saved for teacher review
        is_correct = None
        feedback = _('Votre réponse a été enregistrée pour correction par l\'enseignant.')

    if is_correct:
        score = exercise.points
        feedback = feedback or _('Bonne réponse ! 🎉')
    elif is_correct is False:
        feedback = feedback or (
            _('Réponse incorrecte. ') +
            (f"Explication : {exercise.explanation}" if exercise.explanation else '')
        )

    attempt = ExerciseSubmission.objects.filter(
        student=request.user, exercise=exercise
    ).count() + 1

    submission = ExerciseSubmission.objects.create(
        student=request.user,
        exercise=exercise,
        answer_data={'answer': student_answer},
        is_correct=bool(is_correct),
        score=score,
        feedback=str(feedback),
        attempt_number=attempt,
    )

    # Award points
    if is_correct and score:
        profile, _ = StudentProfile.objects.get_or_create(user=request.user)
        profile.total_points += score
        profile.save()

    return JsonResponse({
        'is_correct': is_correct,
        'score': score,
        'feedback': str(feedback),
        'correct_answer': correct,
        'submission_id': submission.pk,
    })


# ─── TEACHER COURSE MANAGEMENT ────────────────────────────────────────────────

@login_required
def create_course_view(request):
    if not request.user.is_teacher and not request.user.is_platform_admin:
        messages.error(request, _('Accès refusé.'))
        return redirect('accounts:dashboard')

    form = CourseForm(request.POST or None, request.FILES or None)
    if form.is_valid():
        course = form.save(commit=False)
        course.teacher = request.user
        course.save()
        messages.success(request, _('Cours créé avec succès.'))
        return redirect('courses:edit', slug=course.slug)

    return render(request, 'courses/create.html', {'form': form})


@login_required
def edit_course_view(request, slug):
    course = get_object_or_404(Course, slug=slug, teacher=request.user)
    form = CourseForm(request.POST or None, request.FILES or None, instance=course)
    if form.is_valid():
        form.save()
        messages.success(request, _('Cours mis à jour.'))
        return redirect('courses:edit', slug=slug)

    lessons = course.lessons.all()
    return render(request, 'courses/edit.html', {
        'form': form,
        'course': course,
        'lessons': lessons,
    })


@login_required
def add_lesson_view(request, slug):
    course = get_object_or_404(Course, slug=slug, teacher=request.user)
    form = LessonForm(request.POST or None, request.FILES or None)
    if form.is_valid():
        lesson = form.save(commit=False)
        lesson.course = course
        lesson.order = course.lessons.count() + 1
        lesson.save()
        messages.success(request, _('Leçon ajoutée.'))
        return redirect('courses:edit', slug=slug)
    return render(request, 'courses/add_lesson.html', {'form': form, 'course': course})


# ─── LIBRARY ──────────────────────────────────────────────────────────────────

def literary_library_view(request):
    level_filter = request.GET.get('level', '')
    texts = LiteraryText.objects.all()
    if level_filter:
        texts = texts.filter(level=level_filter)
    return render(request, 'courses/library.html', {
        'texts': texts,
        'level_choices': Course.Level.choices,
        'current_level': level_filter,
    })


def literary_text_view(request, pk):
    text = get_object_or_404(LiteraryText, pk=pk)
    return render(request, 'courses/literary_text.html', {'text': text})


# ─── FORUM ────────────────────────────────────────────────────────────────────

@login_required
def forum_list_view(request, slug=None):
    if slug:
        course = get_object_or_404(Course, slug=slug)
        threads = ForumThread.objects.filter(course=course)
    else:
        course = None
        threads = ForumThread.objects.all()

    threads = threads.annotate(reply_count=Count('replies')).select_related('author')
    return render(request, 'courses/forum_list.html', {
        'threads': threads,
        'course': course,
    })


@login_required
def forum_thread_view(request, thread_id):
    thread = get_object_or_404(ForumThread, pk=thread_id)
    reply_form = ForumReplyForm(request.POST or None)

    if reply_form.is_valid():
        reply = reply_form.save(commit=False)
        reply.thread = thread
        reply.author = request.user
        reply.save()
        messages.success(request, _('Réponse publiée.'))
        return redirect('courses:forum_thread', thread_id=thread_id)

    return render(request, 'courses/forum_thread.html', {
        'thread': thread,
        'replies': thread.replies.select_related('author'),
        'reply_form': reply_form,
    })


@login_required
def create_thread_view(request, slug=None):
    course = get_object_or_404(Course, slug=slug) if slug else None
    form = ForumThreadForm(request.POST or None)
    if form.is_valid():
        thread = form.save(commit=False)
        thread.author = request.user
        thread.course = course
        thread.save()
        messages.success(request, _('Discussion créée.'))
        return redirect('courses:forum_thread', thread_id=thread.pk)
    return render(request, 'courses/create_thread.html', {'form': form, 'course': course})


# ─── FORUM & COMMENT VIEWS ───────────────────────────────────────────────────────────────────

@login_required
def forum_topic_list(request, slug):
    """List forum topics for a course."""
    course = get_object_or_404(Course, slug=slug)
    topics = ForumTopic.objects.filter(course=course, status=ForumTopic.Status.OPEN).order_by('-created_at')
    return render(request, 'courses/forum_topic_list.html', {'course': course, 'topics': topics})


@login_required
def forum_topic_detail(request, slug, topic_id):
    """Forum topic detail with replies."""
    course = get_object_or_404(Course, slug=slug)
    topic = get_object_or_404(ForumTopic, pk=topic_id, course=course)
    replies = topic.replies.select_related('user').order_by('created_at')

    if request.method == 'POST':
        form = ForumReplyForm(request.POST)
        if form.is_valid():
            reply = form.save(commit=False)
            reply.topic = topic
            reply.user = request.user
            reply.save()
            # Create notification for course teacher
            if course.teacher and course.teacher != request.user:
                Notification.objects.create(
                    user=course.teacher,
                    title='Nouvelle réponse sur le forum',
                    message=f'{request.user.username} a répondu à votre discussion "{topic.title}"',
                    notif_type=NotifType.FORUM,
                    link=f'/courses/{course.slug}/forum/{topic.id}/',
                )
            messages.success(request, 'Réponse publiée.')
            return redirect('courses:forum_topic_detail', slug=slug, topic_id=topic.id)
    else:
        form = ForumReplyForm()

    return render(request, 'courses/forum_topic_detail.html', {
        'course': course,
        'topic': topic,
        'replies': replies,
        'form': form,
    })


@login_required
def course_comment_view(request, slug, lesson_id):
    """Add a comment to a lesson."""
    lesson = get_object_or_404(Lesson, pk=lesson_id, course__slug=slug)
    course = lesson.course

    if request.method == 'POST':
        text = request.POST.get('text')
        if text:
            Comment.objects.create(
                user=request.user,
                lesson=lesson,
                course=course,
                text=text,
            )
            # Create notification for teacher
            if course.teacher and course.teacher != request.user:
                Notification.objects.create(
                    user=course.teacher,
                    title='Nouveau commentaire',
                    message=f'{request.user.username} a commenté la leçon "{lesson.title}"',
                    notif_type=NotifType.COURSE,
                    link=f'/courses/{course.slug}/lesson/{lesson.id}/',
                )
            messages.success(request, 'Commentaire publié.')
        else:
            messages.error(request, 'Le commentaire ne peut pas être vide.')
        return redirect('courses:lesson', slug=course.slug, lesson_id=lesson.id)

    return redirect('courses:lesson', slug=course.slug, lesson_id=lesson.id)


@login_required
@require_POST
def like_lesson(request, lesson_id):
    """Like/unlike a lesson via AJAX."""
    lesson = get_object_or_404(Lesson, pk=lesson_id)
    like, created = Like.objects.get_or_create(user=request.user, lesson=lesson)

    if not created:
        like.delete()
        liked = False
    else:
        liked = True

    count = lesson.likes.count()
    return JsonResponse({'liked': liked, 'count': count})


@login_required
def course_rate(request, slug):
    """Rate a course."""
    course = get_object_or_404(Course, slug=slug)

    if request.method == 'POST':
        score = request.POST.get('score')
        if score and score.isdigit() and 1 <= int(score) <= 5:
            Rating.objects.update_or_create(
                user=request.user,
                course=course,
                defaults={'score': int(score)},
            )
            messages.success(request, 'Note enregistrée.')
        else:
            messages.error(request, 'Note invalide. Veuillez choisir entre 1 et 5.')
    return redirect('courses:detail', slug=course.slug)


@login_required
def flashcard_list_view(request):
    """List flashcards for the current user, filtered by difficulty."""
    flashcards = Flashcard.objects.filter(user=request.user)

    # Filter by difficulty if specified
    difficulty = request.GET.get('difficulty', '')
    if difficulty:
        flashcards = flashcards.filter(difficulty=difficulty)

    return render(request, 'courses/flashcard_list.html', {
        'flashcards': flashcards,
        'difficulty': difficulty,
        'difficulty_choices': Flashcard.DifficultyLevel.choices,
    })


@login_required
def review_view(request):
    """Review difficult words page - shows HARD difficulty flashcards."""
    flashcards = Flashcard.objects.filter(user=request.user, difficulty=Flashcard.DifficultyLevel.HARD).order_by('-last_reviewed')

    return render(request, 'courses/review.html', {
        'flashcards': flashcards,
        'difficulty': 'hard',
        'difficulty_choices': Flashcard.DifficultyLevel.choices,
    })


@login_required
def flashcard_view(request, flashcard_id):
    """Show a single flashcard front, flip to back on click."""
    flashcard = get_object_or_404(Flashcard, pk=flashcard_id, user=request.user)
    return render(request, 'courses/flashcard_detail.html', {
        'flashcard': flashcard,
    })


@login_required
def flashcard_respond_view(request, flashcard_id):
    """Handle user responding to a flashcard (know / to review)."""
    flashcard = get_object_or_404(Flashcard, pk=flashcard_id, user=request.user)

    if request.method == 'POST':
        learned = request.POST.get('learned') == '1'
        # Update flashcard stats
        flashcard.times_reviewed += 1
        if learned:
            flashcard.times_known += 1
        flashcard.last_reviewed = timezone.now()
        # Update difficulty based on mastery
        if flashcard.times_reviewed > 0:
            mastery = flashcard.times_known / flashcard.times_reviewed
            if mastery >= 0.8:
                flashcard.difficulty = Flashcard.DifficultyLevel.EASY
            elif mastery >= 0.5:
                flashcard.difficulty = Flashcard.DifficultyLevel.MEDIUM
            else:
                flashcard.difficulty = Flashcard.DifficultyLevel.HARD
        flashcard.save()

        return JsonResponse({
            'success': True,
            'mastery': flashcard.progress_percent,
            'difficulty': flashcard.get_difficulty_display(),
        })

    return JsonResponse({'success': False})


@login_required
def flashcard_review_view(request):
    """Review difficult flashcards (À revoir)."""
    difficult_flashcards = Flashcard.objects.filter(
        user=request.user,
        difficulty=Flashcard.DifficultyLevel.HARD
    ).order_by('last_reviewed')

    if not difficult_flashcards.exists():
        difficult_flashcards = Flashcard.objects.filter(
            user=request.user
        ).order_by('times_known')[:10]

    return render(request, 'courses/flashcard_review.html', {
        'flashcards': difficult_flashcards,
    })


@login_required
def dictionary_view(request):
    """Simple French-Arabic dictionary page."""
    query = request.GET.get('q', '')

    # Static dataset of 100 common French words with Arabic translations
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
        {'fr': 'viande', 'ar': 'لحم', 'pron': '/vɛ̃d/'},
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
        {'fr': 'pêche', 'ar': '桃', 'pron': '/pɛʃ/'},
        {'fr': 'fraise', 'ar': 'فراولة', 'pron': '/fʁɛz/'},
        {'fr': 'raisin', 'ar': 'عنب', 'pron': '/ʁɛzɛ̃/'},
        {'fr': 'yaourt', 'ar': 'زبادي', 'pron': '/jaʔɔʀt/'},
        {'fr': 'lait', 'ar': 'حليب', 'pron': '/lɛ/'},
        {'fr': 'beurre', 'ar': 'زبدة', 'pron': '/bœʀ/'},
        {'fr': 'café', 'ar': 'قهوة', 'pron': '/ka.fe/'},
        {'fr': 'thé', 'ar': 'شاي', 'pron': '/te/'},
        {'fr': 'eau chaude', 'ar': 'مياه ساخنة', 'pron': '/o ʃo.zd/'},
        {'fr': 'pain complet', 'ar': 'خبزwhole', 'pron': '/pɑ̃ kɔ̃plɛ/'},
        {'fr': 'viande rouge', 'ar': 'لحم أحمر', 'pron': '/vɛ̃ ʁuʒ/'},
        {'fr': 'poulet grillé', 'ar': 'دجاج مشوي', 'pron': '/pulɛ ɡʁije/'},
        {'fr': 'riz parfumé', 'ar': 'أرز عطرية', 'pron': '/ʁi paʀ.fyme/'},
        {'fr': 'eau minérale', 'ar': 'مياه معبأة', 'pron': '/o mi.nE.ʀal/'},
        {'fr': 'vin rouge', 'ar': 'خل أحمر', 'pron': '/vɛ̃ ʁuʒ/'},
        {'fr': 'café au lait', 'ar': 'قهوة بالحليب', 'pron': '/ka.fe o lɛ/'},
        {'fr': 'thé à la menthe', 'ar': 'شاي بالنعناع', 'pron': '/te a la mɛn.tah/'},
        {'fr': 'bon appétit', 'ar': 'بالهجة', 'pron': '/bɔ̃.ap.eti/'},
        {'fr': 'excusez-moi', 'ar': 'أنا آسف', 'pron': '/ek.syzmwa/'},
        {'fr': 'pardon', 'ar': 'عفواً', 'pron': '/paʀdɔ̃/'},
        {'fr': 'comment ça va', 'ar': 'كيف الحال', 'pron': '/kɔmɑ̃ sa va/'},
        {"fr": "je m'appelle", "ar": "اسمي", "pron": "/ʒe mapɛl/"},
        {'fr': 'enchanté', 'ar': 'تعرفت', 'pron': '/ɑ̃.ʃɑ̃te/'},
    ]

    # Filter by query if provided
    results = dictionary_words
    if query:
        results = [w for w in dictionary_words if query.lower() in w['fr'] or query.lower() in w['ar']]

    return render(request, 'courses/dictionary.html', {
        'query': query,
        'results': results,
        'word_count': len(dictionary_words),
    })


@login_required
def course_search(request):
    """Advanced search page for courses."""
    query = request.GET.get('q', '')
    level = request.GET.get('level', '')
    category = request.GET.get('category', '')
    sort = request.GET.get('sort', 'newest')

    courses = Course.objects.filter(status=Course.Status.PUBLISHED).annotate(
        total_lessons=Count('lessons'),
        enrolled_count=Count('enrollments')
    )

    if query:
        courses = courses.filter(
            models.Q(title__icontains=query) |
            models.Q(description__icontains=query)
        )

    if level:
        courses = courses.filter(level=level)

    if category:
        courses = courses.filter(category__slug=category)

    # Sort
    if sort == 'newest':
        courses = courses.order_by('-created_at')
    elif sort == 'popular':
        courses = courses.order_by('-enrolled_count')
    elif sort == 'rating':
        courses = courses.order_by('-ratings__score')

    # Get categories for filter
    categories = Category.objects.filter(course__in=courses.distinct()).annotate(
        course_count=Count('course')
    ).distinct()[:10]

    # Pagination
    paginator = Paginator(courses, 12)
    page_number = request.GET.get('page', 1)
    page_obj = paginator.get_page(page_number)

    # Record search query
    from .models import SearchQuery
    SearchQuery.objects.create(
        user=request.user,
        query=query if query else '',
        search_type=SearchQuery.SearchType.ALL if query else SearchQuery.SearchType.ALL,
        results_count=page_obj.paginator.count,
    )

    return render(request, 'courses/search_results.html', {
        'page_obj': page_obj,
        'query': query,
        'level': level,
        'category': category if category else None,
        'sort': sort,
        'level_choices': Course.Level.choices,
        'categories': categories,
    })


# ─── QUIZ VIEWS ───────────────────────────────────────────────────────────────────

@login_required
def quiz_list_view(request, slug):
    """List all quizzes for a course."""
    course = get_object_or_404(Course, slug=slug)
    quizzes = Quiz.objects.filter(lesson__course=course).distinct().order_by('-id')
    return render(request, 'courses/quiz_list.html', {'course': course, 'quizzes': quizzes})


@login_required
def quiz_take_view(request, slug, quiz_id):
    """Quiz taking page with questions and timer."""
    course = get_object_or_404(Course, slug=slug)
    quiz = get_object_or_404(Quiz, pk=quiz_id, lesson__course=course)
    questions = quiz.questions.order_by('order')

    # Check if user already attempted this quiz
    existing_attempt = QuizAttempt.objects.filter(user=request.user, quiz=quiz).first()
    if existing_attempt and existing_attempt.completed_at:
        return redirect('courses:quiz_result', slug=slug, quiz_id=quiz.id)

    if request.method == 'POST':
        score = 0
        total_points = 0
        answers = []
        correct_count = 0
        incorrect_count = 0

        for question in questions:
            selected_choice_id = request.POST.get(f'question_{question.id}')
            is_correct = False
            if selected_choice_id:
                try:
                    choice = Choice.objects.get(pk=selected_choice_id, question=question)
                    is_correct = choice.is_correct
                    if is_correct:
                        score += question.points
                        correct_count += 1
                    else:
                        incorrect_count += 1
                except Choice.DoesNotExist:
                    pass
            total_points += question.points
            answers.append({
                'question_id': question.id,
                'selected_choice_id': int(selected_choice_id) if selected_choice_id else None,
                'is_correct': is_correct,
            })

        passed = score >= quiz.passing_score
        attempt = QuizAttempt.objects.create(
            user=request.user,
            quiz=quiz,
            score=score,
            passed=passed,
            completed_at=timezone.now(),
            answers_json=answers,
        )

        # Update course progress for each question's lesson
        for answer in answers:
            if answer['is_correct']:
                lesson = question.quiz.lesson
                Progress.objects.get_or_create(
                    student=request.user,
                    course=course,
                    lesson=lesson,
                    defaults={'completed': True, 'completed_at': timezone.now()},
                )

        return redirect('courses:quiz_result', slug=slug, quiz_id=quiz.id)

    time_limit = quiz.time_limit_minutes
    return render(request, 'courses/quiz_take.html', {
        'course': course,
        'quiz': quiz,
        'questions': questions,
        'time_limit': time_limit,
    })


@login_required
def quiz_result_view(request, slug, quiz_id):
    """Quiz result page showing score and review."""
    course = get_object_or_404(Course, slug=slug)
    quiz = get_object_or_404(Quiz, pk=quiz_id, lesson__course=course)
    attempt = QuizAttempt.objects.filter(user=request.user, quiz=quiz).latest('started_at')
    questions = quiz.questions.order_by('order')

    # Build review data
    review = []
    for question in questions:
        selected_choice_id = None
        is_correct_user = False
        if attempt.answers_json:
            for ans in attempt.answers_json:
                if ans['question_id'] == question.id:
                    selected_choice_id = ans['selected_choice_id']
                    is_correct_user = ans.get('is_correct', False)
                    break

        correct_choice = Choice.objects.filter(question=question, is_correct=True).first()
        review.append({
            'question': question,
            'selected_choice_id': selected_choice_id,
            'is_correct_user': is_correct_user,
            'correct_choice': correct_choice,
        })

    return render(request, 'courses/quiz_result.html', {
        'course': course,
        'quiz': quiz,
        'attempt': attempt,
        'review': review,
    })


@login_required
def quiz_certificate_view(request, slug, quiz_id):
    """Certificate page shown when quiz is passed."""
    course = get_object_or_404(Course, slug=slug)
    quiz = get_object_or_404(Quiz, pk=quiz_id, lesson__course=course)
    attempt = QuizAttempt.objects.filter(user=request.user, quiz=quiz).latest('started_at')

    if not attempt.passed:
        return redirect('courses:quiz_result', slug=slug, quiz_id=quiz.id)

    return render(request, 'courses/quiz_certificate.html', {
        'course': course,
        'quiz': quiz,
        'attempt': attempt,
    })
