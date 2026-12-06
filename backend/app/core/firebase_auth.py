"""Firebase Admin SDK integration for authentication."""
import os
# gRPC's default DNS resolver hangs forever on some macOS/Python 3.14 setups, which
# froze every Firestore call. Must be set before grpc is first imported.
os.environ.setdefault("GRPC_DNS_RESOLVER", "native")

import logging
import os
import json
from typing import Optional
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
import firebase_admin
from firebase_admin import credentials, auth as firebase_auth, firestore
from app.core.config import settings

logger = logging.getLogger(__name__)

# Initialize Firebase Admin SDK
try:
    # Try to load from environment variables first
    if os.getenv("FIREBASE_PROJECT_ID"):
        logger.info("Loading Firebase credentials from environment variables")
        
        # Get private key and handle newlines
        private_key = os.getenv("FIREBASE_PRIVATE_KEY", "")
        # Handle both literal \n and actual newlines
        if "\\n" in private_key:
            private_key = private_key.replace("\\n", "\n")
        
        # Validate critical fields
        project_id = os.getenv("FIREBASE_PROJECT_ID")
        client_email = os.getenv("FIREBASE_CLIENT_EMAIL")
        
        if not project_id or not client_email or not private_key:
            raise ValueError(
                f"Missing critical Firebase env vars - "
                f"project_id: {bool(project_id)}, "
                f"client_email: {bool(client_email)}, "
                f"private_key: {bool(private_key)}"
            )
        
        # Build service account dict from environment variables
        service_account_info = {
            "type": "service_account",
            "project_id": project_id,
            "private_key_id": os.getenv("FIREBASE_PRIVATE_KEY_ID"),
            "private_key": private_key,
            "client_email": client_email,
            "client_id": os.getenv("FIREBASE_CLIENT_ID"),
            "auth_uri": os.getenv("FIREBASE_AUTH_URI", "https://accounts.google.com/o/oauth2/auth"),
            "token_uri": os.getenv("FIREBASE_TOKEN_URI", "https://oauth2.googleapis.com/token"),
            "auth_provider_x509_cert_url": os.getenv("FIREBASE_AUTH_PROVIDER_CERT_URL", 
                                                      "https://www.googleapis.com/oauth2/v1/certs"),
            "client_x509_cert_url": os.getenv("FIREBASE_CLIENT_CERT_URL"),
        }
        
        logger.info(f"Firebase env vars loaded - Project: {project_id}, Email: {client_email}")
        cred = credentials.Certificate(service_account_info)
    else:
        # Fallback to credentials file - look relative to this file's directory
        cred_path = os.path.join(os.path.dirname(__file__), "..", "..", "firebase-credentials.json")
        cred_path = os.path.abspath(cred_path)
        logger.info(f"Loading Firebase credentials from file: {cred_path}")
        cred = credentials.Certificate(cred_path)
    
    firebase_admin.initialize_app(cred)
    db = firestore.client()
    logger.info("✅ Firebase Admin SDK initialized successfully")
except Exception as e:
    logger.error(f"❌ Failed to initialize Firebase Admin SDK: {e}")
    logger.error(f"Error type: {type(e).__name__}")
    logger.error(f"Error details: {str(e)}")
    
    # Debug: Check which env vars are set
    firebase_vars = [
        "FIREBASE_PROJECT_ID",
        "FIREBASE_PRIVATE_KEY_ID", 
        "FIREBASE_PRIVATE_KEY",
        "FIREBASE_CLIENT_EMAIL",
        "FIREBASE_CLIENT_ID",
        "FIREBASE_AUTH_URI",
        "FIREBASE_TOKEN_URI",
        "FIREBASE_AUTH_PROVIDER_CERT_URL",
        "FIREBASE_CLIENT_CERT_URL"
    ]
    
    logger.info("Firebase environment variables status:")
    for var in firebase_vars:
        value = os.getenv(var)
        if value:
            if "PRIVATE_KEY" in var:
                logger.info(f"  {var}: SET (length: {len(value)})")
            else:
                logger.info(f"  {var}: {value[:50]}..." if len(value) > 50 else f"  {var}: {value}")
        else:
            logger.error(f"  {var}: NOT SET ❌")
    
    logger.warning("⚠️  Backend will not be able to verify Firebase tokens")
    db = None

security = HTTPBearer()


class FirebaseUser:
    """User object from Firebase token claims."""
    def __init__(self, uid: str, email: str, role: str, full_name: Optional[str] = None):
        self.id = uid
        self.uid = uid
        self.email = email
        self.role = role
        self.full_name = full_name or email.split("@")[0]
        self.is_active = True


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security)
) -> FirebaseUser:
    """
    Verify Firebase ID token and return user information.
    Raises HTTPException if token is invalid.
    """
    token = credentials.credentials
    
    try:
        # Verify the Firebase ID token
        decoded_token = firebase_auth.verify_id_token(token)
        uid = decoded_token["uid"]
        email = decoded_token.get("email", "")
        
        # Get user role from Firestore
        if db:
            try:
                user_ref = db.collection("users").document(uid)
                user_doc = user_ref.get()
                
                if user_doc.exists:
                    user_data = user_doc.to_dict()
                    role = user_data.get("role", "farmer")
                    full_name = user_data.get("full_name")
                else:
                    # Default role for new users
                    role = "farmer"
                    full_name = None
            except Exception as e:
                logger.warning(f"Failed to fetch user from Firestore: {e}")
                role = "farmer"
                full_name = None
        else:
            role = "farmer"
            full_name = None
        
        return FirebaseUser(
            uid=uid,
            email=email,
            role=role,
            full_name=full_name
        )
        
    except firebase_auth.InvalidIdTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token"
        )
    except firebase_auth.ExpiredIdTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token has expired"
        )
    except Exception as e:
        logger.error(f"Token verification error: {e}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials"
        )


def get_firestore_db():
    """Get Firestore database client."""
    if db is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Firebase Firestore is not available"
        )
    return db
