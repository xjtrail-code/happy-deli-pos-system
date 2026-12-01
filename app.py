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


@app.route('/test-db')
def test_db():
    try:
        db.session.execute(db.text('SELECT 1'))
        return 'Database connection successful!'
    except Exception as exc:
        return f'Database connection failed: {exc}'


if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    app.run(debug=True)
