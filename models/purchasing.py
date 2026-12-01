from datetime import datetime
from sqlalchemy import CheckConstraint

from models import db


class PurchaseReceipt(db.Model):
    __tablename__ = 'purchase_receipts'
    id = db.Column(db.Integer, primary_key=True)
    supplier_id = db.Column(db.Integer, db.ForeignKey('suppliers.supplierID'), nullable=False)
    reference = db.Column(db.String(100), nullable=False)
    received_at = db.Column(db.DateTime, nullable=False, default=datetime.now)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    supplier = db.relationship('Supplier')
    user = db.relationship('User')
    items = db.relationship('PurchaseReceiptItem', cascade='all, delete-orphan')
    __table_args__ = (db.UniqueConstraint('supplier_id', 'reference'),)

    @property
    def total(self):
        return sum(item.quantity * item.unit_cost for item in self.items)


class PurchaseReceiptItem(db.Model):
    __tablename__ = 'purchase_receipt_items'
    id = db.Column(db.Integer, primary_key=True)
    receipt_id = db.Column(db.Integer, db.ForeignKey('purchase_receipts.id'), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey('products.id'), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    unit_cost = db.Column(db.Numeric(10, 2), nullable=False)
    product = db.relationship('Product')
    __table_args__ = (db.CheckConstraint('quantity > 0'), db.CheckConstraint('unit_cost >= 0'))


class Supplier(db.Model):
    __tablename__ = 'suppliers'

    supplierID = db.Column(db.Integer, primary_key=True)
    supplierName = db.Column(db.String(150), nullable=False, index=True)
    contactName = db.Column(db.String(100), nullable=True)
    phone = db.Column(db.String(30), nullable=True, index=True)
    email = db.Column(db.String(100), nullable=True, index=True)
    address = db.Column(db.String(255), nullable=True)
    city = db.Column(db.String(100), nullable=True)
    state = db.Column(db.String(50), nullable=True)
    reorderFreqDays = db.Column(db.Integer, nullable=False)
    createdDate = db.Column(db.DateTime, nullable=False, default=datetime.now)
    updateAt = db.Column(db.DateTime, nullable=True)

    __table_args__ = (
        CheckConstraint('"reorderFreqDays" >= 0', name='check_reorder_frequency'),
    )

    supplierProducts = db.relationship('SupplierProduct', backref='supplier', lazy=True)
    reorderRecommendations = db.relationship('ReorderRecommendation', backref='supplier', lazy=True)

    def __repr__(self):
        return self.supplierName


class SupplierProduct(db.Model):
    __tablename__ = 'supplier_products'

    id = db.Column(db.Integer, primary_key=True)
    supplierId = db.Column(db.Integer, db.ForeignKey('suppliers.supplierID'), nullable=False, index=True)
    productId = db.Column(db.Integer, db.ForeignKey('products.id'), nullable=False, index=True)
    unitCost = db.Column(db.Numeric(10, 2), nullable=False)
    minimumOrderQuantity = db.Column(db.Integer, nullable=False)
    leadTimeDays = db.Column(db.Integer, nullable=False)
    isPrefered = db.Column(db.Boolean, default=False, nullable=False)
    lastPriceUpdate = db.Column(db.DateTime, nullable=False)

    __table_args__ = (
        CheckConstraint('"unitCost" >= 0', name='check_supplier_unit_cost'),
        CheckConstraint('"minimumOrderQuantity" >= 1', name='check_minimum_order_quantity'),
        CheckConstraint('"leadTimeDays" >= 0', name='check_lead_time_days'),
    )


class DemandForecast(db.Model):
    __tablename__ = 'demand_forecasts'

    id = db.Column(db.Integer, primary_key=True)
    productId = db.Column(db.Integer, db.ForeignKey('products.id'), nullable=False, index=True)
    forecastDate = db.Column(db.DateTime, nullable=False, index=True)
    predictedDemand = db.Column(db.Numeric(10, 2), nullable=False)
    predictedDaysUntilLow = db.Column(db.Numeric(10, 2), nullable=False)
    confidenceScore = db.Column(db.Numeric(4, 3), nullable=False)
    generatedAt = db.Column(db.DateTime, nullable=False, default=datetime.now, index=True)

    __table_args__ = (
        CheckConstraint('"predictedDemand" >= 0', name='check_predicted_demand'),
        CheckConstraint('"predictedDaysUntilLow" >= 0', name='check_predicted_days'),
        CheckConstraint('"confidenceScore" >= 0 AND "confidenceScore" <= 1', name='check_confidence_score'),
    )


class ReorderRecommendation(db.Model):
    __tablename__ = 'reorder_recommendations'

    id = db.Column(db.Integer, primary_key=True)
    productId = db.Column(db.Integer, db.ForeignKey('products.id'), nullable=False, index=True)
    supplierId = db.Column(db.Integer, db.ForeignKey('suppliers.supplierID'), nullable=False, index=True)
    recommendedQuantity = db.Column(db.Integer, nullable=False)
    recommendedOrderDate = db.Column(db.DateTime, nullable=False, index=True)
    estimatedUnitCost = db.Column(db.Numeric(10, 2), nullable=False)
    status = db.Column(
        db.Enum('pending', 'approved', 'ordered', 'completed', 'cancelled', name='reorder_status'),
        nullable=False,
        index=True,
    )
    createdDate = db.Column(db.DateTime, nullable=False, default=datetime.now)

    __table_args__ = (
        CheckConstraint('"recommendedQuantity" >= 1', name='check_recommended_quantity'),
        CheckConstraint('"estimatedUnitCost" >= 0', name='check_estimated_unit_cost'),
    )


class LowStockAlert(db.Model):
    __tablename__ = 'low_stock_alerts'

    id = db.Column(db.Integer, primary_key=True)
    productId = db.Column(db.Integer, db.ForeignKey('products.id'), nullable=False, index=True)
    quantityAtAlert = db.Column(db.Integer, nullable=False)
    threshold = db.Column(db.Integer, nullable=False)
    status = db.Column(db.Enum('active', 'resolved', name='low_stock_status'), nullable=False, index=True)
    createdDate = db.Column(db.DateTime, nullable=False, default=datetime.now, index=True)
    resolvedAt = db.Column(db.DateTime, nullable=True)

    __table_args__ = (
        CheckConstraint('"quantityAtAlert" >= 0', name='check_quantity_at_alert'),
        CheckConstraint('"threshold" >= 0', name='check_threshold'),
    )
