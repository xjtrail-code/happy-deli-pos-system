from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()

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

from models.users import User, UserPermission  # noqa: E402
from models.catalog import Category, Product, Inventory, InventoryAdjustment  # noqa: E402
from models.sales import Transaction, TransactionItem  # noqa: E402
from models.purchasing import (  # noqa: E402
    Supplier,
    SupplierProduct,
    PurchaseReceipt,
    PurchaseReceiptItem,
    DemandForecast,
    ReorderRecommendation,
    LowStockAlert,
)
from models.settings import BusinessInfo  # noqa: E402

__all__ = [
    'db',
    'PERMISSIONS',
    'User',
    'UserPermission',
    'Category',
    'Product',
    'Inventory',
    'InventoryAdjustment',
    'Transaction',
    'TransactionItem',
    'Supplier',
    'SupplierProduct',
    'PurchaseReceipt',
    'PurchaseReceiptItem',
    'DemandForecast',
    'ReorderRecommendation',
    'LowStockAlert',
    'BusinessInfo',
]
