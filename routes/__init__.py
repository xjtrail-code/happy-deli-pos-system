from routes.auth import auth_bp
from routes.dashboard import dashboard_bp
from routes.employees import employees_bp
from routes.inventory import inventory_bp
from routes.inventory_csv import inventory_csv_bp
from routes.pos import pos_bp
from routes.products import products_bp
from routes.purchasing import purchasing_bp
from routes.reports import reports_bp
from routes.settings import settings_bp
from routes.suppliers import suppliers_bp


def register_blueprints(app):
    """Attach all domain blueprints to the Flask application."""
    for bp in (
        auth_bp,
        dashboard_bp,
        pos_bp,
        products_bp,
        inventory_bp,
        inventory_csv_bp,
        reports_bp,
        purchasing_bp,
        suppliers_bp,
        employees_bp,
        settings_bp,
    ):
        app.register_blueprint(bp)
