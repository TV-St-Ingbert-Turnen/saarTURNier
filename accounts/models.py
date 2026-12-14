from django.contrib.auth.models import AbstractUser


class User(AbstractUser):
    """User account for organizers and judges panels.

    Defined at project start so the user model can be extended later
    without a difficult migration (Django's recommendation).
    """
