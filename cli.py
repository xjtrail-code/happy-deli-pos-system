import click

from models import User, db


def register_cli(app):
    """Register Flask CLI commands on the application."""

    @app.cli.command('init-db')
    def initialize_database():
        """Create missing tables without changing existing accounts or data."""
        db.create_all()
        click.echo('Missing database tables created.')

    @app.cli.command('create-user')
    @click.argument('username')
    @click.option('--role', type=click.Choice(['admin', 'cashier']), default='cashier')
    @click.password_option()
    def create_user(username, role, password):
        """Create an account with a password prompted without echoing."""
        username = username.strip().lower()
        if not username or len(username) > 50:
            raise click.ClickException('Username must be between 1 and 50 characters.')
        if len(password) < 12:
            raise click.ClickException('Password must be at least 12 characters.')
        if db.session.scalar(db.select(User).where(User.username == username)):
            raise click.ClickException('Username already exists.')
        user = User(
            username=username,
            role=role,
            email=f'{username}@accounts.invalid',
            firstName=username,
            lastName='',
        )
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        click.echo(f'Created {role} account: {username}')
