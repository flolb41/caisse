from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied

from .models import CustomUser


MANAGEMENT_ROLES = (
    CustomUser.ADMINISTRATOR,
    CustomUser.RESPONSIBLE,
)
FINANCE_ROLES = (*MANAGEMENT_ROLES, CustomUser.TREASURER)
ALL_ROLES = tuple(role for role, _label in CustomUser.ROLE_CHOICES)


def has_role(user, allowed_roles):
    return user.is_superuser or getattr(user, 'role', None) in allowed_roles


def role_required(allowed_roles):
    def decorator(view_func):
        @wraps(view_func)
        @login_required
        def wrapped_view(request, *args, **kwargs):
            if not has_role(request.user, allowed_roles):
                raise PermissionDenied
            return view_func(request, *args, **kwargs)

        return wrapped_view

    return decorator


def role_required_for_write(write_roles):
    def decorator(view_func):
        @wraps(view_func)
        @login_required
        def wrapped_view(request, *args, **kwargs):
            if request.method not in ('GET', 'HEAD', 'OPTIONS') and not has_role(
                request.user,
                write_roles,
            ):
                raise PermissionDenied
            return view_func(request, *args, **kwargs)

        return wrapped_view

    return decorator
