import os
from dotenv import load_dotenv
from urllib.parse import quote_plus
from werkzeug.middleware.proxy_fix import ProxyFix
import secrets
import hashlib
import smtplib
import ssl
from email.message import EmailMessage
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from pathlib import Path
import threading
from datetime import datetime
from decimal import Decimal, InvalidOperation   

from models import db, PERMISSIONS, UserPermission, PurchaseReceipt, PurchaseReceiptItem, BusinessInfo
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import contains_eager, joinedload, selectinload
from models import (User, Category, Product, Transaction, TransactionItem, 
                    Inventory, Supplier, SupplierProduct, InventoryAdjustment, 
                    DemandForecast, LowStockAlert, ReorderRecommendation)
from datetime import date, timedelta
from functools import wraps

import click
import pandas as pd
from flask import Flask, Response, abort, flash, g, redirect, render_template, request, session, url_for
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import check_password_hash, generate_password_hash

load_dotenv()

app = Flask(__name__)
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
def get_database_uri() -> str:
    instance_conn = os.environ.get("INSTANCE_CONNECTION_NAME")
    if instance_conn:
        db_user = os.environ["DB_USER"]
        db_pass = quote_plus(os.environ["DB_PASS"])
        db_name = os.environ["DB_NAME"]
        socket_dir = os.environ.get("DB_SOCKET_DIR", "/cloudsql")
        return (
            f"postgresql+psycopg://{db_user}:{db_pass}@/{db_name}"
            f"?host={socket_dir}/{instance_conn}&options=-c%20search_path%3Djunco"
        )

    return os.environ["DATABASE_URL"]
app.config.update(
    SECRET_KEY=os.environ.get('SECRET_KEY'),
    SQLALCHEMY_DATABASE_URI=get_database_uri(),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE='Lax',
    SESSION_COOKIE_SECURE=os.environ.get('SESSION_COOKIE_SECURE') == '1',
    PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
    SMTP_HOST=os.environ.get('SMTP_HOST', ''),
    SMTP_PORT=int(os.environ.get('SMTP_PORT', '587')),
    SMTP_USERNAME=os.environ.get('SMTP_USERNAME', ''),
    SMTP_PASSWORD=os.environ.get('SMTP_PASSWORD', ''),
    SMTP_FROM=os.environ.get('SMTP_FROM', ''),
    SMTP_SSL=os.environ.get('SMTP_SSL') == '1',
    APP_BASE_URL=os.environ.get('APP_BASE_URL', '').rstrip('/'),
    PASSWORD_RESET_MAX_AGE=1800,
)
app.config['MAX_CONTENT_LENGTH'] = 5 * 1024 * 1024   # 5 MB cap for CSV uploads

if not app.config['SECRET_KEY']:
    os.makedirs(app.instance_path, exist_ok=True)
    key_path = os.path.join(app.instance_path, 'secret_key')
    try:
        with open(key_path, 'x', encoding='utf-8') as key_file:
            key_file.write(secrets.token_hex(32))
    except FileExistsError:
        pass
    with open(key_path, encoding='utf-8') as key_file:
        app.config['SECRET_KEY'] = key_file.read().strip()

#db = SQLAlchemy(app)
db.init_app(app)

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


app.jinja_env.globals['csrf_token'] = csrf_token


@app.before_request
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


@app.route('/', methods=['GET', 'POST'])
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


@app.post('/logout')
@login_required()
def logout():
    session.clear()
    return redirect(url_for('home'))


@app.route('/admin-dashboard')
@login_required('admin')
def admin_dashboard():
    from datetime import datetime, date, timedelta

    today = date.today()
    period = request.args.get('period', '7')

    # Selected date range
    if period == 'today':
        start_date = today
        end_date = today
    elif period == '30':
        start_date = today - timedelta(days=29)
        end_date = today
    elif period == 'month':
        start_date = today.replace(day=1)
        end_date = today
    elif period == 'custom':
        try:
            start_date = date.fromisoformat(request.args['start_date'])
            end_date = date.fromisoformat(request.args['end_date'])
            if start_date > end_date or end_date > today:
                raise ValueError
        except (ValueError, KeyError):
            period = '7'
            start_date = today - timedelta(days=6)
            end_date = today
    else:
        period = '7'
        start_date = today - timedelta(days=6)
        end_date = today

    start_of_day = datetime.combine(start_date, datetime.min.time())
    end_of_day = datetime.combine(
        end_date + timedelta(days=1), datetime.min.time()
    )

    # Completed transactions for selected period
    recent_transactions = db.session.scalars(
        db.select(Transaction)
        .where(Transaction.status == 'completed')
        .where(Transaction.transactionDate >= start_of_day)
        .where(Transaction.transactionDate < end_of_day)
        .order_by(Transaction.transactionDate.asc())
    ).all()

    # Sales and transactions for selected period
    todays_transactions_list = recent_transactions

    todays_sales = round(
        float(sum(t.totalAmount for t in todays_transactions_list)), 2
    )

    todays_transactions = len(todays_transactions_list)

    # Compare sales with the previous equivalent period
    period_days = (end_date - start_date).days + 1

    previous_end = start_date - timedelta(days=1)
    previous_start = previous_end - timedelta(days=period_days - 1)

    previous_sales = db.session.scalar(
        db.select(db.func.sum(Transaction.totalAmount))
        .where(Transaction.status == 'completed')
        .where(
            Transaction.transactionDate >= datetime.combine(
                previous_start, datetime.min.time()
            )
        )
        .where(
            Transaction.transactionDate < datetime.combine(
                start_date, datetime.min.time()
            )
        )
    ) or Decimal('0.00')

    if previous_sales > 0:
        sales_change = (
            (Decimal(str(todays_sales)) - previous_sales)
            / previous_sales * Decimal('100')
        )
        sales_change = round(float(sales_change), 1)
    else:
        sales_change = None


    # Calculate gross profit margin for selected date range
    total_revenue = Decimal('0.00')
    total_cost = Decimal('0.00')

    for transaction in recent_transactions:
        for item in transaction.items:
            quantity = int(item.quantity or 0)

            total_revenue += item.lineTotal or Decimal('0.00')

            total_cost += (
                (item.unitCost or Decimal('0.00')) * quantity
            )

    if total_revenue > 0:
        profit_margin = float(
            (total_revenue - total_cost)
            / total_revenue * Decimal('100')
        )
    else:
        profit_margin = None

    # Sales chart
    sales_labels = []
    sales_data = []

    current_day = start_date
    while current_day <= end_date:
        daily_total = sum(
            t.totalAmount for t in recent_transactions
            if t.transactionDate.date() == current_day
        )

        sales_labels.append(current_day.strftime('%m/%d'))
        sales_data.append(round(float(daily_total), 2))
        current_day += timedelta(days=1)

    # Cash vs Card breakdown
    cash_sales = round(
        float(sum(
            t.totalAmount for t in recent_transactions
            if t.paymentMethod == 'cash'
        )), 2
    )

    card_sales = round(
        float(sum(
            t.totalAmount for t in recent_transactions
            if t.paymentMethod in ('credit', 'debit')
        )), 2
    )

    
    # Inventory alerts
    low_stock_alerts = db.session.scalar(
        db.select(db.func.count(Inventory.id))
        .where(Inventory.quantityOnHand <= Inventory.reorderThreshold)
    ) or 0

    # Five low-stock products needing attention
    low_stock_products = db.session.scalars(
        db.select(Inventory)
        .join(Inventory.product)
        .where(Inventory.quantityOnHand <= Inventory.reorderThreshold)
        .order_by(
            Inventory.quantityOnHand.asc(),
            Inventory.productId.asc()
        )
        .limit(5)
    ).all()

    # Five most recent completed transactions
    latest_transactions = sorted(
        recent_transactions,
        key=lambda transaction: transaction.transactionDate,
        reverse=True
    )[:5]

    return render_template(
        'admin_dashboard.html',
        todays_sales=todays_sales,
        todays_transactions=todays_transactions,
        low_stock_alerts=low_stock_alerts,
        profit_margin=profit_margin,
        sales_labels=sales_labels,
        sales_data=sales_data,
        cash_sales=cash_sales,
        card_sales=card_sales,
        period=period,
        start_date=start_date.isoformat(),
        end_date=end_date.isoformat(),
        low_stock_products=low_stock_products,
        latest_transactions=latest_transactions,
        sales_change=sales_change
    )


@app.route('/pos')
@login_required(permission='pos')
def pos():
    return render_template('pos.html')


def password_reset_serializer():
    return URLSafeTimedSerializer(app.config['SECRET_KEY'], salt='password-reset')


@app.after_request
def protect_password_reset_pages(response):
    if request.endpoint in ('forgot_password', 'reset_password'):
        response.headers['Cache-Control'] = 'no-store'
        response.headers['Referrer-Policy'] = 'no-referrer'
    return response


def password_fingerprint(user):
    return hashlib.sha256(user.passwordHash.encode()).hexdigest()


