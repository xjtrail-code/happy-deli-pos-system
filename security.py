from email.message import EmailMessage
from functools import wraps
import hashlib
import secrets
import smtplib
import ssl

from flask import abort, current_app, g, redirect, request, session, url_for
from itsdangerous import URLSafeTimedSerializer

from models import User, db


def login_required(role=None, permission=None):
    """Require an authenticated active user, plus optional role or permission."""
    def decorate(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if g.user is None:
                return redirect(url_for('auth.home'))
            if role is not None and g.user.role != role:
                abort(403)
            if permission and not g.user.has_permission(permission):
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return decorate


def csrf_token():
    """Return the per-session CSRF token, creating one on first access."""
    if 'csrf_token' not in session:
        session['csrf_token'] = secrets.token_hex(32)
    return session['csrf_token']


def password_reset_serializer():
    """Return a timed serializer bound to the app's secret key for password resets."""
    return URLSafeTimedSerializer(current_app.config['SECRET_KEY'], salt='password-reset')


def password_fingerprint(user):
    """Fingerprint the user's current password hash to invalidate tokens once used."""
    return hashlib.sha256(user.passwordHash.encode()).hexdigest()


def send_password_reset(user):
    """Send a single-use password reset link to the user's email address."""
    token = password_reset_serializer().dumps({
        'user_id': user.id,
        'password': password_fingerprint(user),
        'email': user.email,
    })
    link = current_app.config['APP_BASE_URL'] + url_for('auth.reset_password', token=token)
    message = EmailMessage()
    message['Subject'] = 'Reset your Happy Deli password'
    message['From'] = current_app.config['SMTP_FROM']
    message['To'] = user.email
    message.set_content(
        'A password reset was requested for your Happy Deli account.\n\n'
        f'Choose a new password here:\n{link}\n\n'
        'This link expires in 30 minutes and can only be used once. '
        'If you did not request this, you can ignore this email.'
    )
    smtp_class = smtplib.SMTP_SSL if current_app.config['SMTP_SSL'] else smtplib.SMTP
    options = {'timeout': 15}
    if current_app.config['SMTP_SSL']:
        options['context'] = ssl.create_default_context()
    with smtp_class(current_app.config['SMTP_HOST'], current_app.config['SMTP_PORT'], **options) as smtp:
        if not current_app.config['SMTP_SSL']:
            smtp.starttls(context=ssl.create_default_context())
        if current_app.config['SMTP_USERNAME']:
            smtp.login(current_app.config['SMTP_USERNAME'], current_app.config['SMTP_PASSWORD'])
        smtp.send_message(message)


def register_security(app):
    """Register session loading, CSRF protection, and reset-page security headers."""
    app.jinja_env.globals['csrf_token'] = csrf_token

    @app.before_request
    def load_user_and_check_csrf():
        if 'user_id' in session and session.get('login_startup_token') != current_app.config['LOGIN_STARTUP_TOKEN']:
            session.clear()
        g.user = db.session.get(User, session['user_id']) if 'user_id' in session else None
        if g.user and not g.user.isActive:
            session.clear()
            g.user = None
        if request.method == 'POST':
            token = request.form.get('csrf_token', '')
            expected = session.get('csrf_token', '')
            if not expected or not secrets.compare_digest(token, expected):
                abort(400, description='Invalid form token. Reload the page and try again.')

    @app.after_request
    def protect_password_reset_pages(response):
        if request.endpoint in ('auth.forgot_password', 'auth.reset_password'):
            response.headers['Cache-Control'] = 'no-store'
            response.headers['Referrer-Policy'] = 'no-referrer'
        return response
