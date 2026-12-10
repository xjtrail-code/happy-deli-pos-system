from email.message import EmailMessage
import hashlib
import secrets
import smtplib
import ssl

from flask import current_app, flash, g, redirect, render_template, request, session, url_for
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from werkzeug.security import generate_password_hash

from models import db, User
from pos_views.security import login_required


def home():
    if g.user:
        return redirect(url_for('admin_dashboard' if g.user.role == 'admin' else 'pos'))
    error = None
    if request.method == 'POST':
        username = request.form.get('username', '').strip().lower()
        user = db.session.scalar(db.select(User).where(User.username == username))
        if user and user.isActive and user.check_password(request.form.get('password', '')):
            session.clear()
            session['user_id'] = user.id
            session.permanent = False   # cookie is deleted when the browser closes
            return redirect(url_for('admin_dashboard' if user.role == 'admin' else 'pos'))
        error = 'Invalid username or password.'
    return render_template('login.html', error=error), 401 if error else 200


@login_required()
def logout():
    session.clear()
    return redirect(url_for('home'))


def password_reset_serializer(app):
    return URLSafeTimedSerializer(app.config['SECRET_KEY'], salt='password-reset')


def protect_password_reset_pages(response):
    if request.endpoint in ('forgot_password', 'reset_password'):
        response.headers['Cache-Control'] = 'no-store'
        response.headers['Referrer-Policy'] = 'no-referrer'
    return response


def password_fingerprint(user):
    return hashlib.sha256(user.passwordHash.encode()).hexdigest()


def send_password_reset(user):
    token = password_reset_serializer(current_app).dumps({
        'user_id': user.id, 'password': password_fingerprint(user), 'email': user.email})
    link = current_app.config['APP_BASE_URL'] + url_for('reset_password', token=token)
    message = EmailMessage()
    message['Subject'] = 'Reset your Happy Deli password'
    message['From'] = current_app.config['SMTP_FROM']
    message['To'] = user.email
    message.set_content('A password reset was requested for your Happy Deli account.\n\n'
                        f'Choose a new password here:\n{link}\n\n'
                        'This link expires in 30 minutes and can only be used once. '
                        'If you did not request this, you can ignore this email.')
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


def forgot_password():
    if request.method == 'POST':
        if not all(current_app.config[key] for key in ('SMTP_HOST', 'SMTP_FROM', 'APP_BASE_URL')):
            return render_template('forgot_password.html', error='Password reset email is not configured. Contact an administrator.'), 503
        email = request.form.get('email', '').strip().lower()
        user = db.session.scalar(db.select(User).where(db.func.lower(User.email) == email, User.isActive.is_(True)))
        if user:
            try:
                send_password_reset(user)
            except (smtplib.SMTPException, OSError):
                # Never log the reset token, message contents, or SMTP credentials.
                current_app.logger.error('Password reset email delivery failed.')
        flash('If an active account matches that email, a password reset link will be sent. Check your inbox and spam folder.', 'success')
        return redirect(url_for('forgot_password'))
    return render_template('forgot_password.html')


def reset_password(token):
    user = None
    try:
        data = password_reset_serializer(current_app).loads(token, max_age=current_app.config['PASSWORD_RESET_MAX_AGE'])
        user = db.session.get(User, data['user_id'])
        if not user or not user.isActive or data['email'] != user.email or not secrets.compare_digest(data['password'], password_fingerprint(user)):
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
            result = db.session.execute(db.update(User).where(
                User.id == user.id, User.passwordHash == user.passwordHash,
                User.isActive.is_(True), User.email == data['email']
            ).values(passwordHash=generate_password_hash(password)))
            if result.rowcount != 1:
                db.session.rollback()
                return render_template('reset_password.html', invalid=True), 400
            db.session.commit()
            session.clear()
            flash('Password updated. Sign in with your new password.', 'success')
            return redirect(url_for('home'))
    return render_template('reset_password.html', error=error), 400 if error else 200


@login_required()
def workspace():
    return redirect(url_for('admin_dashboard' if g.user.role == 'admin' else 'pos'))
