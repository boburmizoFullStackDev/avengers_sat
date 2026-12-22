from django.contrib.auth.backends import ModelBackend
from django.contrib.auth.models import User
from django.db.models import Q


class EmailOrUsernameBackend(ModelBackend):
    """Students log in with their Gmail. Staff accounts made with createsuperuser can still use a username."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        login = (username or kwargs.get(User.USERNAME_FIELD) or '').strip()
        if not login or password is None:
            return None
        user = (User.objects.filter(Q(email__iexact=login) | Q(username=login)).order_by('id').first())
        if user is None:
            User().set_password(password)  # same work as a real check, so timing doesn't reveal accounts
            return None
        if user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None
