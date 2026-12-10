from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
import json

from flask import Blueprint, abort, current_app, g, render_template, request

from models import Inventory, Product, SupplierProduct, Transaction, TransactionItem, db
from security import login_required
from stock_alerts import notify_stock_alerts, track_stock_alert


pos_bp = Blueprint('pos', __name__)


@pos_bp.route('/pos')
@login_required(permission='pos')
def pos():
    return render_template('pos.html')


@pos_bp.route('/product-lookup/<barcode>')
@login_required()
def product_lookup(barcode):
    if not any(g.user.has_permission(p) for p in ('pos', 'inventory', 'products')):
        abort(403)
    product = db.session.scalar(db.select(Product).where(Product.barcode == barcode))

    if product:
        supplier_link = next(
            (sp for sp in sorted(product.supplierProducts, key=lambda sp: not sp.isPrefered)),
            None,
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
            'quantity': product.inventory.quantityOnHand if product.inventory else 0,
        }

    return {'found': False}


@pos_bp.post('/complete-sale')
@login_required(permission='pos')
def complete_sale():
    cents = Decimal('0.01')

    try:
        cart = json.loads(request.form.get('cart', '[]'))
        payment_method = request.form.get('payment_method', '').strip().lower()

        # The POS currently sends "card"; Transaction stores credit or debit.
        if payment_method == 'card':
            payment_method = 'credit'

        if payment_method not in ('cash', 'credit', 'debit'):
            return {'success': False, 'error': 'Please select Cash, Credit or Debit.'}, 400

        if not isinstance(cart, list) or not cart:
            return {'success': False, 'error': 'Your cart is empty.'}, 400

        quantities = {}
        for item in cart:
            barcode = str(item['barcode'])
            quantity = int(item['quantity'])
            if quantity <= 0:
                return {'success': False, 'error': 'Invalid quantity.'}, 400
            quantities[barcode] = quantities.get(barcode, 0) + quantity

        subtotal = Decimal('0.00')
        tax_amount = Decimal('0.00')
        items = []
        pending_alerts = []

        for barcode, quantity in quantities.items():
            product = db.session.scalar(
                db.select(Product).where(Product.barcode == barcode, Product.isActive.is_(True))
            )
            if product is None:
                db.session.rollback()
                return {'success': False, 'error': f'Product {barcode} not found.'}, 400

            # Lock the stock row so two registers can't oversell the same item.
            stock = db.session.scalar(
                db.select(Inventory).where(Inventory.productId == product.id).with_for_update()
            )
            if stock is None or stock.quantityOnHand < quantity:
                db.session.rollback()
                return {'success': False, 'error': f'Not enough stock for {product.productName}.'}, 400

            old_qty = stock.quantityOnHand
            stock.quantityOnHand -= quantity
            stock.lastUpdated = datetime.now()
            pending_alerts.append(track_stock_alert(product, stock, old_qty))

            # Cost comes from the preferred supplier; 0.00 if none is set up yet.
            supplier_product = db.session.scalar(
                db.select(SupplierProduct)
                .where(SupplierProduct.productId == product.id)
                .order_by(SupplierProduct.isPrefered.desc(), SupplierProduct.unitCost)
            )
            unit_cost = supplier_product.unitCost if supplier_product else Decimal('0.00')

            line_total = (product.sellingPrice * quantity).quantize(cents, rounding=ROUND_HALF_UP)
            subtotal += line_total
            tax_amount += (line_total * product.taxRate).quantize(cents, rounding=ROUND_HALF_UP)

            items.append(
                TransactionItem(
                    product=product,
                    quantity=quantity,
                    unitPrice=product.sellingPrice,
                    unitCost=unit_cost,
                    lineTotal=line_total,
                )
            )

        total = subtotal + tax_amount
        transaction = Transaction(
            userId=g.user.id,
            paymentMethod=payment_method,
            subtotal=subtotal,
            taxAmount=tax_amount,
            totalAmount=total,
            status='completed',
            items=items,
        )
        db.session.add(transaction)
        db.session.commit()
        notify_stock_alerts(pending_alerts)

        return {'success': True, 'sale_id': transaction.transactionID, 'total': float(total),
            'alerts': [event for event in pending_alerts if event]}

    except (ValueError, TypeError, KeyError):
        db.session.rollback()
        return {'success': False, 'error': 'Invalid transaction data.'}, 400

    except Exception:
        db.session.rollback()
        current_app.logger.exception('Sale failed')
        return {'success': False, 'error': 'Unable to complete sale.'}, 500
