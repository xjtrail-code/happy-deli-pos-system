from functools import wraps
import secrets

from flask import abort, g, redirect, request, session, url_for

from models import db, User


def login_required(role=None, permission=None):
    def decorate(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if g.user is None:
                return redirect(url_for('home'))
            if role is not None and g.user.role != role:
                abort(403)
            if permission and not g.user.has_permission(permission):
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return decorate


def csrf_token():
    if 'csrf_token' not in session:
        session['csrf_token'] = secrets.token_hex(32)
    return session['csrf_token']


def load_user_and_check_csrf():
    g.user = db.session.get(User, session['user_id']) if 'user_id' in session else None
    if g.user and not g.user.isActive:
        session.clear()
        g.user = None
    if request.method == 'POST':
        token = request.form.get('csrf_token', '')
        expected = session.get('csrf_token', '')
        if not expected or not secrets.compare_digest(token, expected):
            abort(400, description='Invalid form token. Reload the page and try again.')
