"""Auth domain: accounts, sign in and sign out, and the user's profile (FR-01 to FR-03).

Views: templates/auth/.
"""
from .auth_controller import auth_bp
from .profile_controller import profile_bp

BLUEPRINTS = (auth_bp, profile_bp)
