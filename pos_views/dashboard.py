from decimal import Decimal

from flask import render_template, request

from models import db, Inventory, Transaction
from pos_views.security import login_required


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
