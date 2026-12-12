from django.db import models


class FailedLogin(models.Model):
    """One failed login attempt. Stored in the database because the app runs on serverless workers that share no memory."""
    key = models.CharField(max_length=255, db_index=True)
    created = models.DateTimeField(db_index=True)
