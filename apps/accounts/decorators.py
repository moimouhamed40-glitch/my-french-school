"""
Custom decorators for role-based access control.
"""

from django.http import HttpResponseForbidden
from django.shortcuts import redirect


def teacher_required(view_func):
    """Decorator that restricts view to authenticated teachers only."""
    def _wrapped_view(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect('accounts:login')
        if not request.user.is_teacher:
            return HttpResponseForbidden('Accès réservé aux enseignants.')
        return view_func(request, *args, **kwargs)
    return _wrapped_view


def student_required(view_func):
    """Decorator that restricts view to authenticated students only."""
    def _wrapped_view(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect('accounts:login')
        if not request.user.is_student:
            return HttpResponseForbidden('Accès réservé aux élèves.')
        return view_func(request, *args, **kwargs)
    return _wrapped_view


def admin_required(view_func):
    """Decorator that restricts view to authenticated admins only."""
    def _wrapped_view(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect('accounts:login')
        if not request.user.is_platform_admin:
            return HttpResponseForbidden('Accès réservé aux administrateurs.')
        return view_func(request, *args, **kwargs)
    return _wrapped_view