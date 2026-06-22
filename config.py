"""
Application-wide configuration.

No secrets in this file. The admin password is set on first run by the user
and stored (bcrypt-hashed) in the database.
"""
import os


class Config:
    # --- App ---
    APP_NAME = "Zain Zahid Traders - Management System"
    APP_VERSION = "2.4"
    SHOP_NAME = "ZAIN ZAHID TRADERS"
    SHOP_TAGLINE = "Iron, Pipe & Hardware Store"
    SHOP_ADDRESS = "GT Road, Gujrat"
    SHOP_PHONE = "0333-8403210"

    # --- Database ---
    DB_FOLDER = "database"
    DB_NAME = "store_data.db"
    DB_PATH = os.path.join(DB_FOLDER, DB_NAME)
    BACKUP_FOLDER = "backups"
    BACKUP_RETAIN = 30          # keep at most this many .db backups
    BACKUP_MIN_GAP_SEC = 600    # don't backup if last one is younger than this

    # --- Session / Security ---
    SESSION_TIMEOUT_SEC = 15 * 60   # 15 minutes
    BCRYPT_ROUNDS = 12
    DEFAULT_ADMIN_USER = "admin"

    # --- Theme & Color Palette (modern, professional) ---
    THEME_MODE = "Light"
    DEFAULT_THEME = "blue"

    # Primary palette
    COLOR_PRIMARY = "#1F4E79"        # deep professional blue
    COLOR_PRIMARY_HOVER = "#163958"
    COLOR_PRIMARY_LIGHT = "#D9E5F0"

    COLOR_ACCENT = "#0F766E"         # teal accent
    COLOR_ACCENT_HOVER = "#0B5953"

    # State colors
    COLOR_SUCCESS = "#15803D"
    COLOR_SUCCESS_HOVER = "#166534"
    COLOR_DANGER = "#B91C1C"
    COLOR_DANGER_HOVER = "#991B1B"
    COLOR_WARNING = "#B45309"
    COLOR_WARNING_HOVER = "#92400E"
    COLOR_INFO = "#0369A1"

    # Neutrals
    COLOR_BG = "#F8FAFC"             # main background
    COLOR_BG_PANEL = "#FFFFFF"       # cards / panels
    COLOR_BG_SIDEBAR = "#1F2937"     # dark sidebar
    COLOR_BG_SIDEBAR_HOVER = "#374151"
    COLOR_TEXT = "#1F2937"
    COLOR_TEXT_MUTED = "#6B7280"
    COLOR_TEXT_INVERSE = "#F9FAFB"
    COLOR_BORDER = "#E5E7EB"

    # Table
    COLOR_TABLE_HEADER_BG = "#F1F5F9"
    COLOR_TABLE_HEADER_FG = "#1F2937"
    COLOR_TABLE_ROW_ALT = "#F8FAFC"
    COLOR_TABLE_SELECTED = "#1F4E79"

    # --- Typography ---
    FONT_FAMILY = "Segoe UI"   # ships with Windows; CTk falls back gracefully on other OS
    FONT_FAMILY_MONO = "Consolas"


def format_pkr(value):
    """Consistent Pakistani-Rupee formatter used everywhere."""
    try:
        return f"Rs {int(round(float(value))):,}"
    except (TypeError, ValueError):
        return "Rs 0"
