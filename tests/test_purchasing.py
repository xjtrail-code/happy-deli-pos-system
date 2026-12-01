import unittest
import test_auth
from datetime import datetime
from decimal import Decimal
from app import app, db
from models import (Category, Product, Inventory, Supplier, SupplierProduct,
                    ReorderRecommendation, PurchaseReceipt, Transaction, TransactionItem,
                    User, UserPermission)


class PurchasingTests(unittest.TestCase):
    setUp = test_auth.AuthenticationTests.setUp
    tearDown = test_auth.AuthenticationTests.tearDown
    token = test_auth.AuthenticationTests.token
    login = test_auth.AuthenticationTests.login

    def seed(self):
        category = Category(categoryName='Test')
        self.product = Product(productName='Test milk', barcode='123', sellingPrice=5,
                               taxRate=0, category=category)
        self.product.inventory = Inventory(quantityOnHand=2, reorderThreshold=5, reorderQuantity=10)
        self.supplier = Supplier(supplierName='Test supplier', reorderFreqDays=7)
        db.session.add_all([self.product, self.supplier])
        db.session.flush()
        db.session.add(SupplierProduct(productId=self.product.id, supplierId=self.supplier.supplierID,
            unitCost=2, minimumOrderQuantity=12, leadTimeDays=2, lastPriceUpdate=datetime.now()))
        db.session.commit()
        self.login('admin')

    def post(self, route, **data):
        return self.client.post(route, data=dict(csrf_token=self.token(), **data))

    def test_generate_and_transitions(self):
        self.seed()
        preview = self.client.get(f'/reorder-recommendations?product_id={self.product.id}')
        self.assertIn(b'from <strong>Test supplier</strong>', preview.data)
        other_product = Product(productName='Test bread', barcode='456', sellingPrice=3,
                                taxRate=0, category=self.product.category)
        other_product.inventory = Inventory(quantityOnHand=1, reorderThreshold=5, reorderQuantity=10)
        db.session.add(other_product)
        db.session.commit()
        route = '/reorder-recommendations'
        picker = self.client.get(route)
        self.assertIn(b'Test milk (2 in stock)', picker.data)
        self.assertIn(b'Test bread (1 in stock)', picker.data)
        self.assertEqual(db.session.scalar(db.select(db.func.count(ReorderRecommendation.id))), 0)
        for _ in range(2):
            self.assertEqual(self.post(route, action='generate_one', product_id=self.product.id).status_code, 302)
        rows = db.session.scalars(db.select(ReorderRecommendation)).all()
        self.assertEqual(len(rows), 1)
        r = rows[0]
        self.assertEqual(r.productId, self.product.id)
        picker = self.client.get(route)
        self.assertNotIn(b'Test milk (2 in stock)', picker.data)
        self.assertIn(b'Test bread (1 in stock)', picker.data)
        self.assertEqual(r.recommendedQuantity, 12)
        self.assertEqual(self.post('/reorder-recommendations', action='order', recommendation_id=r.id).status_code, 400)
        for action, expected in [('approve', 'approved'), ('order', 'ordered'), ('complete', 'completed')]:
            self.assertEqual(self.post('/reorder-recommendations', action=action, recommendation_id=r.id).status_code, 302)
            self.assertEqual(r.status, expected)
        self.assertEqual(self.product.inventory.quantityOnHand, 2)
        page = self.client.get('/reorder-recommendations')
        self.assertEqual(page.status_code, 200)
        self.assertIn(b'<td>Test supplier</td>', page.data)
        self.assertIn(b'value="remove">Remove</button>', page.data)
        self.post(route, action='generate_one', product_id=other_product.id)
        self.assertEqual(db.session.scalar(db.select(db.func.count(ReorderRecommendation.id))), 2)
        self.assertIn(b'value="remove_all">Remove all</button>', self.client.get(route).data)
        self.assertEqual(self.post(route, action='remove_all').status_code, 302)
        self.assertEqual(db.session.scalar(db.select(db.func.count(ReorderRecommendation.id))), 0)
        self.assertNotIn(b'value="remove_all">Remove all</button>', self.client.get(route).data)

    def test_missing_supplier_only_appears_on_generated_recommendation(self):
        self.seed()
        db.session.query(SupplierProduct).delete()
        self.product.inventory.quantityOnHand = 10
        db.session.commit()
        route = '/reorder-recommendations'
        preview_url = f'{route}?product_id={self.product.id}'
        message = b'No supplier linked to this product.'
        self.post(route, action='generate_one', product_id=self.product.id)
        self.assertEqual(db.session.scalar(db.select(db.func.count(ReorderRecommendation.id))), 0)
        self.assertNotIn(message, self.client.get(preview_url).data)

        self.product.inventory.quantityOnHand = 2
        db.session.commit()
        preview = self.client.get(preview_url)
        self.assertNotIn(message, preview.data)
        self.assertIn(b'Create recommendation</button>', preview.data)
        self.post(route, action='generate_one', product_id=self.product.id)
        recommendation = db.session.scalars(db.select(ReorderRecommendation)).one()
        self.assertIsNone(recommendation.supplierId)
        self.assertIsNone(recommendation.estimatedUnitCost)
        self.assertIn(b'<td>Test milk</td><td>' + message + b'</td>', self.client.get(route).data)
        self.post(route, action='approve', recommendation_id=recommendation.id)
        self.post(route, action='order', recommendation_id=recommendation.id)
        self.assertEqual(recommendation.status, 'approved')

        self.post(route, action='cancel', recommendation_id=recommendation.id)
        self.assertIn(b'value="remove">Remove</button>', self.client.get(route).data)
        recommendation_id = recommendation.id
        self.assertEqual(self.post(route, action='remove', recommendation_id=recommendation_id).status_code, 302)
        self.assertIsNone(db.session.get(ReorderRecommendation, recommendation_id))
        self.assertNotIn(b'<td>Test milk</td>', self.client.get(route).data)
        self.post(route, action='generate_one', product_id=self.product.id)
        pending = db.session.scalars(db.select(ReorderRecommendation)).one()
        self.assertEqual(pending.status, 'pending')
        self.assertEqual(self.post(route, action='remove', recommendation_id=pending.id).status_code, 302)
        self.assertEqual(db.session.scalar(db.select(db.func.count(ReorderRecommendation.id))), 0)

    def test_supplier_receipt_atomicity_duplicates_and_stock(self):
        self.seed()
        data = dict(supplier_id=self.supplier.supplierID, reference='INV-1',
                    product_id=[str(self.product.id)], quantity=['3'], unit_cost=['2.50'])
        self.assertEqual(self.post('/purchase-receipts', **data).status_code, 302)
        self.assertEqual(self.product.inventory.quantityOnHand, 5)
        self.assertEqual(db.session.scalar(db.select(PurchaseReceipt)).total, Decimal('7.50'))
        self.post('/purchase-receipts', **data)
        self.assertEqual(self.product.inventory.quantityOnHand, 5)
        data.update(reference='INV-2', product_id=[str(self.product.id)] * 2,
                    quantity=['4', '-1'], unit_cost=['2.50', '2.50'])
        self.post('/purchase-receipts', **data)
        self.assertEqual(self.product.inventory.quantityOnHand, 5)
        self.assertEqual(db.session.scalar(db.select(db.func.count(PurchaseReceipt.id))), 1)
        self.assertIn(b'INV-1', self.client.get('/purchase-receipts').data)

    def test_sales_receipt_saved_prices_and_search(self):
        self.seed()
        user = db.session.scalar(db.select(User).where(User.username == 'admin'))
        sale = Transaction(userId=user.id, paymentMethod='cash', subtotal=6, taxAmount=0,
                           totalAmount=6, status='completed')
        sale.items.append(TransactionItem(productId=self.product.id, quantity=2, unitPrice=3,
                                          unitCost=2, lineTotal=6))
        db.session.add(sale)
        db.session.commit()
        response = self.client.get(f'/receipts/{sale.transactionID}')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'$3.00', response.data)
        self.assertIn(b'Test milk', response.data)
        self.assertIn(b'View receipt', self.client.get(f'/receipts?receipt_id={sale.transactionID}').data)
        self.assertIn(b'No receipts found', self.client.get('/receipts?receipt_id=99999').data)
        self.assertEqual(self.client.get('/receipts?receipt_id=abc').status_code, 400)
        self.assertEqual(self.client.get('/receipts/99999').status_code, 404)

    def test_permissions_and_csrf(self):
        for route in ('/receipts', '/purchase-receipts', '/reorder-recommendations'):
            self.assertEqual(self.client.get(route).status_code, 302)
        self.login('cashier')
        for route in ('/receipts', '/receipts/1', '/purchase-receipts', '/reorder-recommendations'):
            self.assertEqual(self.client.get(route).status_code, 403)
        cashier = db.session.scalar(db.select(User).where(User.username == 'cashier'))
        cashier.permissions.append(UserPermission(permission='receipts', allowed=True))
        db.session.commit()
        self.assertEqual(self.client.get('/receipts').status_code, 200)
        self.assertEqual(self.client.get('/purchase-receipts').status_code, 200)
        self.assertEqual(self.post('/purchase-receipts').status_code, 403)
        self.assertEqual(self.client.post('/purchase-receipts').status_code, 400)
