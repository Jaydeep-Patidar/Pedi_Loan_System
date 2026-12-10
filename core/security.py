"""Login throttling and payment-callback authorization."""

from django.core.cache import cache

MAX_ATTEMPTS = 8
WINDOW_SECONDS = 10 * 60
LOCK_SECONDS = 15 * 60


def _identity(request, username):
    ip = request.META.get('REMOTE_ADDR', '') or 'unknown'
    name = (username or '').strip().lower()
    return f'{ip}:{name}'


def login_locked(request, username):
    return cache.get(f'auth-lock:{_identity(request, username)}') is not None


def note_login_failure(request, username):
    ident = _identity(request, username)
    fail_key = f'auth-fail:{ident}'
    count = cache.get(fail_key, 0) + 1
    cache.set(fail_key, count, WINDOW_SECONDS)
    if count >= MAX_ATTEMPTS:
        cache.set(f'auth-lock:{ident}', True, LOCK_SECONDS)


def note_login_success(request, username):
    ident = _identity(request, username)
    cache.delete(f'auth-fail:{ident}')
    cache.delete(f'auth-lock:{ident}')


def user_may_confirm_member_record(user, member_id):
    """Confirm a captured payment for this member.

    Members may confirm only their own records. Superusers and admin profiles
    may confirm a signature-verified capture. A session with no profile may not.
    """
    if getattr(user, 'is_superuser', False):
        return True
    profile = getattr(user, 'member_profile', None)
    if profile is None:
        return False
    if profile.role == 'admin':
        return True
    return profile.id == member_id
