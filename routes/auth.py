import secrets
import smtplib

from flask import Blueprint, current_app, flash, g, redirect, render_template, request, session, url_for
from itsdangerous import BadSignature, SignatureExpired
from werkzeug.security import generate_password_hash

from models import User, db
from security import login_required, password_fingerprint, password_reset_serializer, send_password_reset

auth_bp = Blueprint('auth', __name__)


@auth_bp.route('/test-db')
def test_db():
    try:
        db.session.execute(db.text('SELECT 1'))
        return 'Database connection successful!'
    except Exception as exc:
        return f'Database connection failed: {exc}'


@auth_bp.route('/', methods=['GET', 'POST'])
def home():
    if g.user:
        return redirect(url_for('dashboard.admin_dashboard' if g.user.role == 'admin' else 'pos.pos'))
    error = None
    if request.method == 'POST':
        username = request.form.get('username', '').strip().lower()
        user = db.session.scalar(db.select(User).where(User.username == username))
        if user and user.isActive and user.check_password(request.form.get('password', '')):
            session.clear()
            session['user_id'] = user.id
            session['login_startup_token'] = current_app.config['LOGIN_STARTUP_TOKEN']
            session.permanent = True
            return redirect(url_for('dashboard.admin_dashboard' if user.role == 'admin' else 'pos.pos'))
        error = 'Invalid username or password.'
    return render_template('login.html', error=error), 401 if error else 200


@auth_bp.post('/logout')
@login_required()
def logout():
    session.clear()
    return redirect(url_for('auth.home'))


@auth_bp.route('/workspace')
@login_required()
def workspace():
    return redirect(url_for('dashboard.admin_dashboard' if g.user.role == 'admin' else 'pos.pos'))


@auth_bp.route('/forgot-password', methods=['GET', 'POST'])
def forgot_password():
    if request.method == 'POST':
        if not all(current_app.config[key] for key in ('SMTP_HOST', 'SMTP_FROM', 'APP_BASE_URL')):
            return render_template(
                'forgot_password.html',
                error='Password reset email is not configured. Contact an administrator.',
            ), 503
        email = request.form.get('email', '').strip().lower()
        user = db.session.scalar(
            db.select(User).where(db.func.lower(User.email) == email, User.isActive.is_(True))
        )
        if user:
            try:
                send_password_reset(user)
            except (smtplib.SMTPException, OSError):
                # Never log the reset token, message contents, or SMTP credentials.
                current_app.logger.error('Password reset email delivery failed.')
        flash(
            'If an active account matches that email, a password reset link will be sent. '
            'Check your inbox and spam folder.',
            'success',
        )
        return redirect(url_for('auth.forgot_password'))
    return render_template('forgot_password.html')


@auth_bp.route('/reset-password/<token>', methods=['GET', 'POST'])
def reset_password(token):
    user = None
    data = None
    try:
        data = password_reset_serializer().loads(token, max_age=current_app.config['PASSWORD_RESET_MAX_AGE'])
        user = db.session.get(User, data['user_id'])
        if (
            not user
            or not user.isActive
            or data['email'] != user.email
            or not secrets.compare_digest(data['password'], password_fingerprint(user))
        ):
            user = None
    except (BadSignature, SignatureExpired, KeyError, TypeError):
        pass
    if user is None:
        return render_template('reset_password.html', invalid=True), 400

    error = None
    if request.method == 'POST':
        password = request.form.get('password', '')
        if len(password) < 12:
            error = 'Passwords must be at least 12 characters.'
        elif password != request.form.get('confirm_password', ''):
            error = 'Passwords do not match.'
        else:
            # A conditional update prevents two simultaneous uses of the same link.
            result = db.session.execute(
                db.update(User)
                .where(
                    User.id == user.id,
                    User.passwordHash == user.passwordHash,
                    User.isActive.is_(True),
                    User.email == data['email'],
                )
                .values(passwordHash=generate_password_hash(password))
            )
            if result.rowcount != 1:
                db.session.rollback()
                return render_template('reset_password.html', invalid=True), 400
            db.session.commit()
            session.clear()
            flash('Password updated. Sign in with your new password.', 'success')
            return redirect(url_for('auth.home'))
    return render_template('reset_password.html', error=error), 400 if error else 200
