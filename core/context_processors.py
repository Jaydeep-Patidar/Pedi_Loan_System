def navigation(request):
    """Role used by the sidebar. Missing profiles do not raise in templates."""
    role = None
    user = getattr(request, 'user', None)
    if user is not None and user.is_authenticated:
        profile = getattr(user, 'member_profile', None)
        if profile is not None:
            role = profile.role
        elif user.is_superuser:
            role = 'admin'
    return {'nav_role': role}