def send_password_reset(user):
    token = password_reset_serializer().dumps({
        'user_id': user.id, 'password': password_fingerprint(user), 'email': user.email})
    link = app.config['APP_BASE_URL'] + url_for('reset_password', token=token)
    message = EmailMessage()
    message['Subject'] = 'Reset your Happy Deli password'
    message['From'] = app.config['SMTP_FROM']
    message['To'] = user.email
    message.set_content('A password reset was requested for your Happy Deli account.\n\n'
                        f'Choose a new password here:\n{link}\n\n'
                        'This link expires in 30 minutes and can only be used once. '
                        'If you did not request this, you can ignore this email.')
    smtp_class = smtplib.SMTP_SSL if app.config['SMTP_SSL'] else smtplib.SMTP
    options = {'timeout': 15}
    if app.config['SMTP_SSL']:
        options['context'] = ssl.create_default_context()
    with smtp_class(app.config['SMTP_HOST'], app.config['SMTP_PORT'], **options) as smtp:
        if not app.config['SMTP_SSL']:
            smtp.starttls(context=ssl.create_default_context())
        if app.config['SMTP_USERNAME']:
            smtp.login(app.config['SMTP_USERNAME'], app.config['SMTP_PASSWORD'])
        smtp.send_message(message)


@app.route('/forgot-password', methods=['GET', 'POST'])
def forgot_password():
    if request.method == 'POST':
        if not all(app.config[key] for key in ('SMTP_HOST', 'SMTP_FROM', 'APP_BASE_URL')):
            return render_template('forgot_password.html', error='Password reset email is not configured. Contact an administrator.'), 503
        email = request.form.get('email', '').strip().lower()
        user = db.session.scalar(db.select(User).where(db.func.lower(User.email) == email, User.isActive.is_(True)))
        if user:
            try:
                send_password_reset(user)
            except (smtplib.SMTPException, OSError):
                # Never log the reset token, message contents, or SMTP credentials.
                app.logger.error('Password reset email delivery failed.')
        flash('If an active account matches that email, a password reset link will be sent. Check your inbox and spam folder.', 'success')
        return redirect(url_for('forgot_password'))
    return render_template('forgot_password.html')

# ---------------------------------------------------------------------------
# LOW-STOCK / OUT-OF-STOCK ALERTS
# ---------------------------------------------------------------------------
def send_email(recipients, subject, body):
    message = EmailMessage()
    message['Subject'] = subject
    message['From'] = app.config['SMTP_FROM']
    message['To'] = ', '.join(recipients)
    message.set_content(body)
    smtp_class = smtplib.SMTP_SSL if app.config['SMTP_SSL'] else smtplib.SMTP
    options = {'timeout': 15}
    if app.config['SMTP_SSL']:
        options['context'] = ssl.create_default_context()
    with smtp_class(app.config['SMTP_HOST'], app.config['SMTP_PORT'], **options) as smtp:
        if not app.config['SMTP_SSL']:
            smtp.starttls(context=ssl.create_default_context())
        if app.config['SMTP_USERNAME']:
            smtp.login(app.config['SMTP_USERNAME'], app.config['SMTP_PASSWORD'])
        smtp.send_message(message)


def track_stock_alert(product, stock, old_qty):
    """Call right after changing stock.quantityOnHand and BEFORE commit.

    Keeps the LowStockAlert table in sync (opens an alert when stock drops to
    the reorder threshold, resolves it when stock recovers). Returns a dict
    describing an email that should be sent, or None.
    """
    new_qty, threshold = stock.quantityOnHand, stock.reorderThreshold
    active = db.session.scalar(db.select(LowStockAlert).where(
        LowStockAlert.productId == product.id, LowStockAlert.status == 'active'))

    if new_qty > threshold:                      # healthy (again)
        if active:
            active.status = 'resolved'
            active.resolvedAt = datetime.now()
        return None

    went_out = new_qty == 0 and old_qty > 0
    crossed = old_qty > threshold                # just dropped to/below the threshold

    if active is None:
        db.session.add(LowStockAlert(productId=product.id, quantityAtAlert=new_qty,
                                     threshold=threshold, status='active'))
    else:
        active.quantityAtAlert = new_qty

    if went_out or (crossed and active is None):
        return {'id': product.id, 'name': product.productName, 'barcode': product.barcode,
                'qty': new_qty, 'threshold': threshold,
                'kind': 'out' if went_out else 'low'}
    return None


def get_alert_recipients():
    override = os.environ.get('LOW_STOCK_ALERT_EMAILS', '')
    if override.strip():
        return [e.strip() for e in override.split(',') if e.strip()]
    admins = db.session.scalars(db.select(User).where(
        User.role == 'admin', User.isActive.is_(True))).all()
    # Accounts made with the create-user command get a placeholder .invalid address
    return [a.email for a in admins if a.email and not a.email.endswith('.invalid')]


def notify_stock_alerts(events):
    """Email the owner(s) about new alerts. Never raises: a mail problem must not break a sale."""
    events = [e for e in events if e]
    if not events:
        return
    try:
        if not (app.config['SMTP_HOST'] and app.config['SMTP_FROM']):
            app.logger.warning('Stock alert not emailed: SMTP is not configured.')
            return
        recipients = get_alert_recipients()
        if not recipients:
            app.logger.warning('Stock alert not emailed: no admin email address found.')
            return

        base = app.config['APP_BASE_URL']
        lines = []
        for e in events:
            label = 'OUT OF STOCK' if e['kind'] == 'out' else 'LOW STOCK'
            lines.append(f"{label}: {e['name']} (barcode {e['barcode']})\n"
                         f"  On hand: {e['qty']}   Reorder level: {e['threshold']}")
            if base:
                lines.append(f"  Reorder: {base}{url_for('reorder_recommendation', product_id=e['id'])}")
            lines.append('')

        if len(events) == 1:
            e = events[0]
            subject = f"{'Out of stock' if e['kind'] == 'out' else 'Low stock'}: {e['name']}"
        else:
            subject = f'Stock alert: {len(events)} products need attention'
        body = 'Happy Deli Junco inventory alert\n\n' + '\n'.join(lines)

        def deliver():
            try:
                send_email(recipients, subject, body)
            except (smtplib.SMTPException, OSError):
                app.logger.error('Stock alert email delivery failed.')

        threading.Thread(target=deliver, daemon=True).start()
    except Exception:
        app.logger.exception('Stock alert notification failed')

@app.route('/reset-password/<token>', methods=['GET', 'POST'])
def reset_password(token):
    user = None
    try:
        data = password_reset_serializer().loads(token, max_age=app.config['PASSWORD_RESET_MAX_AGE'])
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


@app.route('/product-entry', methods=['GET', 'POST'])
@login_required(permission='products')
def product_entry():
    from datetime import datetime
    from decimal import Decimal, InvalidOperation

    message = None
    message_type = 'success'
    form_data = {}

    if request.method == 'POST':
        form_data = request.form.to_dict()
        try:                        
            barcode = request.form.get('barcode', '').strip()
            product_name = request.form.get('product_name', '').strip()
            category_id = int(request.form.get('category_id', ''))
            price = Decimal(request.form.get('price', '').strip()).quantize(Decimal('0.01'))
            quantity = int(request.form.get('quantity', ''))

            minimum_order_raw = request.form.get('minimum_order', '').strip()
            minimum_order = int(minimum_order_raw) if minimum_order_raw else None
            if minimum_order is not None and not 0 <= minimum_order <= 1_000_000:
                raise ValueError('Minimum order must be between 0 and 1,000,000.')

            supplier = None
            supplier_id_raw = request.form.get('supplier_id', '').strip()
            if supplier_id_raw:
                supplier = db.session.get(Supplier, int(supplier_id_raw))
                if supplier is None:
                    raise ValueError('Please select a valid supplier.')

            if not barcode or not product_name:
                raise ValueError('Barcode and product name are required.')

            category = db.session.get(Category, category_id)
            if category is None:
                raise ValueError('Please select a valid category.')

            if price < 0:
                raise ValueError('Selling price cannot be negative.')
            if quantity < 1 or quantity > 1_000_000:
                raise ValueError('Quantity must be between 1 and 1,000,000.')


            # If the barcode already exists, update its category/price and add stock.
            existing_product = db.session.scalar(
                db.select(Product).where(Product.barcode == barcode)
            )

            if existing_product:
                existing_product.productName = product_name
                existing_product.category = category
                existing_product.sellingPrice = price

                if existing_product.inventory is None:
                    existing_product.inventory = Inventory(
                        quantityOnHand=0,
                        reorderThreshold=5,
                        reorderQuantity=20
                    )
                existing_product.inventory.quantityOnHand += quantity
                if minimum_order is not None:
                    existing_product.inventory.reorderThreshold = minimum_order
                existing_product.inventory.lastUpdated = datetime.now()
                link_product = existing_product

                message = (
                    f"{existing_product.productName} updated successfully. "
                    f"New quantity: {existing_product.inventory.quantityOnHand}."
                )
            else:
                product = Product(
                    barcode=barcode,
                    productName=product_name,
                    sellingPrice=price,
                    taxRate=Decimal('0.0635'),
                    category=category
                )
                product.inventory = Inventory(
                    quantityOnHand=quantity,
                    reorderThreshold=minimum_order if minimum_order is not None else 5,
                    reorderQuantity=20
                )
                db.session.add(product)
                link_product = product
                message = f"{product_name} was added successfully."

            if supplier is not None:
                link = None
                if link_product.id is not None:
                    link = db.session.scalar(
                        db.select(SupplierProduct).where(
                            SupplierProduct.supplierId == supplier.supplierID,
                            SupplierProduct.productId == link_product.id
                        )
                    )
                if link is None:
                    cost_raw = request.form.get('cost_price', '').strip()
                    link_product.supplierProducts.append(SupplierProduct(
                        supplier=supplier,
                        unitCost=Decimal(cost_raw).quantize(Decimal('0.01')) if cost_raw else Decimal('0.00'),
                        minimumOrderQuantity=1,
                        leadTimeDays=0,
                        lastPriceUpdate=datetime.now()
                    ))

            db.session.commit()
            form_data = {}

        except (ValueError, InvalidOperation, TypeError) as error:
            db.session.rollback()
            message = str(error) or 'Please enter valid product information.'
            message_type = 'danger'

        except Exception:
            db.session.rollback()
            app.logger.exception('Product entry failed')
            message = 'Could not save the product. Please check the information and try again.'
            message_type = 'danger'

    categories = db.session.scalars(
        db.select(Category).order_by(Category.categoryName)
    ).all()

    if request.method == 'GET' and request.args.get('barcode'):
        form_data = {'barcode': request.args.get('barcode', '').strip()[:50]}
        
    return render_template(
        'product_entry.html',
        message=message,
        message_type=message_type,
        categories=categories,
        suppliers=db.session.scalars(db.select(Supplier).order_by(Supplier.supplierName)).all(),
        form_data=form_data
    )

