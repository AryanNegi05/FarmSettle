"""
Seed demo accounts in Firebase Auth + Firestore.
Run from the backend/ directory:
    python scripts/seed_demo_accounts.py

If a user already exists, their password and Firestore role are updated.
"""

import os
import sys

# Allow running from either backend/ or backend/scripts/
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import firebase_admin
from firebase_admin import auth, credentials, firestore

CREDENTIALS_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "firebase-credentials.json",
)

DEMO_ACCOUNTS = [
    {"email": "admin@paratrust.dev",   "password": "Admin@1234",   "full_name": "Demo Admin",   "role": "admin"},
    {"email": "auditor@paratrust.dev", "password": "Auditor@1234", "full_name": "Demo Auditor", "role": "auditor"},
    {"email": "insurer@paratrust.dev", "password": "Insurer@1234", "full_name": "Demo Insurer", "role": "insurer"},
    {"email": "farmer@paratrust.dev",  "password": "Farmer@1234",  "full_name": "Demo Farmer",  "role": "farmer"},
]


def main():
    if not firebase_admin._apps:
        cred = credentials.Certificate(CREDENTIALS_PATH)
        firebase_admin.initialize_app(cred)

    db = firestore.client()

    for account in DEMO_ACCOUNTS:
        email = account["email"]
        password = account["password"]
        role = account["role"]
        full_name = account["full_name"]

        # --- Firebase Auth ---
        try:
            user = auth.get_user_by_email(email)
            # User exists — update password
            auth.update_user(user.uid, password=password, display_name=full_name)
            uid = user.uid
            print(f"[updated]  {email}  (uid={uid})")
        except auth.UserNotFoundError:
            # Create fresh
            user = auth.create_user(
                email=email,
                password=password,
                display_name=full_name,
                email_verified=True,
            )
            uid = user.uid
            print(f"[created]  {email}  (uid={uid})")

        # --- Firestore users/{uid} ---
        db.collection("users").document(uid).set({
            "uid": uid,
            "email": email,
            "full_name": full_name,
            "role": role,
            "is_active": True,
        }, merge=True)
        print(f"           Firestore role={role}  ✓")

    print("\nDone. Credentials:")
    print("-" * 44)
    for a in DEMO_ACCOUNTS:
        print(f"  {a['role']:<10}  {a['email']}  /  {a['password']}")
    print("-" * 44)


if __name__ == "__main__":
    main()
