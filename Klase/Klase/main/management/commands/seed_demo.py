import os

from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand, CommandError

from main.models import Course, Instructor


class Command(BaseCommand):
    help = "Create a starter instructor and course. Password comes from KLASE_SEED_PASSWORD, never the repo."

    def handle(self, *args, **opts):
        password = os.environ.get("KLASE_SEED_PASSWORD")
        if not password:
            raise CommandError("Set KLASE_SEED_PASSWORD first.")
        email = os.environ.get("KLASE_SEED_EMAIL", "instructor@klase.example")
        inst, _ = Instructor.objects.get_or_create(
            email=email, defaults={"name": "Klase Instructor", "password": make_password(password)})
        Course.objects.get_or_create(
            code=101, defaults={"title": "KLASE101", "description": "Welcome course", "Instructor": inst,
                                "studentKey": 1234, "InstructorKey": 4321})
        self.stdout.write(f"Instructor {email} ready; sample course KLASE101 (student key 1234).")