@app.route('/inventory')
@login_required(permission='inventory')
def inventory():
    q = request.args.get('q', '').strip()
    stock = request.args.get('stock', 'all')
    if stock not in ('all', 'low', 'out'):
        stock = 'all'
    page_num = request.args.get('page', 1, type=int)

    qty = db.func.coalesce(Inventory.quantityOnHand, 0)

    base = (
        db.select(Product)
        .outerjoin(Inventory, Inventory.productId == Product.id)
        .outerjoin(Category, Category.id == Product.categoryId)
        .where(Product.isActive.is_(True))
    )

    # Summary cards: one aggregate query over ALL active products.
    total, out_count, low_count = db.session.execute(
        db.select(
            db.func.count(Product.id),
            db.func.count(Product.id).filter(qty == 0),
            db.func.count(Product.id).filter(qty > 0, qty <= Inventory.reorderThreshold),
        )
        .select_from(Product)
        .outerjoin(Inventory, Inventory.productId == Product.id)
        .where(Product.isActive.is_(True))
    ).one()
    summary = {'total': total, 'out': out_count, 'low': low_count,
               'in_stock': total - out_count}

    # Search and filter, applied in SQL.
    if q:
        base = base.where(db.or_(
            Product.productName.icontains(q, autoescape=True),
            Product.barcode.icontains(q, autoescape=True),
            Category.categoryName.icontains(q, autoescape=True),
        ))
    if stock == 'out':
        base = base.where(qty == 0)
    elif stock == 'low':
        base = base.where(qty > 0, qty <= Inventory.reorderThreshold)

    query = (
        base.options(contains_eager(Product.inventory), contains_eager(Product.category))
        .order_by(Product.productName)
    )
    pagination = db.paginate(query, page=page_num, per_page=25, error_out=False)

    return render_template('inventory.html', pagination=pagination,
                           summary=summary, q=q, stock=stock,
                           adjustment_types=[(t, adjustment_direction(t)) for t in ADJUSTMENT_TYPES])


@app.post('/inventory/receive')
@login_required(permission='inventory')
def receive_inventory_stock():
    from datetime import datetime
    try:
        product_id = int(request.form.get('product_id', ''))
    except ValueError:
        abort(400, description='No product selected.')
    product = db.session.get(Product, product_id)
    if product is None:
        abort(404)

    # Server-side validation: never trust the browser's total.
    try:
        units = int(request.form.get('total_units', ''))
    except ValueError:
        abort(400, description='Enter a whole number of units.')
    if units < 1 or units > 1_000_000:
        abort(400, description='Units must be between 1 and 1,000,000.')

    inv = product.inventory
    if inv is None:
        inv = Inventory(productId=product.id, quantityOnHand=0,
                        reorderThreshold=0, reorderQuantity=0)
        db.session.add(inv)

    old_qty = inv.quantityOnHand
    inv.quantityOnHand += units
    inv.lastUpdated = datetime.now()
    track_stock_alert(product, inv, old_qty)

    db.session.add(InventoryAdjustment(
        productId=product.id,
        userId=g.user.id,
        quantityChanged=units,
        adjustmentType='addition',
        reason='Stock received via inventory page',
    ))
    db.session.commit()
    return redirect(url_for('inventory', stock_added=1))

# ---------------------------------------------------------------------------
# INVENTORY ADJUSTMENTS: history (View details) and adjust (name / quantity)
# ---------------------------------------------------------------------------
ADJUSTMENT_TYPES = InventoryAdjustment.__table__.c.adjustmentType.type.enums

def adjustment_direction(kind):
    """'up' = can only raise stock, 'down' = can only lower it, 'any' = either."""
    return {'addition': 'up', 'correction': 'any'}.get(kind, 'down')

@app.get('/inventory/history')
@login_required(permission='inventory')
def inventory_history():
    product_id = request.args.get('product_id', type=int)
    if product_id is None:
        abort(400, description='No product selected.')

    limit = 100
    rows = db.session.execute(
        db.select(
            InventoryAdjustment.quantityChanged,
            InventoryAdjustment.adjustmentType,
            InventoryAdjustment.reason,
            InventoryAdjustment.createdDate,
            User.username,
        )
        .select_from(InventoryAdjustment)
        .join(User, User.id == InventoryAdjustment.userId)
        .where(InventoryAdjustment.productId == product_id)
        .order_by(InventoryAdjustment.createdDate.desc(),
                  InventoryAdjustment.adjustmentID.desc())
        .limit(limit + 1)          # one extra row tells us whether the list was cut off
    ).all()

    return {
        'truncated': len(rows) > limit,
        'items': [{
            'username': r.username,
            'quantity_changed': r.quantityChanged,
            'adjustment_type': r.adjustmentType,
            'reason': r.reason or '',
            'date': r.createdDate.strftime('%m/%d/%Y %I:%M %p'),
        } for r in rows[:limit]],
    }


@app.post('/inventory/adjust')
@login_required(permission='inventory')
def adjust_inventory():
    def back():
        return redirect(url_for('inventory',
                                q=request.form.get('q') or None,
                                stock=request.form.get('stock') or None,
                                page=request.form.get('page', type=int)))

    try:
        product_id = int(request.form.get('product_id', ''))
    except ValueError:
        abort(400, description='No product selected.')

    new_name = request.form.get('product_name', '').strip()
    qty_raw = request.form.get('new_quantity', '').strip()
    kind = request.form.get('adjustment_type', '').strip()
    reason = request.form.get('reason', '').strip()

    try:
        # ---- Validate the form (empty fields mean "leave unchanged") ----
        if new_name and not g.user.has_permission('products'):
            raise ValueError('You do not have permission to rename products.')
        if len(new_name) > 150:
            raise ValueError('Product name must be 150 characters or fewer.')
        if len(reason) > 255:
            raise ValueError('Reason must be 255 characters or fewer.')
        if kind and kind not in ADJUSTMENT_TYPES:
            raise ValueError('Select a valid adjustment type.')

        new_qty = None
        if qty_raw:
            try:
                new_qty = int(qty_raw)
            except ValueError:
                raise ValueError('New quantity must be a whole number.')
            if not 0 <= new_qty <= 1_000_000:
                raise ValueError('New quantity must be between 0 and 1,000,000.')
        if not new_name and new_qty is None:
            raise ValueError('Enter a new product name or a new quantity.')

        # ---- One JOIN loads the product and locks its stock row ----
        row = db.session.execute(
            db.select(Product, Inventory)
            .select_from(Product)
            .join(Inventory, Inventory.productId == Product.id)
            .where(Product.id == product_id, Product.isActive.is_(True))
            .with_for_update(of=Inventory)
        ).first()
        if row is None:
            product = db.session.get(Product, product_id)     # product without an inventory row yet
            if product is None or not product.isActive:
                abort(404)
            inv = Inventory(productId=product.id, quantityOnHand=0,
                            reorderThreshold=0, reorderQuantity=0)
            db.session.add(inv)
        else:
            product, inv = row

        # ---- Work out what actually changes ----
        renamed = bool(new_name) and new_name != product.productName
        old_qty = inv.quantityOnHand
        delta = (new_qty - old_qty) if new_qty is not None else 0

        if delta:
            if not kind:
                raise ValueError('Select an adjustment type for the quantity change.')
            direction = adjustment_direction(kind)
            if direction == 'up' and delta < 0:
                raise ValueError(f'"{kind.title()}" cannot lower the quantity. Use Correction instead.')
            if direction == 'down' and delta > 0:
                raise ValueError(f'"{kind.title()}" cannot raise the quantity. Use Addition or Correction instead.')

        if not renamed and not delta:
            db.session.rollback()
            flash('No changes were made.', 'info')
            return back()

        # ---- Apply ----
        parts = []
        event = None
        if renamed:
            product.productName = new_name
            parts.append('name updated')
        if delta:
            inv.quantityOnHand = new_qty
            inv.lastUpdated = datetime.now()
            event = track_stock_alert(product, inv, old_qty)
            db.session.add(InventoryAdjustment(
                productId=product.id, userId=g.user.id, quantityChanged=delta,
                adjustmentType=kind, reason=reason or None))
            parts.append(f'quantity {old_qty:,} → {new_qty:,} ({kind})')

        db.session.commit()
        notify_stock_alerts([event])

        flash(f'{product.productName}: ' + ' and '.join(parts) + '.', 'success')   # your existing flash, unchanged

        if event:
            state = 'OUT OF STOCK' if event['kind'] == 'out' else 'LOW STOCK'
            flash(f"Alert: {event['name']} is now {state} ({event['qty']} left, reorder level {event['threshold']}).", 'warning')

    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), 'danger')
    except IntegrityError:
        db.session.rollback()
        app.logger.exception('Inventory adjustment failed')
        flash('Could not save the adjustment because of a database conflict. Nothing was changed.', 'danger')

    return back()

