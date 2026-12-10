from datetime import datetime

from sqlalchemy import CheckConstraint

from .database import db


class Category(db.Model):
    __tablename__ = 'categories'

    id = db.Column(db.Integer, primary_key=True)
    categoryName = db.Column(db.String(100), unique=True, nullable=False)
    description = db.Column(db.Text, nullable=True)

    products = db.relationship('Product', backref='category', lazy=True)

    def __repr__(self):
        return self.categoryName


class Product(db.Model):
    __tablename__ = 'products'

    id = db.Column(db.Integer, primary_key=True)
    categoryId = db.Column(db.Integer, db.ForeignKey('categories.id'), nullable=False, index=True)
    barcode = db.Column(db.String(50), unique=True, nullable=False, index=True)
    productName = db.Column(db.String(150), nullable=False, index=True)
    description = db.Column(db.Text, nullable=True)
    sellingPrice = db.Column(db.Numeric(10, 2), nullable=False)
    taxRate = db.Column(db.Numeric(5, 4), nullable=False)
    isActive = db.Column(db.Boolean, default=True, nullable=False, index=True)

    __table_args__ = (
        CheckConstraint('"sellingPrice" >= 0', name='check_selling_price_positive'),
        CheckConstraint('"taxRate" >= 0', name='check_tax_rate_positive'),
    )

    inventory = db.relationship('Inventory', backref='product', uselist=False, lazy=True)
    inventoryAdjustments = db.relationship('InventoryAdjustment', backref='product', lazy=True)
    transactionItems = db.relationship('TransactionItem', backref='product', lazy=True)
    supplierProducts = db.relationship('SupplierProduct', backref='product', lazy=True)
    demandForecasts = db.relationship('DemandForecast', backref='product', lazy=True)
    reorderRecommendations = db.relationship('ReorderRecommendation', backref='product', lazy=True)
    lowStockAlerts = db.relationship('LowStockAlert', backref='product', lazy=True)

    def __repr__(self):
        return self.productName


class Inventory(db.Model):
    __tablename__ = 'inventory'

    id = db.Column(db.Integer, primary_key=True)
    productId = db.Column(db.Integer, db.ForeignKey('products.id'), unique=True, nullable=False)
    quantityOnHand = db.Column(db.Integer, nullable=False, index=True)
    reorderThreshold = db.Column(db.Integer, nullable=False, index=True)
    reorderQuantity = db.Column(db.Integer, nullable=False)
    lastUpdated = db.Column(db.DateTime, nullable=False, default=datetime.now)

    __table_args__ = (
        CheckConstraint('"quantityOnHand" >= 0', name='check_quantity_on_hand_positive'),
        CheckConstraint('"reorderThreshold" >= 0', name='check_reorder_threshold_positive'),
        CheckConstraint('"reorderQuantity" >= 0', name='check_reorder_quantity_positive'),
    )


class InventoryAdjustment(db.Model):
    __tablename__ = 'inventory_adjustments'

    adjustmentID = db.Column(db.Integer, primary_key=True)
    productId = db.Column(db.Integer, db.ForeignKey('products.id'), nullable=False, index=True)
    userId = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    quantityChanged = db.Column(db.Integer, nullable=False)
    adjustmentType = db.Column(db.Enum('addition', 'removal', 'correction', 'damage', 'loss', 'expiration', name='adjustment_type'), nullable=False, index=True)
    reason = db.Column(db.Text, nullable=True)
    createdDate = db.Column(db.DateTime, nullable=False, default=datetime.now, index=True)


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
