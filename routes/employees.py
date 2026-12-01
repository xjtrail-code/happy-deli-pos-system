from flask import Blueprint, flash, g, redirect, render_template, request, url_for
from sqlalchemy.exc import IntegrityError

from models import InventoryAdjustment, PERMISSIONS, PurchaseReceipt, Transaction, User, UserPermission, db
from security import login_required

employees_bp = Blueprint('employees', __name__)


def _apply_employee_form(employee, action):
    """Validate form inputs and apply updates to an employee model instance."""
    username = request.form.get('username', '').strip().lower()
    email = request.form.get('email', '').strip().lower()
    first_name = request.form.get('first_name', '').strip()
    last_name = request.form.get('last_name', '').strip()
    role = request.form.get('role', '')
    active = request.form.get('is_active') == 'on'
    selected = set(request.form.getlist('permissions')) if role != 'admin' else set()
    password = request.form.get('password', '')

    if not username or len(username) > 50 or any(c.isspace() for c in username):
        raise ValueError('Username must contain 1–50 characters with no spaces.')
    if not email or len(email) > 100 or '@' not in email:
        raise ValueError('Enter an email address of at most 100 characters.')
    if not first_name or not last_name or len(first_name) > 50 or len(last_name) > 50:
        raise ValueError('First and last names are required (50 characters maximum each).')
    if role not in ('admin', 'cashier') or not selected.issubset(PERMISSIONS):
        raise ValueError('Select a valid role and permissions.')
    if (action == 'create' or password) and len(password) < 12:
        raise ValueError('Passwords must be at least 12 characters.')
    if password != request.form.get('confirm_password', ''):
        raise ValueError('Passwords do not match.')
    if employee.id == g.user.id and (role != 'admin' or not active):
        raise ValueError('You cannot deactivate or remove your own administrator access.')

    duplicate = db.session.scalar(
        db.select(User).where(
            db.or_(db.func.lower(User.username) == username, db.func.lower(User.email) == email),
            User.id != employee.id if employee.id else db.true(),
        )
    )
    if duplicate:
        raise ValueError('That username or email address is already in use.')

    employee.username, employee.email = username, email
    employee.firstName, employee.lastName = first_name, last_name
    employee.role, employee.isActive = role, active
    if password:
        employee.set_password(password)

    if role == 'admin':
        employee.permissions.clear()
    else:
        employee.permissions[:] = [entry for entry in employee.permissions if entry.permission != 'pos']
        overrides = {entry.permission: entry for entry in employee.permissions}
        for permission in PERMISSIONS:
            if permission == 'pos':
                continue
            if permission in overrides:
                overrides[permission].allowed = permission in selected
            else:
                employee.permissions.append(UserPermission(permission=permission, allowed=permission in selected))


@employees_bp.route('/employee-management', methods=['GET', 'POST'])
@login_required('admin')
def employee_management():
    error = None
    if request.method == 'POST':
        try:
            action = request.form.get('action')
            if action not in ('create', 'update'):
                raise ValueError('Invalid employee action.')
            employee = (
                User()
                if action == 'create'
                else db.get_or_404(User, request.form.get('employee_id', type=int))
            )
            _apply_employee_form(employee, action)
            db.session.add(employee)
            db.session.commit()
            flash('Employee created.' if action == 'create' else 'Employee updated.', 'success')
            return redirect(url_for('employees.employee_management'))
        except ValueError as exc:
            db.session.rollback()
            error = str(exc)
        except IntegrityError:
            db.session.rollback()
            error = 'That username or email address is already in use.'

    employees = db.session.scalars(db.select(User).order_by(User.username)).all()
    return render_template(
        'employee_management.html',
        employees=employees,
        permissions=PERMISSIONS,
        error=error,
    ), 400 if error else 200


@employees_bp.post('/employees/<int:employee_id>/delete')
@login_required('admin')
def delete_employee(employee_id):
    employee = db.get_or_404(User, employee_id)
    if employee.id == g.user.id:
        flash('You cannot delete your own account.', 'danger')
        return redirect(url_for('employees.employee_management'))

    has_history = any(
        db.session.scalar(db.select(db.exists().where(column == employee.id)))
        for column in (Transaction.userId, InventoryAdjustment.userId, PurchaseReceipt.user_id)
    )
    if has_history:
        flash(
            'This user has sales, inventory adjustments, or supplier receipts. '
            'Deactivate the account instead to preserve those records.',
            'danger',
        )
        return redirect(url_for('employees.employee_management'))

    try:
        db.session.delete(employee)
        db.session.commit()
        flash('User deleted.', 'success')
    except IntegrityError:
        db.session.rollback()
        flash('This user has linked records and cannot be deleted. Deactivate the account instead.', 'danger')
    return redirect(url_for('employees.employee_management'))