# ---------------------------------------------------------------------------
# INVENTORY CSV EXPORT / IMPORT  (Barcode, Product Name, Category, Price, Qty)
# ---------------------------------------------------------------------------
INVENTORY_CSV_COLUMNS = ['Barcode', 'Product Name', 'Category', 'Price', 'Qty']
CSV_FORMULA_CHARS = ('=', '+', '-', '@', '\t', '\r')
MAX_IMPORT_ROWS = 20000


def _csv_safe(value):
    """Stop spreadsheet apps from running cell text as a formula."""
    value = '' if value is None else str(value)
    return "'" + value if value[:1] in CSV_FORMULA_CHARS else value


def _csv_unsafe(value):
    """Undo _csv_safe so an exported file re-imports unchanged."""
    value = str(value).strip()
    if len(value) > 1 and value[0] == "'" and value[1] in CSV_FORMULA_CHARS:
        return value[1:]
    return value


@app.get('/inventory/export')
@login_required(permission='inventory')
def export_inventory_csv():
    products = db.session.scalars(
        db.select(Product)
        .options(joinedload(Product.inventory), joinedload(Product.category))
        .where(Product.isActive.is_(True)).order_by(Product.productName)
    ).all()

    df = pd.DataFrame(
        [{
            'Barcode': _csv_safe(p.barcode),
            'Product Name': _csv_safe(p.productName),
            'Category': _csv_safe(p.category.categoryName if p.category else ''),
            'Price': f'{p.sellingPrice:.2f}',
            'Qty': p.inventory.quantityOnHand if p.inventory else 0,
        } for p in products],
        columns=INVENTORY_CSV_COLUMNS,
    )

    # BOM (\ufeff) makes Excel read the file as UTF-8.
    csv_text = '\ufeff' + df.to_csv(index=False)
    filename = f'inventory_{datetime.now():%Y%m%d_%H%M}.csv'
    return Response(
        csv_text,
        mimetype='text/csv',
        headers={'Content-Disposition': f'attachment; filename={filename}'},
    )


@app.post('/inventory/import')
@login_required(permission='products')
def import_inventory_csv():
    upload = request.files.get('csv_file')
    if not upload or not upload.filename:
        flash('Choose a CSV file to import.', 'danger')
        return redirect(url_for('inventory'))

    try:
        df = pd.read_csv(upload.stream, dtype=str, keep_default_na=False,
                         encoding='utf-8-sig', skipinitialspace=True)
    except (pd.errors.ParserError, pd.errors.EmptyDataError, UnicodeDecodeError):
        flash('Could not read that file. Please upload a valid UTF-8 CSV.', 'danger')
        return redirect(url_for('inventory'))

    # Accept "Qty" or "Qty." and any capitalization in the header row.
    normalized = {str(c).strip().rstrip('.').lower(): c for c in df.columns}
    missing = [c for c in INVENTORY_CSV_COLUMNS if c.lower() not in normalized]
    if missing:
        flash('Missing column(s): ' + ', '.join(missing) +
              '. Required order: ' + ', '.join(INVENTORY_CSV_COLUMNS) + '.', 'danger')
        return redirect(url_for('inventory'))
    df = df.rename(columns={normalized[c.lower()]: c for c in INVENTORY_CSV_COLUMNS})[INVENTORY_CSV_COLUMNS]

    if df.empty:
        flash('The CSV file has no product rows.', 'danger')
        return redirect(url_for('inventory'))
    if len(df) > MAX_IMPORT_ROWS:
        flash(f'The CSV has too many rows (maximum {MAX_IMPORT_ROWS:,}).', 'danger')
        return redirect(url_for('inventory'))

    products_by_barcode = {p.barcode: p for p in db.session.scalars(
        db.select(Product).options(selectinload(Product.inventory), joinedload(Product.category))
    ).all()}
    categories = {c.categoryName.lower(): c for c in db.session.scalars(db.select(Category)).all()}

    errors, seen = [], set()
    created = updated = unchanged = 0

    for line, row in enumerate(df.to_dict('records'), start=2):
        try:
            barcode = _csv_unsafe(row['Barcode'])
            name = _csv_unsafe(row['Product Name'])
            category_name = _csv_unsafe(row['Category']) or 'Uncategorized'

            if not barcode or len(barcode) > 50:
                raise ValueError('barcode is required (50 characters max).')
            if 'e+' in barcode.lower():
                raise ValueError(f'barcode "{barcode}" looks like Excel scientific notation. '
                                 'Format the Barcode column as Text and re-save.')
            if barcode in seen:
                raise ValueError(f'barcode {barcode} appears more than once in the file.')
            seen.add(barcode)
            if not name or len(name) > 150:
                raise ValueError('product name is required (150 characters max).')
            if len(category_name) > 100:
                raise ValueError('category name is too long (100 characters max).')

            try:
                price = Decimal(str(row['Price']).replace('$', '').replace(',', '').strip())
                if not price.is_finite() or price < 0 or price > Decimal('99999999.99'):
                    raise InvalidOperation
                price = price.quantize(Decimal('0.01'))
            except InvalidOperation:
                raise ValueError('price must be a number of 0 or more.')

            try:
                qty_dec = Decimal(str(row['Qty']).replace(',', '').strip())
                if not qty_dec.is_finite() or qty_dec != qty_dec.to_integral_value() \
                        or not 0 <= qty_dec <= 1_000_000:
                    raise InvalidOperation
                qty = int(qty_dec)
            except InvalidOperation:
                raise ValueError('Qty must be a whole number between 0 and 1,000,000.')

            category = categories.get(category_name.lower())
            if category is None:
                category = Category(categoryName=category_name)
                db.session.add(category)
                categories[category_name.lower()] = category

            product = products_by_barcode.get(barcode)
            if product is None:
                product = Product(barcode=barcode, productName=name, sellingPrice=price,
                                  taxRate=Decimal('0.0635'), category=category, isActive=True)
                product.inventory = Inventory(quantityOnHand=qty, reorderThreshold=5,
                                              reorderQuantity=20)
                db.session.add(product)
                products_by_barcode[barcode] = product
                if qty > 0:
                    db.session.add(InventoryAdjustment(
                        product=product, userId=g.user.id, quantityChanged=qty,
                        adjustmentType='addition', reason='CSV import (new product)'))
                created += 1
            else:
                changed = (product.productName != name or product.sellingPrice != price
                           or product.category is not category or not product.isActive)
                product.productName = name
                product.sellingPrice = price
                product.category = category
                product.isActive = True

                if product.inventory is None:
                    product.inventory = Inventory(quantityOnHand=0, reorderThreshold=5,
                                                  reorderQuantity=20)
                delta = qty - product.inventory.quantityOnHand
                if delta:
                    product.inventory.quantityOnHand = qty
                    product.inventory.lastUpdated = datetime.now()
                    db.session.add(InventoryAdjustment(
                        product=product, userId=g.user.id, quantityChanged=delta,
                        adjustmentType='correction', reason='CSV import (quantity set from file)'))
                    changed = True
                updated += 1 if changed else 0
                unchanged += 0 if changed else 1

        except ValueError as exc:
            errors.append(f'Row {line}: {exc}')

    if errors:
        db.session.rollback()
        shown = ' | '.join(errors[:5])
        extra = f' (+{len(errors) - 5} more)' if len(errors) > 5 else ''
        flash(f'Import cancelled, nothing was saved. {shown}{extra}', 'danger')
        return redirect(url_for('inventory'))

    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        app.logger.exception('Inventory CSV import failed')
        flash('Import cancelled because of a database conflict. Nothing was saved.', 'danger')
        return redirect(url_for('inventory'))

    flash(f'Import complete: {created} added, {updated} updated, {unchanged} unchanged.', 'success')
    return redirect(url_for('inventory'))

