from datetime import timedelta
import os
import secrets
from urllib.parse import quote_plus

from dotenv import load_dotenv
from werkzeug.middleware.proxy_fix import ProxyFix


def get_database_uri() -> str:
    instance_conn = os.environ.get("INSTANCE_CONNECTION_NAME")
    if instance_conn:
        db_user = os.environ["DB_USER"]
        db_pass = quote_plus(os.environ["DB_PASS"])
        db_name = os.environ["DB_NAME"]
        socket_dir = os.environ.get("DB_SOCKET_DIR", "/cloudsql")
        return (
            f"postgresql+psycopg://{db_user}:{db_pass}@/{db_name}"
            f"?host={socket_dir}/{instance_conn}&options=-c%20search_path%3Djunco"
        )

    return os.environ["DATABASE_URL"]


def configure_app(app):
    """Load environment configuration and ensure a persistent secret key."""
    load_dotenv()
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    app.config.update(
        SECRET_KEY=os.environ.get('SECRET_KEY'),
        SQLALCHEMY_DATABASE_URI=get_database_uri(),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE='Lax',
        SESSION_COOKIE_SECURE=os.environ.get('SESSION_COOKIE_SECURE') == '1',
        PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
        SMTP_HOST=os.environ.get('SMTP_HOST', ''),
        SMTP_PORT=int(os.environ.get('SMTP_PORT', '587')),
        SMTP_USERNAME=os.environ.get('SMTP_USERNAME', ''),
        SMTP_PASSWORD=os.environ.get('SMTP_PASSWORD', ''),
        SMTP_FROM=os.environ.get('SMTP_FROM', ''),
        SMTP_SSL=os.environ.get('SMTP_SSL') == '1',
        APP_BASE_URL=os.environ.get('APP_BASE_URL', '').rstrip('/'),
        PASSWORD_RESET_MAX_AGE=1800,
        MAX_CONTENT_LENGTH=5 * 1024 * 1024,  # 5 MB cap for CSV uploads
    )

    if not app.config['SECRET_KEY']:
        os.makedirs(app.instance_path, exist_ok=True)
        key_path = os.path.join(app.instance_path, 'secret_key')
        try:
            with open(key_path, 'x', encoding='utf-8') as key_file:
                key_file.write(secrets.token_hex(32))
        except FileExistsError:
            pass
        with open(key_path, encoding='utf-8') as key_file:
            app.config['SECRET_KEY'] = key_file.read().strip()
