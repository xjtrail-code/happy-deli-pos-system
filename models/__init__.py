"""Database models exported for routes, commands, and tests."""

from .database import db
from .users import PERMISSIONS, UserPermission, User
from .catalog import Category, Product, Inventory, InventoryAdjustment, LowStockAlert
from .sales import Transaction, TransactionItem
from .purchasing import (
    PurchaseReceipt,
    PurchaseReceiptItem,
    Supplier,
    SupplierProduct,
    DemandForecast,
    ReorderRecommendation,
)
from .settings import BusinessInfo
