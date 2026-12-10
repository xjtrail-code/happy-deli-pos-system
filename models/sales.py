from datetime import datetime

from sqlalchemy import CheckConstraint

from .database import db


class Transaction(db.Model):
    __tablename__ = 'transactions'

    transactionID = db.Column(db.Integer, primary_key=True)
    userId = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    transactionDate = db.Column(db.DateTime, nullable=False, default=datetime.now, index=True)
    paymentMethod = db.Column(db.Enum('cash', 'credit', 'debit', name='payment_method'), nullable=False, index=True)
    subtotal = db.Column(db.Numeric(10, 2), nullable=False)
    taxAmount = db.Column(db.Numeric(10, 2), nullable=False)
    totalAmount = db.Column(db.Numeric(10, 2), nullable=False)
    status = db.Column(db.Enum('completed', 'voided', 'refunded', name='transaction_status'), nullable=False, index=True)

    __table_args__ = (
        CheckConstraint('subtotal >= 0', name='check_subtotal_positive'),
        CheckConstraint('"taxAmount" >= 0', name='check_tax_amount_positive'),
        CheckConstraint('"totalAmount" >= 0', name='check_total_amount_positive'),
    )

    items = db.relationship('TransactionItem', backref='transaction', lazy=True)


class TransactionItem(db.Model):
    __tablename__ = 'transactions_items'

    id = db.Column(db.Integer, primary_key=True)
    transactionId = db.Column(db.Integer, db.ForeignKey('transactions.transactionID'), nullable=False, index=True)
    productId = db.Column(db.Integer, db.ForeignKey('products.id'), nullable=False, index=True)
    quantity = db.Column(db.Integer, nullable=False)
    unitPrice = db.Column(db.Numeric(10, 2), nullable=False)
    unitCost = db.Column(db.Numeric(10, 2), nullable=False)
    lineTotal = db.Column(db.Numeric(10, 2), nullable=False)

    __table_args__ = (
        CheckConstraint('quantity >= 1', name='check_transaction_quantity'),
        CheckConstraint('"unitPrice" >= 0', name='check_unit_price_positive'),
        CheckConstraint('"unitCost" >= 0', name='check_unit_cost_positive'),
        CheckConstraint('"lineTotal" >= 0', name='check_line_total_positive'),
    )
