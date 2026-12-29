# app.py
import os
import sys
import logging
import asyncio
import secrets
import subprocess
from datetime import datetime
from urllib.parse import urlparse
from flask import Flask, request, jsonify
from flask_migrate import Migrate, stamp
from sqlalchemy import inspect
from dotenv import load_dotenv
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from rich.logging import RichHandler
from rich import box
from rich.align import Align

# ----------------------
# Windows asyncio fix
# ----------------------
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

# ----------------------
# Load environment variables
# ----------------------
load_dotenv()
ARCHIVE_FOLDER = os.environ.get("SSPEC_ARCHIVE_FOLDER", "./SSPEC_Prompt_Archive")

# ----------------------
# Rich console setup
# ----------------------
from rich.theme import Theme

ms365_theme = {
    "white": "#FFFFFF",
    "tan": "#CC3802",
    "teal": "#047E84",
    "plum": "#9A348E",
    "blush": "#DA627D",
    "salmon": "#FCA17D",
    "mint": "#64C5B1",
    "sky": "#86BBD8",
    "info": "#86BBD8",
    "warning": "#FCA17D",
    "danger": "#CC3802",
    "success": "#64C5B1"
}
custom_theme = Theme(ms365_theme)
console = Console(theme=custom_theme)

# ----------------------
# Logging config
# ----------------------
logging.basicConfig(
    level="INFO",
    format="%(message)s",
    handlers=[RichHandler(console=console, rich_tracebacks=True)]
)
logger = logging.getLogger("rich")

# Suppress duplicate Werkzeug logs and ANSI codes, but not startup messages
werkzeug_logger = logging.getLogger("werkzeug")
werkzeug_logger.propagate = False
werkzeug_logger.setLevel(logging.WARNING)

# ----------------------
# Flask init
# ----------------------
app = Flask(__name__)
migrate = Migrate()

def _env_flag(name: str, default: bool = False) -> bool:
    return os.environ.get(name, str(default)).lower() in ('true', '1', 't', 'y', 'yes')

DEBUG_MODE = _env_flag('FLASK_DEBUG')

# Sessions and flash messages are signed with this key. Without one set in the
# environment a random key is generated, which works but signs everyone out on
# restart and cannot be shared between workers.
app.secret_key = os.environ.get('SECRET_KEY')
if not app.secret_key:
    app.secret_key = secrets.token_hex(32)
    logger.warning("[warning]SECRET_KEY is not set; using a temporary key for this run.[/warning]")

app.config['MAX_CONTENT_LENGTH'] = 25 * 1024 * 1024  # JSON, form posts and evidence uploads

# ----------------------
# Database
# ----------------------
# One storage path: SQLAlchemy everywhere. Set SQLALCHEMY_DATABASE_URI (or
# DATABASE_URL) to use PostgreSQL; with neither set, a local SQLite file under
# instance/ is used, so the app runs with no setup and keeps data across restarts.
from models import db

def _database_uri() -> str:
    uri = os.environ.get('SQLALCHEMY_DATABASE_URI') or os.environ.get('DATABASE_URL')
    if uri:
        # SQLAlchemy no longer accepts the legacy "postgres://" scheme
        return uri.replace('postgres://', 'postgresql://', 1) if uri.startswith('postgres://') else uri
    os.makedirs(app.instance_path, exist_ok=True)
    return 'sqlite:///' + os.path.join(app.instance_path, 'sspec.db')

app.config['SQLALCHEMY_DATABASE_URI'] = _database_uri()
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['SQLALCHEMY_ENGINE_OPTIONS'] = {'pool_pre_ping': True}
DATABASE_KIND = app.config['SQLALCHEMY_DATABASE_URI'].split(':', 1)[0].split('+', 1)[0]

db.init_app(app)
migrate.init_app(app, db)

def init_database():
    """
    A brand-new database gets its tables from the models and is marked as
    being at the latest migration. An existing one is left alone: schema
    changes to it go through `flask db upgrade`.
    """
    with app.app_context():
        inspector = inspect(db.engine)
        if not inspector.has_table('ssol'):
            db.create_all()
            try:
                stamp()
            except Exception as e:
                logger.warning(f"Created tables but could not stamp the migration version: {e}")
            logger.info("[success]Database initialized.[/success]")
            return
        missing = {'phase', 'position', 'diagnostics', 'governance_log', 'is_holographic', 'evidence'} - \
                  {c['name'] for c in inspector.get_columns('cos')}
        if missing:
            logger.warning(f"[warning]Database is missing columns {sorted(missing)}. Run: flask db upgrade[/warning]")

if not _env_flag('SSPEC_SKIP_DB_INIT'):
    init_database()

# ----------------------
# Same-origin guard for state-changing requests
# ----------------------
# Browsers attach an Origin header to cross-site POST/PUT/DELETE requests.
# Rejecting a mismatched one stops other websites from driving this app with a
# visitor's session. Requests with no Origin (curl, server-side tools) pass.
@app.before_request
def reject_cross_site_writes():
    if request.method in ('POST', 'PUT', 'PATCH', 'DELETE'):
        origin = request.headers.get('Origin')
        if origin and origin != 'null':
            allowed = {request.host}
            allowed.update(h.strip() for h in os.environ.get('SSPEC_ALLOWED_ORIGINS', '').split(',') if h.strip())
            if urlparse(origin).netloc not in allowed:
                return jsonify(success=False, error="Cross-site request refused"), 403

