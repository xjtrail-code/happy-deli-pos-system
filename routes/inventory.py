from datetime import datetime

from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, url_for
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import contains_eager

from models import Category, Inventory, InventoryAdjustment, Product, User, db
from security import login_required
from stock_alerts import notify_stock_alerts, track_stock_alert


inventory_bp = Blueprint('inventory', __name__)

ADJUSTMENT_TYPES = InventoryAdjustment.__table__.c.adjustmentType.type.enums


def adjustment_direction(kind):
    """'up' = can only raise stock, 'down' = can only lower it, 'any' = either."""
    return {'addition': 'up', 'correction': 'any'}.get(kind, 'down')


@inventory_bp.route('/inventory')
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
    summary = {'total': total, 'out': out_count, 'low': low_count, 'in_stock': total - out_count}

    if q:
        base = base.where(
            db.or_(
                Product.productName.icontains(q, autoescape=True),
                Product.barcode.icontains(q, autoescape=True),
                Category.categoryName.icontains(q, autoescape=True),
            )
        )
    if stock == 'out':
        base = base.where(qty == 0)
    elif stock == 'low':
        base = base.where(qty > 0, qty <= Inventory.reorderThreshold)

    query = (
        base.options(contains_eager(Product.inventory), contains_eager(Product.category))
        .order_by(Product.productName)
    )
    pagination = db.paginate(query, page=page_num, per_page=25, error_out=False)

    return render_template(
        'inventory.html',
        pagination=pagination,
        summary=summary,
        q=q,
        stock=stock,
        adjustment_types=[(t, adjustment_direction(t)) for t in ADJUSTMENT_TYPES],
    )


@inventory_bp.post('/inventory/receive')
@login_required(permission='inventory')
def receive_inventory_stock():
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
        inv = Inventory(productId=product.id, quantityOnHand=0, reorderThreshold=0, reorderQuantity=0)
        db.session.add(inv)

    old_qty = inv.quantityOnHand
    inv.quantityOnHand += units
    inv.lastUpdated = datetime.now()
    track_stock_alert(product, inv, old_qty)

    db.session.add(
        InventoryAdjustment(
            productId=product.id,
            userId=g.user.id,
            quantityChanged=units,
            adjustmentType='addition',
            reason='Stock received via inventory page',
        )
    )
    db.session.commit()
    return redirect(url_for('inventory.inventory', stock_added=1))


@inventory_bp.get('/inventory/history')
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
        .order_by(InventoryAdjustment.createdDate.desc(), InventoryAdjustment.adjustmentID.desc())
        .limit(limit + 1)  # one extra row tells us whether the list was cut off
    ).all()

    return {
        'truncated': len(rows) > limit,
        'items': [
            {
                'username': r.username,
                'quantity_changed': r.quantityChanged,
                'adjustment_type': r.adjustmentType,
                'reason': r.reason or '',
                'date': r.createdDate.strftime('%m/%d/%Y %I:%M %p'),
            }
            for r in rows[:limit]
        ],
    }


@inventory_bp.post('/inventory/adjust')
@login_required(permission='inventory')
def adjust_inventory():
    def back():
        return redirect(
            url_for(
                'inventory.inventory',
                q=request.form.get('q') or None,
                stock=request.form.get('stock') or None,
                page=request.form.get('page', type=int),
            )
        )

    try:
        product_id = int(request.form.get('product_id', ''))
    except ValueError:
        abort(400, description='No product selected.')

    new_name = request.form.get('product_name', '').strip()
    qty_raw = request.form.get('new_quantity', '').strip()
    kind = request.form.get('adjustment_type', '').strip()
    reason = request.form.get('reason', '').strip()

    try:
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

        # One JOIN loads the product and locks its stock row.
        row = db.session.execute(
            db.select(Product, Inventory)
            .select_from(Product)
            .join(Inventory, Inventory.productId == Product.id)
            .where(Product.id == product_id, Product.isActive.is_(True))
            .with_for_update(of=Inventory)
        ).first()
        if row is None:
            product = db.session.get(Product, product_id)
            if product is None or not product.isActive:
                abort(404)
            inv = Inventory(productId=product.id, quantityOnHand=0, reorderThreshold=0, reorderQuantity=0)
            db.session.add(inv)
        else:
            product, inv = row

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

        parts = []
        event = None
        if renamed:
            product.productName = new_name
            parts.append('name updated')
        if delta:
            inv.quantityOnHand = new_qty
            inv.lastUpdated = datetime.now()
            event = track_stock_alert(product, inv, old_qty)
            db.session.add(
                InventoryAdjustment(
                    productId=product.id,
                    userId=g.user.id,
                    quantityChanged=delta,
                    adjustmentType=kind,
                    reason=reason or None,
                )
            )
            parts.append(f'quantity {old_qty:,} → {new_qty:,} ({kind})')

        db.session.commit()
        notify_stock_alerts([event])
        if event:
            state = "OUT OF STOCK" if event["kind"] == "out" else "LOW STOCK"
            flash(f'Alert: {event["name"]} is now {state} ({event["qty"]} left, reorder level {event["threshold"]}).', "warning")
        flash(f'{product.productName}: ' + ' and '.join(parts) + '.', 'success')

    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), 'danger')
    except IntegrityError:
        db.session.rollback()
        current_app.logger.exception('Inventory adjustment failed')
        flash('Could not save the adjustment because of a database conflict. Nothing was changed.', 'danger')

    return back()
