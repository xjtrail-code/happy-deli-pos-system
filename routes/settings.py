from datetime import datetime
from pathlib import Path

from flask import Blueprint, current_app, flash, g, redirect, render_template, request, url_for
from sqlalchemy.exc import IntegrityError

from models import BusinessInfo, User, db
from security import login_required

settings_bp = Blueprint('settings', __name__)


@settings_bp.route('/settings')
@login_required('admin')
def settings():
    business_info = db.session.get(BusinessInfo, 1)
    project_dir = Path(__file__).resolve().parent.parent

    project_files = [
        file
        for folder in [project_dir, project_dir / 'routes', project_dir / 'models', project_dir / 'templates', project_dir / 'static']
        if folder.exists()
        for file in folder.rglob('*')
        if file.is_file()
        and file.suffix.lower() in ('.py', '.html', '.css', '.js')
        and not any(part in ('.venv', 'venv', '__pycache__', '.git') for part in file.parts)
    ]

    last_updated = (
        datetime.fromtimestamp(max(file.stat().st_mtime for file in project_files)).strftime('%B %Y')
        if project_files
        else 'Not available'
    )

    return render_template(
        'settings.html',
        business_info=business_info,
        environment='Development' if current_app.debug else 'Production',
        app_version='1.0.0',
        last_updated=last_updated,
    )


@settings_bp.route('/settings/profile', methods=['POST'])
@login_required('admin')
def update_profile():
    user = g.user
    first_name = request.form.get('firstName', '').strip()
    last_name = request.form.get('lastName', '').strip()
    username = request.form.get('username', '').strip().lower()
    email = request.form.get('email', '').strip().lower()

    if not all([first_name, last_name, username, email]):
        flash('All profile fields are required.', 'danger')
        return redirect(url_for('settings.settings'))

    if len(first_name) > 50 or len(last_name) > 50 or len(username) > 50 or len(email) > 100:
        flash('One or more profile fields are too long.', 'danger')
        return redirect(url_for('settings.settings'))

    if '@' not in email or '.' not in email.rsplit('@', 1)[-1]:
        flash('Enter a valid email address.', 'danger')
        return redirect(url_for('settings.settings'))

    if db.session.scalar(db.select(User).where(User.username == username, User.id != user.id)):
        flash('Username is already taken.', 'danger')
        return redirect(url_for('settings.settings'))

    if db.session.scalar(db.select(User).where(User.email == email, User.id != user.id)):
        flash('Email is already in use.', 'danger')
        return redirect(url_for('settings.settings'))

    user.firstName = first_name
    user.lastName = last_name
    user.username = username
    user.email = email

    try:
        db.session.commit()
        flash('Profile updated successfully.', 'success')
    except IntegrityError:
        db.session.rollback()
        flash('Username or email is already in use.', 'danger')

    return redirect(url_for('settings.settings'))


@settings_bp.route('/settings/change-password', methods=['POST'])
@login_required('admin')
def change_password():
    user = g.user
    current_password = request.form.get('currentPassword', '')
    new_password = request.form.get('newPassword', '')
    confirm_password = request.form.get('confirmPassword', '')

    if not user.check_password(current_password):
        flash('Current password is incorrect.', 'danger')
        return redirect(url_for('settings.settings'))
    if len(new_password) < 12:
        flash('New password must be at least 12 characters.', 'danger')
        return redirect(url_for('settings.settings'))
    if len(new_password) > 128:
        flash('New password is too long.', 'danger')
        return redirect(url_for('settings.settings'))
    if new_password != confirm_password:
        flash('New passwords do not match.', 'danger')
        return redirect(url_for('settings.settings'))
    if user.check_password(new_password):
        flash('New password must be different from your current password.', 'danger')
        return redirect(url_for('settings.settings'))

    try:
        user.set_password(new_password)
        db.session.commit()
        flash('Password updated successfully.', 'success')
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Failed to update password')
        flash('Unable to update password.', 'danger')

    return redirect(url_for('settings.settings'))


@settings_bp.route('/settings/business-info', methods=['POST'])
@login_required('admin')
def update_business_info():
    business_info = db.session.get(BusinessInfo, 1)
    store_name = request.form.get('storeName', '').strip()
    address = request.form.get('address', '').strip()
    phone = request.form.get('phone', '').strip()
    email = request.form.get('email', '').strip()

    if not store_name or len(store_name) > 150:
        flash('Enter a valid store name (maximum 150 characters).', 'danger')
        return redirect(url_for('settings.settings'))
    if len(address) > 255 or len(phone) > 30 or len(email) > 100:
        flash('One or more business information fields are too long.', 'danger')
        return redirect(url_for('settings.settings'))
    if email and ('@' not in email or '.' not in email.rsplit('@', 1)[-1]):
        flash('Enter a valid email address.', 'danger')
        return redirect(url_for('settings.settings'))

    if business_info is None:
        business_info = BusinessInfo(id=1)
        db.session.add(business_info)

    business_info.storeName = store_name
    business_info.address = address
    business_info.phone = phone
    business_info.email = email

    try:
        db.session.commit()
        flash('Business information updated successfully.', 'success')
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Failed to update business information')
        flash('Unable to save business information.', 'danger')

    return redirect(url_for('settings.settings'))
