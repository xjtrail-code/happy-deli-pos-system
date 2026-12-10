from datetime import datetime

from werkzeug.security import check_password_hash, generate_password_hash

from .database import db


PERMISSIONS = {
    'pos': 'POS / Checkout',
    'inventory': 'Inventory (view and receive stock)',
    'products': 'Add, edit and delete products',
    'reports': 'Reports / Analytics',
    'suppliers': 'Supplier Management',
    'reorders': 'Reorder Recommendations',
    'receipts': 'View customer and supplier receipts; print sales receipts',
    'purchase_receipts': 'Record supplier receipts and receive stock',
}


class UserPermission(db.Model):
    __tablename__ = 'user_permissions'
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), primary_key=True)
    permission = db.Column(db.String(30), primary_key=True)
    allowed = db.Column(db.Boolean, nullable=False)


class User(db.Model):
    __tablename__ = 'users'

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(100), unique=True, nullable=False)
    username = db.Column(db.String(50), unique=True, nullable=False) #username was updated
    passwordHash = db.Column(db.String(255), nullable=False)
    firstName = db.Column(db.String(50), nullable=False)
    lastName = db.Column(db.String(50), nullable=False)
    role = db.Column(db.String(20), nullable=False, index=True)
    isActive = db.Column(db.Boolean, default=True, nullable=False, index=True)
    dateCreated = db.Column(db.DateTime, nullable=False, default=datetime.now)

    inventoryAdjustments = db.relationship('InventoryAdjustment', backref='user', lazy=True)
    transactions = db.relationship('Transaction', backref='user', lazy=True)
    permissions = db.relationship('UserPermission', cascade='all, delete-orphan', lazy=True)

    def has_permission(self, permission):
        if not self.isActive or permission not in PERMISSIONS:
            return False
        if self.role == 'admin' or permission == 'pos':
            return True
        for override in self.permissions:
            if override.permission == permission:
                return override.allowed
        return False

    def set_password(self, password):
        self.passwordHash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.passwordHash, password)

    def __repr__(self):
        return self.firstName + ' ' + self.lastName + ': ' + self.role
