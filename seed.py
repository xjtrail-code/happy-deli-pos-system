from decimal import Decimal
import os

from models import Category, Inventory, Product, User, db

# ---------------------------------------------------------------------------
# TEMPORARY SEED DATA - remove this module once you no longer want starter
# users/products populated on startup.
# ---------------------------------------------------------------------------
SEED_USERS = [
    # (email, username, firstName, lastName, role)
    ('admin@example.com', 'owner', 'Ada', 'Admin', 'admin'),
    ('cashier@example.com', 'cashier', 'Casey', 'Cashier', 'cashier'),
]

SEED_PRODUCTS = [
    # (category, barcode, productName, sellingPrice, quantityOnHand, reorderThreshold, reorderQuantity)
    ('Dairy & Eggs', '012345678901', 'Whole Milk 1 Gal', '3.99', 40, 10, 30),
    ('Dairy & Eggs', '012345678902', 'Large Eggs 12ct', '4.29', 55, 15, 40),
    ('Bakery', '012345678903', 'White Bread Loaf', '2.49', 35, 10, 30),
    ('Dairy & Eggs', '012345678904', 'Butter Unsalted 1 lb', '4.99', 30, 8, 20),
    ('Dairy & Eggs', '012345678905', 'Cheddar Cheese 8 oz', '3.79', 28, 8, 20),
]


def seed_database():
    """Populate a freshly created database with starter users and products."""
    password = os.environ.get('SEED_PASSWORD')
    if not password or len(password) < 12:
        raise SystemExit('Set SEED_PASSWORD (12+ characters) in your .env before starting the app.')

    for email, username, first_name, last_name, role in SEED_USERS:
        user = User(
            email=email,
            username=username,
            firstName=first_name,
            lastName=last_name,
            role=role,
        )
        user.set_password(password)
        db.session.add(user)

    categories = {}
    for category, barcode, name, price, qty, threshold, reorder_qty in SEED_PRODUCTS:
        if category not in categories:
            categories[category] = Category(categoryName=category)

        product = Product(
            barcode=barcode,
            productName=name,
            sellingPrice=Decimal(price),
            taxRate=Decimal('0.0635'),
            category=categories[category],
        )
        product.inventory = Inventory(
            quantityOnHand=qty,
            reorderThreshold=threshold,
            reorderQuantity=reorder_qty,
        )
        db.session.add(product)

    db.session.commit()
