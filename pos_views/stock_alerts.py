import os
import smtplib
import ssl
import threading
from datetime import datetime
from email.message import EmailMessage

from flask import current_app, url_for

from models import db, LowStockAlert, User


def send_email(app, recipients, subject, body):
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
        # The background thread does not inherit the request's Flask context.
        app = current_app._get_current_object()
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
                send_email(app, recipients, subject, body)
            except (smtplib.SMTPException, OSError):
                app.logger.error('Stock alert email delivery failed.')

        threading.Thread(target=deliver, daemon=True).start()
    except Exception:
        current_app.logger.exception('Stock alert notification failed')
