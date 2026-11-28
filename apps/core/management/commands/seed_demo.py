"""Create demo accounts for local demonstrations.

Credentials are read from the environment (.env) so they are never hardcoded:
    DEMO_FARMER_EMAIL, DEMO_FARMER_PASSWORD, DEMO_ADMIN_EMAIL, DEMO_ADMIN_PASSWORD

Usage:  python manage.py seed_demo
"""
import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Create a demo farmer (with profile + soil record) and a demo admin from .env credentials."

    def handle(self, *args, **opts):
        User = get_user_model()
        made = 0
        for prefix, staff, name in [("DEMO_FARMER", False, "Demo Farmer"), ("DEMO_ADMIN", True, "Demo Admin")]:
            email, pw = os.environ.get(f"{prefix}_EMAIL"), os.environ.get(f"{prefix}_PASSWORD")
            if not email or not pw:
                self.stdout.write(f"{prefix}_EMAIL / {prefix}_PASSWORD not set - skipping")
                continue
            if User.objects.filter(email=email.lower()).exists():
                self.stdout.write(f"{email} already exists")
                continue
            if len(pw) < 8:
                raise CommandError(f"{prefix}_PASSWORD must be at least 8 characters")
            if staff:
                u = User.objects.create_superuser(email=email, password=pw, full_name=name)
            else:
                u = User.objects.create_user(email=email, password=pw, full_name=name)
                p = u.profile
                p.location_name, p.latitude, p.longitude = "Raipur, Chhattisgarh", 21.2514, 81.6296
                p.land_area_acres, p.preferred_crops, p.soil_type = 3, "Paddy, Tomato, Wheat", "black"
                p.save()
                from apps.farmers.models import SoilRecord

                SoilRecord.objects.create(user=u, label="Main field", nitrogen=230, phosphorus=14, potassium=310, ph=7.6,
                                          organic_carbon=0.48, soil_type="black")
            made += 1
            self.stdout.write(self.style.SUCCESS(f"Created {'admin' if staff else 'farmer'} {email}"))
        self.stdout.write(f"{made} account(s) created.")