@app.route('/categories', methods=['GET', 'POST'])
@login_required(permission='products')
def categories():
    if request.method == 'POST':
        action = request.form.get('action', '')

        try:
            if action in ('add', 'edit'):
                name = request.form.get('category_name', '').strip()
                description = request.form.get('description', '').strip()

                if not name or len(name) > 100:
                    raise ValueError(
                        'Category name is required and must be 100 characters or fewer.'
                    )

                category = None

                if action == 'edit':
                    category = db.get_or_404(
                        Category,
                        request.form.get('category_id', type=int)
                    )

                # Prevent duplicate names, including differences in capitalization.
                duplicate_query = db.select(Category).where(
                    db.func.lower(Category.categoryName) == name.lower()
                )

                if category is not None:
                    duplicate_query = duplicate_query.where(
                        Category.id != category.id
                    )

                if db.session.scalar(duplicate_query):
                    raise ValueError(
                        'A category with that name already exists.'
                    )

                if action == 'add':
                    category = Category()

                category.categoryName = name
                category.description = description or None

                db.session.add(category)
                db.session.commit()

                flash(
                    'Category added successfully.'
                    if action == 'add'
                    else 'Category updated successfully.',
                    'success'
                )

            elif action == 'delete':
                category = db.get_or_404(
                    Category,
                    request.form.get('category_id', type=int)
                )

                if category.products:
                    raise ValueError(
                        'This category has assigned products. '
                        'Reassign or remove those products before deleting it.'
                    )

                db.session.delete(category)
                db.session.commit()
                flash('Category deleted successfully.', 'success')

            else:
                raise ValueError('Invalid category action.')

        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), 'danger')

        except IntegrityError:
            db.session.rollback()
            flash(
                'That category name already exists. Please use a different name.',
                'danger'
            )

        except Exception:
            db.session.rollback()
            app.logger.exception('Category management failed')
            flash(
                'Unable to save the category. Please try again.',
                'danger'
            )

        return redirect(url_for('categories'))

    category_list = db.session.scalars(
        db.select(Category).order_by(Category.categoryName)
    ).all()

    total_categories = len(category_list)
    categories_with_products = sum(
        1 for category in category_list if category.products
    )
    products_assigned = sum(
        len(category.products) for category in category_list
    )

    return render_template(
        'categories.html',
        categories=category_list,
        total_categories=total_categories,
        categories_with_products=categories_with_products,
        products_assigned=products_assigned
    )


@app.route('/product-lookup/<barcode>')
@login_required()
def product_lookup(barcode):
    if not any(g.user.has_permission(p) for p in ('pos', 'inventory', 'products')):
        abort(403)
    product = db.session.scalar(
        db.select(Product).where(Product.barcode == barcode)
    )

    if product:
        supplier_link = next(
            (sp for sp in sorted(product.supplierProducts, key=lambda sp: not sp.isPrefered)),
            None
        )
        return {
            'found': True,
            'id': product.id,
            'supplier_id': supplier_link.supplierId if supplier_link else None,
            'reorder_threshold': product.inventory.reorderThreshold if product.inventory else None,
            'name': product.productName,
            'price': float(product.sellingPrice),
            'category': product.category.categoryName if product.category else '',
            'category_id': product.category.id if product.category else None,
            'quantity': product.inventory.quantityOnHand if product.inventory else 0
        }

    return {
        'found': False
    }
#no need to delete a product.
@app.post('/delete-product/<int:product_id>')
@login_required(permission='products')
def delete_product(product_id):
    product = db.session.get(Product, product_id)

    if product is None:
        abort(404)

    db.session.delete(product)
    db.session.commit()

    return redirect(url_for('inventory'))

# Creates an initial new admin user. no needed afterwards
@app.cli.command('create-user')
@click.argument('username')
@click.option('--role', type=click.Choice(['admin', 'cashier']), default='cashier')
@click.password_option()
def create_user(username, role, password):
    """Create an account with a password prompted without echoing."""
    username = username.strip().lower()
    if not username or len(username) > 50:
        raise click.ClickException('Username must be between 1 and 50 characters.')
    if len(password) < 12:
        raise click.ClickException('Password must be at least 12 characters.')
    if db.session.scalar(db.select(User).where(User.username == username)):
        raise click.ClickException('Username already exists.')
    user = User(username=username, role=role, email=f'{username}@accounts.invalid',
                firstName=username, lastName='')
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    click.echo(f'Created {role} account: {username}')


@app.post('/complete-sale')
@login_required(permission='pos')
def complete_sale():
    import json
    from datetime import datetime
    from decimal import Decimal, ROUND_HALF_UP

    cents = Decimal('0.01')

    try:
        cart = json.loads(request.form.get('cart', '[]'))
        payment_method = request.form.get(
            'payment_method', ''
        ).strip().lower()

        # The POS currently sends "card"; Transaction stores credit or debit
        if payment_method == 'card':
            payment_method = 'credit'

        if payment_method not in ('cash', 'credit', 'debit'):
            return {
                'success': False,
                'error': 'Please select Cash, Credit or Debit.'
            }, 400

        if not isinstance(cart, list) or not cart:
            return {
                'success': False,
                'error': 'Your cart is empty.'
            }, 400

        quantities = {}

        for item in cart:
            barcode = str(item['barcode'])
            quantity = int(item['quantity'])

            if quantity <= 0:
                return {
                    'success': False,
                    'error': 'Invalid quantity.'
                }, 400

            quantities[barcode] = (
                quantities.get(barcode, 0) + quantity
            )

        subtotal = Decimal('0.00')
        tax_amount = Decimal('0.00')
        items = []
        pending_alerts = []

        for barcode, quantity in quantities.items():
            product = db.session.scalar(
                db.select(Product).where(
                    Product.barcode == barcode,
                    Product.isActive.is_(True)
                )
            )

            if product is None:
                db.session.rollback()
                return {
                    'success': False,
                    'error': f'Product {barcode} not found.'
                }, 400

            # Lock the stock row so two registers can't oversell the same item
            stock = db.session.scalar(
                db.select(Inventory)
                .where(Inventory.productId == product.id)
                .with_for_update()
            )

            if stock is None or stock.quantityOnHand < quantity:
                db.session.rollback()
                return {
                    'success': False,
                    'error': f'Not enough stock for {product.productName}.'
                }, 400

            old_qty = stock.quantityOnHand
            stock.quantityOnHand -= quantity
            stock.lastUpdated = datetime.now()
            pending_alerts.append(track_stock_alert(product, stock, old_qty))

            # Cost comes from the preferred supplier; 0.00 if none is set up yet
            supplier_product = db.session.scalar(
                db.select(SupplierProduct)
                .where(SupplierProduct.productId == product.id)
                .order_by(SupplierProduct.isPrefered.desc(), SupplierProduct.unitCost)
            )
            unit_cost = supplier_product.unitCost if supplier_product else Decimal('0.00')

            line_total = (product.sellingPrice * quantity).quantize(
                cents, rounding=ROUND_HALF_UP
            )
            subtotal += line_total
            tax_amount += (line_total * product.taxRate).quantize(
                cents, rounding=ROUND_HALF_UP
            )

            items.append(TransactionItem(
                product=product,
                quantity=quantity,
                unitPrice=product.sellingPrice,
                unitCost=unit_cost,
                lineTotal=line_total
            ))

        total = subtotal + tax_amount

        transaction = Transaction(
            userId=g.user.id,
            paymentMethod=payment_method,
            subtotal=subtotal,
            taxAmount=tax_amount,
            totalAmount=total,
            status='completed',
            items=items
        )

        db.session.add(transaction)
        db.session.commit()
        notify_stock_alerts(pending_alerts)

        return {
            'success': True,
            'sale_id': transaction.transactionID,
            'total': float(total),
            'alerts': [e for e in pending_alerts if e]
        }

    except (ValueError, TypeError, KeyError):
        db.session.rollback()
        return {
            'success': False,
            'error': 'Invalid transaction data.'
        }, 400

    except Exception:
        db.session.rollback()
        app.logger.exception('Sale failed')

        return {
            'success': False,
            'error': 'Unable to complete sale.'
        }, 500


