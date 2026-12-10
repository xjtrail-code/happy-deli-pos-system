from datetime import datetime
from decimal import Decimal, InvalidOperation

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for
from sqlalchemy.exc import IntegrityError

from models import (
    Inventory,
    InventoryAdjustment,
    Product,
    PurchaseReceipt,
    PurchaseReceiptItem,
    ReorderRecommendation,
    Supplier,
    SupplierProduct,
    Transaction,
    db,
)
from security import login_required
from stock_alerts import track_stock_alert


purchasing_bp = Blueprint('purchasing', __name__)


def _preferred_offer(product_id):
    return db.session.scalar(
        db.select(SupplierProduct)
        .where(SupplierProduct.productId == product_id)
        .order_by(SupplierProduct.isPrefered.desc(), SupplierProduct.unitCost, SupplierProduct.id)
    )


def _active_recommendation(product_id):
    return db.session.scalar(
        db.select(ReorderRecommendation).where(
            ReorderRecommendation.productId == product_id,
            ReorderRecommendation.status.in_(['pending', 'approved', 'ordered']),
        )
    )


def _recommended_quantity(stock, offer):
    return max(
        stock.reorderQuantity,
        stock.reorderThreshold + 1 - stock.quantityOnHand,
        offer.minimumOrderQuantity if offer else 1,
    )


@purchasing_bp.route('/purchase-receipts', methods=['GET', 'POST'])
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

            receipt_record = PurchaseReceipt(
                supplier_id=supplier.supplierID,
                reference=reference,
                user_id=g.user.id,
            )
            db.session.add(receipt_record)

            for product_id, quantity, cost in zip(products, quantities, costs):
                product = db.get_or_404(Product, int(product_id))
                quantity = int(quantity)
                cost = Decimal(cost)
                if (
                    not product.isActive
                    or not 1 <= quantity <= 1_000_000
                    or not cost.is_finite()
                    or not 0 <= cost <= Decimal('99999999.99')
                    or cost != cost.quantize(Decimal('0.01'))
                ):
                    raise ValueError(
                        'Use active products, positive whole quantities, '
                        'and nonnegative costs with at most two decimal places.'
                    )
                receipt_record.items.append(
                    PurchaseReceiptItem(product_id=product.id, quantity=quantity, unit_cost=cost)
                )
                stock = db.session.scalar(
                    db.select(Inventory).where(Inventory.productId == product.id).with_for_update()
                )
                if stock is None:
                    stock = Inventory(productId=product.id, quantityOnHand=0, reorderThreshold=0, reorderQuantity=0)
                    db.session.add(stock)
                old_qty = stock.quantityOnHand
                stock.quantityOnHand += quantity
                stock.lastUpdated = datetime.now()
                track_stock_alert(product, stock, old_qty)
                db.session.add(
                    InventoryAdjustment(
                        productId=product.id,
                        userId=g.user.id,
                        quantityChanged=quantity,
                        adjustmentType='addition',
                        reason=f'Supplier receipt: {reference}',
                    )
                )
            db.session.commit()
            flash('Supplier receipt saved and inventory updated.', 'success')
            return redirect(url_for('purchasing.purchase_receipts'))
        except (ValueError, InvalidOperation):
            db.session.rollback()
            flash('Check the receipt reference, product lines, quantities and unit costs. No stock was received.', 'danger')
        except IntegrityError:
            db.session.rollback()
            flash('This supplier receipt reference is already recorded. No stock was received.', 'danger')

    page = db.paginate(
        db.select(PurchaseReceipt).order_by(PurchaseReceipt.received_at.desc(), PurchaseReceipt.id.desc()),
        per_page=25,
    )
    return render_template(
        'purchase_receipts.html',
        page=page,
        suppliers=db.session.scalars(db.select(Supplier).order_by(Supplier.supplierName)).all(),
        products=db.session.scalars(
            db.select(Product).where(Product.isActive.is_(True)).order_by(Product.productName)
        ).all(),
    )


@purchasing_bp.route('/receipts')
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


@purchasing_bp.route('/receipts/<int:transaction_id>')
@login_required(permission='receipts')
def receipt(transaction_id):
    transaction = db.get_or_404(Transaction, transaction_id)
    return render_template('receipt.html', transaction=transaction)


@purchasing_bp.route('/reorder-recommendations', methods=['GET', 'POST'])
@login_required(permission='reorders')
def reorder_recommendation():
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'generate_one':
            stock = db.session.scalar(
                db.select(Inventory)
                .join(Product)
                .where(Inventory.productId == request.form.get('product_id', type=int), Product.isActive.is_(True))
            )
            if stock is None:
                abort(404)
            existing = _active_recommendation(stock.productId)
            offer = _preferred_offer(stock.productId)
            if existing:
                flash('This product already has an active recommendation.', 'warning')
            elif stock.quantityOnHand > stock.reorderThreshold:
                flash('This product is above its reorder threshold.', 'warning')
            else:
                db.session.add(
                    ReorderRecommendation(
                        productId=stock.productId,
                        supplierId=offer.supplierId if offer else None,
                        recommendedQuantity=_recommended_quantity(stock, offer),
                        recommendedOrderDate=datetime.now(),
                        estimatedUnitCost=offer.unitCost if offer else None,
                        status='pending',
                    )
                )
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
            transitions = {
                'approve': ('pending', 'approved'),
                'order': ('approved', 'ordered'),
                'complete': ('ordered', 'completed'),
            }
            if action == 'cancel' and recommendation.status in ('pending', 'approved'):
                recommendation.status = 'cancelled'
            elif action in transitions and recommendation.status == transitions[action][0]:
                if action == 'order' and recommendation.supplierId is None:
                    offer = _preferred_offer(recommendation.productId)
                    if not offer:
                        flash('Link this product to a supplier before marking it ordered.', 'warning')
                        return redirect(url_for('purchasing.reorder_recommendation'))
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
        return redirect(url_for('purchasing.reorder_recommendation'))

    recommendations = db.session.scalars(
        db.select(ReorderRecommendation).order_by(
            ReorderRecommendation.createdDate.desc(),
            ReorderRecommendation.id.desc(),
        )
    ).all()
    product = (
        db.session.get(Product, request.args.get('product_id', type=int))
        if request.args.get('product_id')
        else None
    )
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
    return render_template(
        'reorder_recommendations.html',
        recommendations=recommendations,
        product=product,
        supplier=offer.supplier if offer else None,
        eligible_products=eligible_products,
    )