@app.after_request
def security_headers(response):
    response.headers.setdefault('X-Content-Type-Options', 'nosniff')
    response.headers.setdefault('X-Frame-Options', 'SAMEORIGIN')
    response.headers.setdefault('Referrer-Policy', 'same-origin')
    return response

# ----------------------
# Template filters / context processors
# ----------------------
@app.template_filter()
def get_badge_class_from_status(status):
    return {
        'Proposed': 'bg-info',
        'In Progress': 'bg-warning text-dark',
        'Completed': 'bg-success',
        'Rejected': 'bg-danger'
    }.get(status, 'bg-secondary')

def get_git_hash():
    # SSPEC_BUILD is for deployments, where there is no .git directory
    build = os.environ.get('SSPEC_BUILD')
    if not build:
        try:
            build = subprocess.check_output(
                ['git', 'rev-parse', '--short', 'HEAD'], stderr=subprocess.DEVNULL, cwd=app.root_path
            ).decode('ascii').strip()
        except Exception:
            build = "dev"
    return f"v2026.05 [{build}]"

SYSTEM_VERSION = get_git_hash()  # resolved once, not on every page render

from ce_nodes import NODES
@app.context_processor
def inject_globals():
    from system_nodes import SYSTEM_NODES
    return dict(
        nodes=NODES, 
        system_nodes=SYSTEM_NODES,
        system_version=SYSTEM_VERSION
    )

# ----------------------
# --- TERMINAL TITLE SCREEN ---
# ----------------------
def get_latest_version(archive_folder: str) -> str:
    if not os.path.exists(archive_folder):
        return "v0001"
    versions = []
    for f in os.listdir(archive_folder):
        if f.startswith("SSPEC_Template_") and f.endswith(".txt"):
            try:
                num = int(f.split("_")[-1].split(".")[0])
                versions.append(num)
            except ValueError:
                continue
    return f"v{max(versions):04d}" if versions else "v0001"

def print_title_screen():
    version = get_latest_version(ARCHIVE_FOLDER)
    table = Table.grid(padding=(0, 2))
    table.add_row("[sky]Author:[/sky]", "[white]Tone Pettit[/white]")
    table.add_row("[sky]Organization:[/sky]", "[white]Structured Speculation Foundation[/white]")
    table.add_row("[sky]Version:[/sky]", f"[white]{version}[/white]")
    table.add_row("[sky]Date:[/sky]", f"[white]{datetime.now().strftime('%Y-%m-%d')}[/white]")

    info_panel = Panel(
        Align.center(table),
        title="[bold plum]SSPEC Horizon Possibility Parser[/bold plum]",
        subtitle="[mint]Structured Speculation Foundation[/mint]",
        border_style="teal",
        box=box.ROUNDED,
        padding=(1, 4),
        expand=False
    )
    
    # Beautiful Typography Layout for the ASCII Art
    art_text = Text()
    art_text.append("\n🅢 🅣 🅡 🅤 🅒 🅣 🅤 🅡 🅔 🅓\n", style="#86BBD8") # Sky without bold
    art_text.append("🅢 🅟 🅔 🅒 🅤 🅛 🅐 🅣 🅘 🅞 🅝\n", style="#64C5B1") # Mint without bold

    art_panel = Panel(
        Align.center(art_text),
        border_style="#9A348E", # Plum
        box=box.DOUBLE,
        padding=(0, 4),
        expand=False
    )

    console.clear()
    console.print("\n")
    console.print(Align.center(art_panel))
    console.print(Align.center(info_panel))
    console.print("\n")

# ----------------------
# Routes
# ----------------------
from routes import routes_bp
app.register_blueprint(routes_bp)

# ----------------------
# Startup banner
# ----------------------
def print_startup_banner():
    sys_info = Table.grid(padding=1)
    sys_info.add_row("[tan]Runtime:[/tan]", f"[white]Python {sys.version.split()[0]}[/white]")
    sys_info.add_row("[tan]Framework:[/tan]", "[white]Flask[/white]")
    sys_info.add_row("[tan]Storage:[/tan]", f"[sky]{'PostgreSQL' if DATABASE_KIND == 'postgresql' else DATABASE_KIND.capitalize()}[/sky]")
    sys_info.add_row("[tan]Status:[/tan]", "[mint]ONLINE[/mint]")

    panel = Panel(
        sys_info,
        title="[bold white]SSPEC HORIZON v2026.01[/bold white]",
        border_style="teal",
        subtitle="[blush]Serving at http://127.0.0.1:5000[/blush]",
        padding=(1, 4),
        expand=False
    )
    console.print(panel, justify="center")

# ----------------------
# Main
# ----------------------
if __name__ == '__main__':
    try:
        print_title_screen()
        print_startup_banner()
    except Exception:
        print("SSPEC Horizon - Starting...")
    # Local development server only. In production the app is served by a WSGI
    # server instead. The debugger is off unless FLASK_DEBUG=1.
    app.run(debug=DEBUG_MODE, port=int(os.environ.get('PORT', 5000)))