@app.route('/reports')
@login_required(permission='reports')
def reports():
    from collections import defaultdict
    from decimal import Decimal

    def parse_date_arg(name):
        raw = request.args.get(name, '').strip()
        try:
            return date.fromisoformat(raw) if raw else None
        except ValueError:
            return None

    start_date = parse_date_arg('start')
    end_date = parse_date_arg('end')
    if start_date and end_date and start_date > end_date:
        start_date, end_date = end_date, start_date

    # Only completed transactions belong in sales and profitability reports.
    query = db.select(Transaction).where(Transaction.status == 'completed')
    if start_date:
        query = query.where(Transaction.transactionDate >=
                            datetime.combine(start_date, datetime.min.time()))
    if end_date:  # inclusive of the whole end day
        query = query.where(Transaction.transactionDate <
                            datetime.combine(end_date + timedelta(days=1), datetime.min.time()))
    transactions = db.session.scalars(
        query.order_by(Transaction.transactionDate.desc())
    ).all()

    if start_date and end_date:
        period_label = f"{start_date:%b %d, %Y} – {end_date:%b %d, %Y}"
    elif start_date:
        period_label = f"From {start_date:%b %d, %Y}"
    elif end_date:
        period_label = f"Up to {end_date:%b %d, %Y}"
    else:
        period_label = None

    total_revenue = sum((t.totalAmount or Decimal('0.00') for t in transactions), Decimal('0.00'))
    total_transactions = len(transactions)

    cash_sales = sum(
        (t.totalAmount or Decimal('0.00') for t in transactions
         if t.paymentMethod == 'cash'),
        Decimal('0.00')
    )
    card_sales = sum(
        (t.totalAmount or Decimal('0.00') for t in transactions
         if t.paymentMethod in ('credit', 'debit')),
        Decimal('0.00')
    )

    # TransactionItem stores the price and cost captured at the time of sale.
    # Use those snapshots rather than today's supplier prices.
    category_totals = defaultdict(lambda: {
        'sales': Decimal('0.00'),
        'cost': Decimal('0.00'),
        'profit': Decimal('0.00'),
        'units': 0
    })
    product_totals = defaultdict(lambda: {
        'name': 'Unknown product',
        'units': 0,
        'sales': Decimal('0.00')
    })
    daily_sales = defaultdict(lambda: Decimal('0.00'))
    daily_profit = defaultdict(lambda: Decimal('0.00'))

    item_sales_total = Decimal('0.00')
    total_cost = Decimal('0.00')
    total_profit = Decimal('0.00')

    for transaction in transactions:
        day = transaction.transactionDate.strftime('%b %d') if transaction.transactionDate else 'Unknown'
        for item in transaction.items:
            quantity = int(item.quantity or 0)
            line_sales = item.lineTotal or Decimal('0.00')
            line_cost = (item.unitCost or Decimal('0.00')) * quantity
            line_profit = line_sales - line_cost

            product = item.product
            category_name = (
                product.category.categoryName
                if product and product.category
                else 'Uncategorized'
            )
            product_name = product.productName if product else 'Unknown product'

            category_totals[category_name]['sales'] += line_sales
            category_totals[category_name]['cost'] += line_cost
            category_totals[category_name]['profit'] += line_profit
            category_totals[category_name]['units'] += quantity

            product_totals[item.productId]['name'] = product_name
            product_totals[item.productId]['units'] += quantity
            product_totals[item.productId]['sales'] += line_sales

            daily_sales[day] += transaction.totalAmount or Decimal('0.00')
            daily_profit[day] += line_profit
            item_sales_total += line_sales
            total_cost += line_cost
            total_profit += line_profit

    profit_margin = (
        float(total_profit / item_sales_total * Decimal('100'))
        if item_sales_total > 0 else 0.0
    )

    category_reports = []
    for name, totals in sorted(
        category_totals.items(),
        key=lambda entry: entry[1]['sales'],
        reverse=True
    ):
        sales_value = totals['sales']
        category_reports.append({
            'name': name,
            'sales': float(sales_value),
            'cost': float(totals['cost']),
            'profit': float(totals['profit']),
            'margin': float(totals['profit'] / sales_value * Decimal('100')) if sales_value > 0 else 0.0,
            'units': totals['units']
        })

    top_products = sorted(
        [
            {
                'name': item['name'],
                'units': item['units'],
                'sales': float(item['sales'])
            }
            for item in product_totals.values()
        ],
        key=lambda item: item['sales'],
        reverse=True
    )[:5]
    largest_product_sales = max((item['sales'] for item in top_products), default=0)

    # Chart labels are ISO dates, which sort chronologically; format labels for display.
    daily_by_date = defaultdict(lambda: {'sales': Decimal('0.00'), 'profit': Decimal('0.00')})
    for transaction in transactions:
        if not transaction.transactionDate:
            continue
        day_key = transaction.transactionDate.strftime('%Y-%m-%d')
        daily_by_date[day_key]['sales'] += transaction.totalAmount or Decimal('0.00')
        for item in transaction.items:
            quantity = int(item.quantity or 0)
            daily_by_date[day_key]['profit'] += (
                (item.lineTotal or Decimal('0.00')) -
                (item.unitCost or Decimal('0.00')) * quantity
            )

    days = sorted(daily_by_date)
    chart_data = {
        'dailyLabels': [date_label for date_label in [
            __import__('datetime').datetime.strptime(day, '%Y-%m-%d').strftime('%b %d')
            for day in days
        ]],
        'dailyTotals': [float(daily_by_date[day]['sales']) for day in days],
        'dailyProfits': [float(daily_by_date[day]['profit']) for day in days],
        'paymentLabels': ['Cash', 'Card'],
        'paymentTotals': [float(cash_sales), float(card_sales)],
        'categoryLabels': [item['name'] for item in category_reports],
        'categoryMargins': [item['margin'] for item in category_reports]
    }

    return render_template(
        'reports.html',
        transactions=transactions,
        total_revenue=total_revenue,
        total_transactions=total_transactions,
        cash_sales=cash_sales,
        card_sales=card_sales,
        total_profit=total_profit,
        total_cost=total_cost,
        item_sales_total=item_sales_total,
        profit_margin=profit_margin,
        category_reports=category_reports,
        top_products=top_products,
        largest_product_sales=largest_product_sales,
        chart_data=chart_data,
        period_label=period_label,
        start_input=start_date.strftime('%m/%d/%Y') if start_date else '',
        end_input=end_date.strftime('%m/%d/%Y') if end_date else ''
    )

   # EMPLOYEE MANAGEMENT
@app.route('/workspace')
@login_required()
def workspace():
    return redirect(url_for('admin_dashboard' if g.user.role == 'admin' else 'pos'))


@app.cli.command('init-db')
def initialize_database():
    """Create missing tables without changing existing accounts or data."""
    db.create_all()
    click.echo('Missing database tables created.')


@app.route('/employee-management', methods=['GET', 'POST'])
@login_required('admin')
def employee_management():
    error = None
    if request.method == 'POST':
        try:
            action = request.form.get('action')
            if action not in ('create', 'update'):
                raise ValueError('Invalid employee action.')
            employee = User() if action == 'create' else db.get_or_404(User, request.form.get('employee_id', type=int))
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
            duplicate = db.session.scalar(db.select(User).where(
                db.or_(db.func.lower(User.username) == username, db.func.lower(User.email) == email),
                User.id != employee.id if employee.id else db.true()))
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
            db.session.add(employee)
            db.session.commit()
            flash('Employee created.' if action == 'create' else 'Employee updated.', 'success')
            return redirect(url_for('employee_management'))
        except ValueError as exc:
            db.session.rollback()
            error = str(exc)
        except IntegrityError:
            db.session.rollback()
            error = 'That username or email address is already in use.'
    employees = db.session.scalars(db.select(User).order_by(User.username)).all()
    return render_template('employee_management.html', employees=employees,
                           permissions=PERMISSIONS, error=error), 400 if error else 200


@app.post('/employees/<int:employee_id>/delete')
@login_required('admin')
def delete_employee(employee_id):
    employee = db.get_or_404(User, employee_id)
    if employee.id == g.user.id:
        flash('You cannot delete your own account.', 'danger')
        return redirect(url_for('employee_management'))
    has_history = any(db.session.scalar(db.select(db.exists().where(column == employee.id)))
                      for column in (Transaction.userId, InventoryAdjustment.userId,
                                     PurchaseReceipt.user_id))
    if has_history:
        flash('This user has sales, inventory adjustments, or supplier receipts. '
              'Deactivate the account instead to preserve those records.', 'danger')
        return redirect(url_for('employee_management'))
    try:
        db.session.delete(employee)
        db.session.commit()
        flash('User deleted.', 'success')
    except IntegrityError:
        db.session.rollback()
        flash('This user has linked records and cannot be deleted. Deactivate the account instead.', 'danger')
    return redirect(url_for('employee_management'))



# Settings

@app.route('/settings')
@login_required('admin')
def settings():
    business_info = db.session.get(BusinessInfo, 1)

    project_dir = Path(__file__).resolve().parent

    project_files = [
        file for folder in [
            project_dir,
            project_dir / 'templates',
            project_dir / 'static'
        ]
        if folder.exists()
        for file in folder.rglob('*')
        if file.is_file()
        and file.suffix.lower() in ('.py', '.html', '.css', '.js')
        and not any(part in ('.venv', 'venv', '__pycache__', '.git')
                    for part in file.parts)
    ]

    last_updated = (
        datetime.fromtimestamp(
            max(file.stat().st_mtime for file in project_files)
        ).strftime('%B %Y')
        if project_files else 'Not available'
    )

    environment = (
        'Development'
        if app.debug else 'Production'
    )

    return render_template(
        'settings.html',
        business_info=business_info,
        environment=environment,
        app_version='1.0.0',
        last_updated=last_updated
    )


