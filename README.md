# Happy's Deli Junco POS and Inventory System

## Project Description

Happy's Deli Junco is a tablet-friendly point-of-sale and inventory application for the store counter. Cashiers look up products by barcode, calculate sales tax, and record cash or card sales. Completing a sale updates stock automatically and saves a customer receipt.

Administrators can manage products and categories, receive or adjust stock, import and export inventory as CSV, and review adjustment history. They can also manage supplier pricing and reorder recommendations, record purchases and receive the delivered stock, review sales and estimated margins, and grant employees access to specific features. The app supports stock alerts and password reset emails through SMTP.

The team built the application for Happy's Deli Junco and client sponsor Robert Perez as part of CSC 400, Computer Science Project Seminar, at Southern Connecticut State University in Fall 2026.

## Screenshots

### Admin Dashboard

![Admin dashboard in dark mode showing sales totals, stock alerts, and payment charts](docs/screenshots/admin-dashboard.png)

### Inventory

![Inventory screen in dark mode with stock summaries, product filters, and CSV controls](docs/screenshots/inventory.png)

### Checkout

![Checkout screen in dark mode with barcode entry, the current cart, and cash and card options](docs/screenshots/checkout.png)

## Team Members

| Team member | Contributions |
| --- | --- |
| Ean Watts | Backend development and testing, including authentication test coverage and the reorder recommendation workflow. |
| Jeremiah Trail | Frontend and UI/UX development, including checkout, the dashboard, and settings. |
| Dheylin Antigua | Database development and project leadership, including inventory queries, stock adjustments, and stock alerts. |

## Technologies Used

| Area | Technologies |
| --- | --- |
| Backend | Python 3.13, Flask, Jinja, and pandas for CSV processing |
| Frontend | HTML, CSS, JavaScript, Bootstrap 5, and Chart.js |
| Data | PostgreSQL, Flask-SQLAlchemy, and Psycopg |
| Testing | Python unittest and in-memory SQLite |
| Deployment | Docker, Gunicorn, and optional Google Cloud SQL connectivity |

Flask starts in `app.py`. Request handlers and supporting services live in [pos_views/](pos_views/), database models in [models/](models/), and the interface in [templates/](templates/) and [static/](static/).

## Installation Instructions

Install Git and Python 3.13. Set up a running PostgreSQL server and create an empty database for the app. The database account needs permission to create tables in the target schema.

Run these commands in PowerShell:

```powershell
git clone https://github.com/xjtrail-code/happy-deli-pos-system.git
cd happy-deli-pos-system
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Create a `.env` file in the project root and set your PostgreSQL connection URL. Replace the example username, password, and database name with your local values. URL-encode reserved characters in the credentials.

```dotenv
DATABASE_URL=postgresql+psycopg://pos_user:your_password@localhost:5432/happy_deli
```

Local startup generates a persistent key in `instance/secret_key` if `SECRET_KEY` is unset. Initialize the database and create your first administrator. The account command prompts for a password of at least 12 characters.

```powershell
.\.venv\Scripts\python.exe -m flask --app app init-db
.\.venv\Scripts\python.exe -m flask --app app create-user owner --role admin
```

## Running the Application

```powershell
.\.venv\Scripts\python.exe -m flask --app app run
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000) and sign in with the account you created. Administrators land on the dashboard. Use **Employee Management** to replace the administrator's placeholder email and create cashier accounts. Cashiers land on **Checkout** and see sidebar links for the areas they have permission to use.

To enable email delivery, set `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, and `SMTP_FROM`. Set `SMTP_SSL=1` if your provider requires implicit TLS and set `APP_BASE_URL` to the address employees can open. Password reset requires a real email address on an active account. Stock alerts go to active administrators with real email addresses by default. Set `LOW_STOCK_ALERT_EMAILS` to a comma-separated list to specify the recipients.

Run the test suite with:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

## Deployment

The [Dockerfile](Dockerfile) runs Gunicorn with `app:app` and binds to the platform-provided `PORT`, which defaults to `8080`. Build the image from the project root:

```powershell
docker build -t happy-deli-pos .
```

Deploy the image to a container host and set production configuration through the host or its secret manager. Use a stable `SECRET_KEY` shared by all instances and workers, set `SESSION_COOKIE_SECURE=1` for HTTPS, and set `APP_BASE_URL` to the HTTPS service address if email is configured.

- **PostgreSQL over TCP** — Set `DATABASE_URL` to the PostgreSQL connection URL reachable from the container.
- **Google Cloud SQL over a Unix socket** — Attach the Cloud SQL instance to the runtime and set `INSTANCE_CONNECTION_NAME`, `DB_USER`, `DB_PASS`, and `DB_NAME`. The app connects through `/cloudsql` by default and uses the `junco` schema. Create that schema and grant the application account access before initializing the database. Set `DB_SOCKET_DIR` if the runtime mounts the socket elsewhere.

For a fresh deployment, run `flask --app app init-db` with the same database configuration before serving traffic. Use `flask --app app create-user owner --role admin` if the database needs its first administrator. For an existing PostgreSQL installation whose reorder recommendations still require a supplier and an estimated unit cost, apply the [SQL migration](migrations/allow_recommendations_without_suppliers.sql) in the application's schema. The initialization command creates missing tables. The migration updates the existing columns.
