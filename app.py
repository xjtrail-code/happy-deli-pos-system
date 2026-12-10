import os

from flask import Flask

from cli import register_cli
from config import configure_app
from models import User, db
from routes import register_blueprints
from security import password_fingerprint, password_reset_serializer, register_security
from seed import seed_database

app = Flask(__name__)
configure_app(app)
db.init_app(app)
register_security(app)
register_blueprints(app)
register_cli(app)


if __name__ == '__main__':
    debug_enabled = os.environ.get('FLASK_DEBUG', '0').strip().lower() in ('1', 'true', 'yes', 'on')
    app.run(debug=debug_enabled)