@app.route('/settings/profile', methods=['POST'])
@login_required('admin')
def update_profile():
    user = g.user

    first_name = request.form.get('firstName', '').strip()
    last_name = request.form.get('lastName', '').strip()
    username = request.form.get('username', '').strip().lower()
    email = request.form.get('email', '').strip().lower()

    if not all([first_name, last_name, username, email]):
        flash('All profile fields are required.', 'danger')
        return redirect(url_for('settings'))

    if (len(first_name) > 50 or len(last_name) > 50
            or len(username) > 50 or len(email) > 100):
        flash('One or more profile fields are too long.', 'danger')
        return redirect(url_for('settings'))

    if '@' not in email or '.' not in email.rsplit('@', 1)[-1]:
        flash('Enter a valid email address.', 'danger')
        return redirect(url_for('settings'))

    existing_username = db.session.scalar(
        db.select(User).where(
            User.username == username,
            User.id != user.id
        )
    )

    if existing_username:
        flash('Username is already taken.', 'danger')
        return redirect(url_for('settings'))

    existing_email = db.session.scalar(
        db.select(User).where(
            User.email == email,
            User.id != user.id
        )
    )

    if existing_email:
        flash('Email is already in use.', 'danger')
        return redirect(url_for('settings'))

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

    return redirect(url_for('settings'))


# CHANGE PASSWORD
@app.route('/settings/change-password', methods=['POST'])
@login_required('admin')
def change_password():
    user = g.user

    current_password = request.form.get('currentPassword', '')
    new_password = request.form.get('newPassword', '')
    confirm_password = request.form.get('confirmPassword', '')

    if not user.check_password(current_password):
        flash('Current password is incorrect.', 'danger')
        return redirect(url_for('settings'))

    if len(new_password) < 12:
        flash('New password must be at least 12 characters.', 'danger')
        return redirect(url_for('settings'))

    if len(new_password) > 128:
        flash('New password is too long.', 'danger')
        return redirect(url_for('settings'))

    if new_password != confirm_password:
        flash('New passwords do not match.', 'danger')
        return redirect(url_for('settings'))

    if user.check_password(new_password):
        flash('New password must be different from your current password.', 'danger')
        return redirect(url_for('settings'))

    try:
        user.set_password(new_password)
        db.session.commit()
        flash('Password updated successfully.', 'success')

    except Exception:
        db.session.rollback()
        app.logger.exception('Failed to update password')
        flash('Unable to update password.', 'danger')

    return redirect(url_for('settings'))


@app.route('/settings/business-info', methods=['POST'])
@login_required('admin')
def update_business_info():
    business_info = db.session.get(BusinessInfo, 1)

    store_name = request.form.get('storeName', '').strip()
    address = request.form.get('address', '').strip()
    phone = request.form.get('phone', '').strip()
    email = request.form.get('email', '').strip()

    if not store_name or len(store_name) > 150:
        flash('Enter a valid store name (maximum 150 characters).', 'danger')
        return redirect(url_for('settings'))

    if len(address) > 255 or len(phone) > 30 or len(email) > 100:
        flash('One or more business information fields are too long.', 'danger')
        return redirect(url_for('settings'))

    if email and ('@' not in email or '.' not in email.rsplit('@', 1)[-1]):
        flash('Enter a valid email address.', 'danger')
        return redirect(url_for('settings'))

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
        app.logger.exception('Failed to update business information')
        flash('Unable to save business information.', 'danger')

    return redirect(url_for('settings'))



@app.route('/purchase-receipts', methods=['GET', 'POST'])
@login_required(permission='receipts')
def purchase_receipts():
    if request.method == 'POST':
        if not g.user.has_permission('purchase_receipts'):
            abort(403)
        try:
            supplier = db.get_or_404(Supplier, request.form.get('supplier_id', type=int))
            reference = request.form.get('reference', '').strip()
            if not reference or len(reference) > 100:
                raise ValueError('Enter a supplier receipt reference (100 characters maximum).')
            products = request.form.getlist('product_id')
            quantities = request.form.getlist('quantity')
            costs = request.form.getlist('unit_cost')
            if not products or len(products) > 100 or not len(products) == len(quantities) == len(costs):
                raise ValueError('Enter between 1 and 100 complete receipt lines.')
            receipt_record = PurchaseReceipt(supplier_id=supplier.supplierID, reference=reference, user_id=g.user.id)
            db.session.add(receipt_record)
            for product_id, quantity, cost in zip(products, quantities, costs):
                product = db.get_or_404(Product, int(product_id))
                quantity = int(quantity)
                cost = Decimal(cost)
                if not product.isActive or not 1 <= quantity <= 1_000_000 or not cost.is_finite() or not 0 <= cost <= Decimal('99999999.99') or cost != cost.quantize(Decimal('0.01')):
                    raise ValueError('Use active products, positive whole quantities, and nonnegative costs with at most two decimal places.')
                receipt_record.items.append(PurchaseReceiptItem(product_id=product.id, quantity=quantity, unit_cost=cost))
                stock = db.session.scalar(db.select(Inventory).where(Inventory.productId == product.id).with_for_update())
                if stock is None:
                    stock = Inventory(productId=product.id, quantityOnHand=0, reorderThreshold=0, reorderQuantity=0)
                    db.session.add(stock)
                old_qty = stock.quantityOnHand
                stock.quantityOnHand += quantity
                stock.lastUpdated = datetime.now()
                track_stock_alert(product, stock, old_qty)
                db.session.add(InventoryAdjustment(productId=product.id, userId=g.user.id,
                    quantityChanged=quantity, adjustmentType='addition', reason=f'Supplier receipt: {reference}'))
            db.session.commit()
            flash('Supplier receipt saved and inventory updated.', 'success')
            return redirect(url_for('purchase_receipts'))
        except (ValueError, InvalidOperation):
            db.session.rollback()
            flash('Check the receipt reference, product lines, quantities and unit costs. No stock was received.', 'danger')
        except IntegrityError:
            db.session.rollback()
            flash('This supplier receipt reference is already recorded. No stock was received.', 'danger')
    page = db.paginate(db.select(PurchaseReceipt).order_by(PurchaseReceipt.received_at.desc(), PurchaseReceipt.id.desc()), per_page=25)
    return render_template('purchase_receipts.html', page=page,
        suppliers=db.session.scalars(db.select(Supplier).order_by(Supplier.supplierName)).all(),
        products=db.session.scalars(db.select(Product).where(Product.isActive.is_(True)).order_by(Product.productName)).all())


@app.route('/receipts')
@login_required(permission='receipts')
def receipts():
    query = db.select(Transaction).order_by(Transaction.transactionDate.desc(), Transaction.transactionID.desc())
    receipt_id = request.args.get('receipt_id', '').strip()
    if receipt_id:
        try:
            query = query.where(Transaction.transactionID == int(receipt_id))
        except ValueError:
            abort(400, description='Receipt number must be a whole number.')
    page = db.paginate(query, per_page=25, max_per_page=25)
    return render_template('receipts.html', page=page, receipt_id=receipt_id)


@app.route('/receipts/<int:transaction_id>')
@login_required(permission='receipts')
def receipt(transaction_id):
    transaction = db.get_or_404(Transaction, transaction_id)
    return render_template('receipt.html', transaction=transaction)


def _preferred_offer(product_id):
    return db.session.scalar(
        db.select(SupplierProduct)
        .where(SupplierProduct.productId == product_id)
        .order_by(SupplierProduct.isPrefered.desc(), SupplierProduct.unitCost, SupplierProduct.id)
    )


def _recommended_quantity(stock, offer):
    return max(
        stock.reorderQuantity,
        stock.reorderThreshold + 1 - stock.quantityOnHand,
        offer.minimumOrderQuantity if offer else 1,
    )


@app.route('/reorder-recommendations', methods=['GET', 'POST'])
@login_required(permission='reorders')
def reorder_recommendation():
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'generate_one':
            stock = db.session.scalar(db.select(Inventory).join(Product).where(
                Inventory.productId == request.form.get('product_id', type=int),
                Product.isActive.is_(True)))
            if stock is None:
                abort(404)
            existing = db.session.scalar(db.select(ReorderRecommendation).where(
                ReorderRecommendation.productId == stock.productId,
                ReorderRecommendation.status.in_(['pending', 'approved', 'ordered'])))
            offer = _preferred_offer(stock.productId)
            if existing:
                flash('This product already has an active recommendation.', 'warning')
            elif stock.quantityOnHand > stock.reorderThreshold:
                flash('This product is above its reorder threshold.', 'warning')
            else:
                db.session.add(ReorderRecommendation(
                    productId=stock.productId, supplierId=offer.supplierId if offer else None,
                    recommendedQuantity=_recommended_quantity(stock, offer),
                    recommendedOrderDate=datetime.now(),
                    estimatedUnitCost=offer.unitCost if offer else None, status='pending'))
                db.session.commit()
                flash('Recommendation created.', 'success')
        elif action == 'remove':
            recommendation = db.get_or_404(ReorderRecommendation, request.form.get('recommendation_id', type=int))
            db.session.delete(recommendation)
            db.session.commit()
            flash('Recommendation removed.', 'success')
        elif action == 'remove_all':
            db.session.execute(db.delete(ReorderRecommendation))
            db.session.commit()
            flash('All recommendations removed.', 'success')
        elif action in ('approve', 'order', 'complete', 'cancel'):
            recommendation = db.get_or_404(ReorderRecommendation, request.form.get('recommendation_id', type=int))
            transitions = {'approve': ('pending', 'approved'), 'order': ('approved', 'ordered'),
                           'complete': ('ordered', 'completed')}
            if action == 'cancel' and recommendation.status in ('pending', 'approved'):
                recommendation.status = 'cancelled'
            elif action in transitions and recommendation.status == transitions[action][0]:
                if action == 'order' and recommendation.supplierId is None:
                    offer = _preferred_offer(recommendation.productId)
                    if not offer:
                        flash('Link this product to a supplier before marking it ordered.', 'warning')
                        return redirect(url_for('reorder_recommendation'))
                    recommendation.supplierId = offer.supplierId
                    recommendation.estimatedUnitCost = offer.unitCost
                    recommendation.recommendedQuantity = max(
                        recommendation.recommendedQuantity, offer.minimumOrderQuantity,
                    )
                recommendation.status = transitions[action][1]
            else:
                abort(400, description='This recommendation cannot make that status change.')
            db.session.commit()
            flash('Recommendation updated.', 'success')
        else:
            abort(400, description='Unknown recommendation action.')
        return redirect(url_for('reorder_recommendation'))
    recommendations = db.session.scalars(db.select(ReorderRecommendation).order_by(
        ReorderRecommendation.createdDate.desc(), ReorderRecommendation.id.desc())).all()
    product = db.session.get(Product, request.args.get('product_id', type=int)) \
        if request.args.get('product_id') else None
    if product and (not product.isActive or not product.inventory
                    or product.inventory.quantityOnHand > product.inventory.reorderThreshold):
        product = None
    offer = _preferred_offer(product.id) if product else None
    eligible_products = db.session.scalars(
        db.select(Product)
        .join(Inventory)
        .where(
            Product.isActive.is_(True),
            Inventory.quantityOnHand <= Inventory.reorderThreshold,
            ~Product.reorderRecommendations.any(
                ReorderRecommendation.status.in_(['pending', 'approved', 'ordered'])
            ),
        )
        .order_by(Product.productName, Product.id)
    ).all()
    return render_template('reorder_recommendations.html',
                           recommendations=recommendations, product=product,
                           supplier=offer.supplier if offer else None,
                           eligible_products=eligible_products)

