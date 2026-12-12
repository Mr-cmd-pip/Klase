from django.db import models


class FailedLogin(models.Model):
    """One failed login attempt. Stored in the database because the app runs on serverless workers that share no memory."""
    key = models.CharField(max_length=255, db_index=True)
    created = models.DateTimeField(db_index=True)


class AdminLoginEvent(models.Model):
    """Audit trail for the admin sign-in page. Never stores a password."""
    SUCCESS, FAILED, NOT_ADMIN, LOCKED = 'success', 'failed', 'not_admin', 'locked'
    OUTCOMES = [(SUCCESS, 'Signed in'), (FAILED, 'Wrong username or password'),
                (NOT_ADMIN, 'Correct login, not an admin'), (LOCKED, 'Blocked: too many attempts')]
    created = models.DateTimeField(db_index=True)
    username = models.CharField(max_length=150)  # as typed
    ip = models.CharField(max_length=45, blank=True)
    user_agent = models.CharField(max_length=200, blank=True)
    outcome = models.CharField(max_length=10, choices=OUTCOMES)

    class Meta:
        ordering = ['-created']
