from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Custom user with a warehouse role.

    Defined in the first migration so AUTH_USER_MODEL is satisfied from the
    very first migrate on a fresh database.
    """

    class Role(models.TextChoices):
        ADMIN = "ADMIN", "Admin"
        AUDITOR = "AUDITOR", "Auditor"
        TECHNICIAN = "TECHNICIAN", "Technician"

    role = models.CharField(max_length=20, choices=Role.choices, default=Role.TECHNICIAN)

    @property
    def is_admin(self) -> bool:
        return self.role == self.Role.ADMIN

    @property
    def is_auditor(self) -> bool:
        return self.role == self.Role.AUDITOR

    @property
    def is_technician(self) -> bool:
        return self.role == self.Role.TECHNICIAN

    def __str__(self) -> str:
        return f"{self.username} ({self.role})"
