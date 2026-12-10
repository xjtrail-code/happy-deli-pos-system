import os
import smtplib  # Imported here for existing SMTP mocks.

from dotenv import load_dotenv
from flask import Flask

from models import User, db
from pos_views import (
    auth, commands, dashboard, employees, inventory, inventory_csv, pos,
    products, purchasing, reports, security, settings, suppliers,
)
from pos_views.auth import password_fingerprint
from pos_views.config import configure_app, get_database_uri


load_dotenv()
app = Flask(__name__)
configure_app(app)
db.init_app(app)

app.jinja_env.globals['csrf_token'] = security.csrf_token
app.before_request(security.load_user_and_check_csrf)
app.after_request(auth.protect_password_reset_pages)
app.cli.command('create-user')(commands.create_user)
app.cli.command('init-db')(commands.initialize_database)

app.route('/', methods=['GET', 'POST'])(auth.home)
app.post('/logout')(auth.logout)
app.route('/admin-dashboard')(dashboard.admin_dashboard)
app.route('/pos')(pos.pos)
app.route('/forgot-password', methods=['GET', 'POST'])(auth.forgot_password)
app.route('/reset-password/<token>', methods=['GET', 'POST'])(auth.reset_password)
app.route('/product-entry', methods=['GET', 'POST'])(products.product_entry)
app.route('/inventory')(inventory.inventory)
app.post('/inventory/receive')(inventory.receive_inventory_stock)
app.get('/inventory/history')(inventory.inventory_history)
app.post('/inventory/adjust')(inventory.adjust_inventory)
app.get('/inventory/export')(inventory_csv.export_inventory_csv)
app.post('/inventory/import')(inventory_csv.import_inventory_csv)
app.route('/categories', methods=['GET', 'POST'])(products.categories)
app.route('/product-lookup/<barcode>')(products.product_lookup)
app.post('/delete-product/<int:product_id>')(products.delete_product)
app.post('/complete-sale')(pos.complete_sale)
app.route('/reports')(reports.reports)
app.route('/workspace')(auth.workspace)
app.route('/employee-management', methods=['GET', 'POST'])(employees.employee_management)
app.post('/employees/<int:employee_id>/delete')(employees.delete_employee)
app.route('/settings')(settings.settings)
app.route('/settings/profile', methods=['POST'])(settings.update_profile)
app.route('/settings/change-password', methods=['POST'])(settings.change_password)
app.route('/settings/business-info', methods=['POST'])(settings.update_business_info)
app.route('/purchase-receipts', methods=['GET', 'POST'])(purchasing.purchase_receipts)
app.route('/receipts')(purchasing.receipts)
app.route('/receipts/<int:transaction_id>')(purchasing.receipt)
app.route('/reorder-recommendations', methods=['GET', 'POST'])(purchasing.reorder_recommendation)
app.route('/supplier-management', methods=['GET', 'POST'])(suppliers.supplier_management)


def password_reset_serializer():
    return auth.password_reset_serializer(app)


if __name__ == '__main__':
    debug_enabled = os.environ.get('FLASK_DEBUG', '0').strip().lower() in ('1', 'true', 'yes', 'on')
    app.run(debug=debug_enabled)
