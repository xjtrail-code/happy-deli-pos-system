from datetime import date, datetime, timedelta
from decimal import Decimal

from flask import Blueprint, render_template, request

from models import Inventory, Transaction, db
from security import login_required

dashboard_bp = Blueprint('dashboard', __name__)


def _resolve_dashboard_period(args):
    """Return (period, start_date, end_date) from query args."""
    today = date.today()
    period = args.get('period', '7')

    if period == 'today':
        return period, today, today
    if period == '30':
        return period, today - timedelta(days=29), today
    if period == 'month':
        return period, today.replace(day=1), today
    if period == 'custom':
        try:
            start_date = date.fromisoformat(args['start_date'])
            end_date = date.fromisoformat(args['end_date'])
            if start_date <= end_date <= today:
                return period, start_date, end_date
        except (ValueError, KeyError):
            pass

    return '7', today - timedelta(days=6), today


def _build_daily_series(transactions, start_date, end_date):
    """Build daily chart labels and totals across [start_date, end_date]."""
    labels = []
    values = []
    current_day = start_date
    while current_day <= end_date:
        daily_total = sum(
            t.totalAmount for t in transactions if t.transactionDate.date() == current_day
        )
        labels.append(current_day.strftime('%m/%d'))
        values.append(round(float(daily_total), 2))
        current_day += timedelta(days=1)
    return labels, values


@dashboard_bp.route('/admin-dashboard')
@login_required('admin')
def admin_dashboard():
    period, start_date, end_date = _resolve_dashboard_period(request.args)
    start_of_day = datetime.combine(start_date, datetime.min.time())
    end_of_day = datetime.combine(end_date + timedelta(days=1), datetime.min.time())

    recent_transactions = db.session.scalars(
        db.select(Transaction)
        .where(Transaction.status == 'completed')
        .where(Transaction.transactionDate >= start_of_day)
        .where(Transaction.transactionDate < end_of_day)
        .order_by(Transaction.transactionDate.asc())
    ).all()

    todays_sales = round(float(sum(t.totalAmount for t in recent_transactions)), 2)
    todays_transactions = len(recent_transactions)

    period_days = (end_date - start_date).days + 1
    previous_end = start_date - timedelta(days=1)
    previous_start = previous_end - timedelta(days=period_days - 1)

    previous_sales = db.session.scalar(
        db.select(db.func.sum(Transaction.totalAmount))
        .where(Transaction.status == 'completed')
        .where(Transaction.transactionDate >= datetime.combine(previous_start, datetime.min.time()))
        .where(Transaction.transactionDate < datetime.combine(start_date, datetime.min.time()))
    ) or Decimal('0.00')

    if previous_sales > 0:
        sales_change = round(
            float((Decimal(str(todays_sales)) - previous_sales) / previous_sales * Decimal('100')),
            1,
        )
    else:
        sales_change = None

    total_revenue = Decimal('0.00')
    total_cost = Decimal('0.00')
    for transaction in recent_transactions:
        for item in transaction.items:
            quantity = int(item.quantity or 0)
            total_revenue += item.lineTotal or Decimal('0.00')
            total_cost += (item.unitCost or Decimal('0.00')) * quantity

    profit_margin = (
        float((total_revenue - total_cost) / total_revenue * Decimal('100'))
        if total_revenue > 0 else None
    )

    sales_labels, sales_data = _build_daily_series(recent_transactions, start_date, end_date)
    cash_sales = round(float(sum(t.totalAmount for t in recent_transactions if t.paymentMethod == 'cash')), 2)
    card_sales = round(
        float(sum(t.totalAmount for t in recent_transactions if t.paymentMethod in ('credit', 'debit'))),
        2,
    )

    low_stock_alerts = db.session.scalar(
        db.select(db.func.count(Inventory.id)).where(Inventory.quantityOnHand <= Inventory.reorderThreshold)
    ) or 0

    low_stock_products = db.session.scalars(
        db.select(Inventory)
        .join(Inventory.product)
        .where(Inventory.quantityOnHand <= Inventory.reorderThreshold)
        .order_by(Inventory.quantityOnHand.asc(), Inventory.productId.asc())
        .limit(5)
    ).all()

    latest_transactions = sorted(
        recent_transactions,
        key=lambda transaction: transaction.transactionDate,
        reverse=True,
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
        sales_change=sales_change,
    )