# SUPPLIER MANAGEMENT

@app.route('/supplier-management', methods=['GET', 'POST'])
@login_required(permission='suppliers')
def supplier_management():

    if request.method == 'POST':
        action = request.form.get('action', '')

        try:
            if action in ('add_supplier', 'edit_supplier'):
                name = request.form.get('supplier_name', '').strip()
                frequency = int(request.form.get('reorder_frequency', '0'))

                if not name or len(name) > 150 or not 1 <= frequency <= 3650:
                    raise ValueError(
                        'Enter a supplier name and reorder frequency between 1 and 3650 days.'
                    )

                fields = {
                    'contactName': request.form.get('contact_name', '').strip(),
                    'phone': request.form.get('phone', '').strip(),
                    'email': request.form.get('email', '').strip(),
                    'address': request.form.get('address', '').strip(),
                    'city': request.form.get('city', '').strip(),
                    'state': request.form.get('state', '').strip(),
                }

                limits = {
                    'contactName': 100,
                    'phone': 30,
                    'email': 100,
                    'address': 255,
                    'city': 100,
                    'state': 50
                }

                if any(len(value) > limits[key] for key, value in fields.items()):
                    raise ValueError('One of the supplier contact fields is too long.')

                if action == 'edit_supplier':
                    supplier = db.get_or_404(
                        Supplier,
                        int(request.form['supplier_id'])
                    )
                    supplier.updateAt = datetime.now()
                else:
                    supplier = Supplier()

                supplier.supplierName = name
                supplier.reorderFreqDays = frequency

                for key, value in fields.items():
                    setattr(supplier, key, value or None)

                db.session.add(supplier)
                flash('Supplier saved successfully.', 'success')

            elif action == 'delete_supplier':
                supplier = db.get_or_404(
                    Supplier,
                    int(request.form['supplier_id'])
                )

                if supplier.supplierProducts or supplier.reorderRecommendations:
                    raise ValueError(
                        'This supplier has linked products or reorder records. '
                        'Remove or resolve those records before deleting.'
                    )

                db.session.delete(supplier)
                flash('Supplier deleted successfully.', 'success')

            elif action in ('add_product', 'edit_product'):
                supplier = db.get_or_404(
                    Supplier,
                    int(request.form['supplier_id'])
                )

                product = db.get_or_404(
                    Product,
                    int(request.form['product_id'])
                )

                link = db.session.scalar(
                    db.select(SupplierProduct).where(
                        SupplierProduct.supplierId == supplier.supplierID,
                        SupplierProduct.productId == product.id
                    )
                )

                if action == 'add_product' and link:
                    raise ValueError(
                        'This product is already linked to the supplier.'
                    )

                if action == 'edit_product' and not link:
                    raise ValueError('Supplier product link not found.')

                cost = Decimal(request.form.get('unit_cost', '').strip())
                minimum = int(request.form.get('minimum_order_quantity', ''))
                lead = int(request.form.get('lead_time_days', ''))

                if (
                    not cost.is_finite()
                    or cost < 0
                    or cost > Decimal('99999999.99')
                    or cost.as_tuple().exponent < -2
                    or minimum < 1
                    or lead < 0
                ):
                    raise ValueError(
                        'Enter a valid cost (two decimal places), '
                        'minimum quantity, and lead time.'
                    )

                preferred = request.form.get('preferred') == 'on'

                if preferred:
                    other_links = db.session.scalars(
                        db.select(SupplierProduct).where(
                            SupplierProduct.productId == product.id
                        )
                    ).all()

                    for other in other_links:
                        other.isPrefered = False

                if not link:
                    link = SupplierProduct(
                        supplierId=supplier.supplierID,
                        productId=product.id
                    )

                link.unitCost = cost
                link.minimumOrderQuantity = minimum
                link.leadTimeDays = lead
                link.isPrefered = preferred
                link.lastPriceUpdate = datetime.now()

                db.session.add(link)
                flash('Supplier product saved.', 'success')

            elif action == 'remove_product':
                supplier_id = int(request.form['supplier_id'])
                product_id = int(request.form['product_id'])

                link = db.session.scalar(
                    db.select(SupplierProduct).where(
                        SupplierProduct.supplierId == supplier_id,
                        SupplierProduct.productId == product_id
                    )
                )

                if not link:
                    raise ValueError('Supplier product link not found.')

                db.session.delete(link)
                flash('Product removed from supplier.', 'success')

            else:
                raise ValueError('Unknown supplier action.')

            db.session.commit()

        except (ValueError, KeyError, InvalidOperation) as exc:
            db.session.rollback()
            flash(str(exc) or 'Invalid supplier information.', 'danger')

        except Exception:
            db.session.rollback()
            app.logger.exception('Supplier management save failed')
            flash(
                'Unable to save changes. Check the server log.',
                'danger'
            )

        return redirect(url_for('supplier_management'))

    # RETRIEVE SUPPLIERS
    suppliers = db.session.scalars(
        db.select(Supplier).order_by(Supplier.supplierName)
    ).all()

    # RETRIEVE PRODUCTS
    products = db.session.scalars(
        db.select(Product).order_by(Product.productName)
    ).all()

    # RETRIEVE SUPPLIER PRODUCT LINKS
    links = db.session.scalars(
        db.select(SupplierProduct).order_by(SupplierProduct.unitCost)
    ).all()

    # RETRIEVE INVENTORY
    inventory_rows = db.session.scalars(
        db.select(Inventory)
    ).all()

    # RETRIEVE REORDER RECOMMENDATIONS
    recommendations = db.session.scalars(
        db.select(ReorderRecommendation).where(
            ReorderRecommendation.status.in_(['pending', 'approved'])
        ).order_by(
            ReorderRecommendation.recommendedOrderDate
        )
    ).all()

    # GROUP PRODUCTS BY SUPPLIER
    links_by_supplier = {}
    comparisons = {}

    for link in links:
        links_by_supplier.setdefault(
            link.supplierId, []
        ).append(link)

        comparisons.setdefault(
            link.productId, []
        ).append(link)

    # ONLY COMPARE PRODUCTS WITH MULTIPLE SUPPLIERS
    comparisons = {
        product_id: offers
        for product_id, offers in comparisons.items()
        if len(offers) >= 2
    }

    # LOW STOCK ALERTS
    low_stock = [
        stock for stock in inventory_rows
        if stock.quantityOnHand <= stock.reorderThreshold
    ]

    # DUE REORDER RECOMMENDATIONS
    today = datetime.now().date()

    due_recommendations = [
        recommendation for recommendation in recommendations
        if recommendation.recommendedOrderDate.date() <= today
    ]

    return render_template(
        'supplier_management.html',
        suppliers=suppliers,
        products=products,
        links_by_supplier=links_by_supplier,
        comparisons=comparisons,
        low_stock=low_stock,
        recommendations=recommendations,
        due_recommendations=due_recommendations,
        today=today,
        linked_products=len(links)
    )


if __name__ == '__main__':
    debug_enabled = os.environ.get('FLASK_DEBUG', '0').strip().lower() in ('1', 'true', 'yes', 'on')
    with app.app_context():
        #db.drop_all()
        #print("All table were dropped")
        #db.create_all()
        print("All tables were created")
    app.run(debug=debug_enabled)
