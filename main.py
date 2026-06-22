"""
IronStoreERP — main entry point.

Improvements over v1:
  - Global exception handler writes to app_errors.log instead of vanishing.
  - Rotating log file at INFO level (was ERROR only, no rotation).
  - First-run setup screen: admin password is set by the user, not hardcoded.
  - Single login + 15-minute session timeout. No per-page password spam.
  - Sidebar UI: dark professional theme, hover states, role-aware buttons.
  - Backup runs ONLY on close, with debounced/rotated logic in db_manager.
"""
import os
import sys
import time
import logging
from logging.handlers import RotatingFileHandler
from datetime import datetime

import customtkinter as ctk
from tkinter import messagebox

from config import Config
from database.db_manager import DatabaseManager
from ui.components import (
    Theme, apply_treeview_style, configure_for_screen,
    PrimaryButton, SecondaryButton, GhostButton,
    StyledEntry, Card,
)

# --- PAGES ---
# Only POS is imported at startup. Every other page is lazy-imported the
# first time the user navigates to it. This:
#   (a) cuts cold-start time significantly,
#   (b) reduces baseline RAM (un-shown pages don't allocate widgets),
#   (c) means a bug in a rarely-used page can't prevent app startup.
from ui.pos_page import POSPage


# Lazy factory registry: name -> (callable returning page_class)
def _lazy_page_imports():
    """Return name → callable that returns the page class.
    Imports are inside each lambda so they only run on first use."""
    return {
        "Dashboard": lambda: __import__(
            "ui.dashboard_page", fromlist=["DashboardPage"]).DashboardPage,
        "Inventory": lambda: __import__(
            "ui.inventory_page", fromlist=["InventoryPage"]).InventoryPage,
        "Shipping": lambda: __import__(
            "ui.shipping_page", fromlist=["ShippingPage"]).ShippingPage,
        "Customers": lambda: __import__(
            "ui.customers_page", fromlist=["CustomersPage"]).CustomersPage,
        "Suppliers": lambda: __import__(
            "ui.suppliers_page", fromlist=["SuppliersPage"]).SuppliersPage,
        "CustomerLedger": lambda: __import__(
            "ui.customer_ledger_page",
            fromlist=["CustomerLedgerPage"]).CustomerLedgerPage,
        "Reports": lambda: __import__(
            "ui.reports_page", fromlist=["ReportsPage"]).ReportsPage,
        "Formulas": lambda: __import__(
            "ui.formulas_page", fromlist=["FormulasPage"]).FormulasPage,
        "Pending": lambda: __import__(
            "ui.pending_page", fromlist=["PendingBillsPage"]).PendingBillsPage,
        "Bills": lambda: __import__(
            "ui.bills_page", fromlist=["BillsPage"]).BillsPage,
        # v2.3 additions
        "CashDayBook": lambda: __import__(
            "ui.cash_daybook_page",
            fromlist=["CashDayBookPage"]).CashDayBookPage,
        "Expenses": lambda: __import__(
            "ui.expenses_page", fromlist=["ExpensesPage"]).ExpensesPage,
        "ProfitLoss": lambda: __import__(
            "ui.profit_loss_page",
            fromlist=["ProfitLossPage"]).ProfitLossPage,
        "StockValuation": lambda: __import__(
            "ui.stock_valuation_page",
            fromlist=["StockValuationPage"]).StockValuationPage,
        "Reorder": lambda: __import__(
            "ui.reorder_page", fromlist=["ReorderPage"]).ReorderPage,
        "AuditLog": lambda: __import__(
            "ui.audit_log_page", fromlist=["AuditLogPage"]).AuditLogPage,
        "Users": lambda: __import__(
            "ui.users_page", fromlist=["UsersPage"]).UsersPage,
        "Settings": lambda: __import__(
            "ui.settings_page", fromlist=["SettingsPage"]).SettingsPage,
    }


# ============================================================
# LOGGING
# ============================================================
def setup_logging():
    log_path = "app_errors.log"
    handler = RotatingFileHandler(
        log_path, maxBytes=512 * 1024, backupCount=3, encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter(
        "%(asctime)s [%(levelname)s] %(filename)s:%(lineno)d - %(message)s"
    ))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.handlers.clear()
    root.addHandler(handler)


def install_global_excepthook():
    def _hook(exc_type, exc_value, exc_tb):
        logging.exception("Unhandled exception",
                          exc_info=(exc_type, exc_value, exc_tb))
        try:
            messagebox.showerror(
                "Unexpected Error",
                "Something went wrong. The error has been logged to "
                "app_errors.log. Please share that file with support."
            )
        except Exception:
            pass
    sys.excepthook = _hook


# ============================================================
# LOGIN / FIRST-RUN
# ============================================================
class FirstRunSetupWindow(ctk.CTk):
    """
    Shown ONLY on the very first launch (when no admin exists yet).
    Prompts the shopkeeper to create their admin password.

    After this runs once, subsequent app launches open straight into
    cashier-mode (no login screen). Admin promotes themselves to
    admin-mode via the sidebar's "Admin Login" button.
    """
    def __init__(self, db):
        super().__init__()
        self.db = db
        self.setup_done = False

        ctk.set_appearance_mode("Light")
        self.title(Config.APP_NAME)

        # Configure the global theme to fit this machine's screen.
        # Must run BEFORE we build any widget (so font sizes apply).
        configure_for_screen(self.winfo_screenwidth(),
                              self.winfo_screenheight())

        login_w = 560 if self.winfo_screenwidth() <= 1280 else 600
        login_h = 480
        self.geometry(f"{login_w}x{login_h}")
        self.resizable(False, False)
        self.configure(fg_color=Theme.BG)

        # Center on screen
        self.update_idletasks()
        x = (self.winfo_screenwidth() // 2) - (login_w // 2)
        y = (self.winfo_screenheight() // 2) - (login_h // 2)
        self.geometry(f"{login_w}x{login_h}+{x}+{y}")

        self._build_ui()

    def _build_ui(self):
        card = Card(self)
        card.pack(fill="both", expand=True, padx=40, pady=40)

        ctk.CTkLabel(
            card, text=Config.SHOP_NAME, font=Theme.F_H1,
            text_color=Theme.PRIMARY,
        ).pack(pady=(32, 4))

        ctk.CTkLabel(
            card, text=Config.APP_NAME, font=Theme.F_BODY,
            text_color=Theme.TEXT_MUTED,
        ).pack()

        ctk.CTkLabel(
            card, text="Welcome — let's create your Admin account",
            font=Theme.F_H3, text_color=Theme.TEXT,
        ).pack(pady=(28, 4))
        ctk.CTkLabel(
            card,
            text="Choose a password to secure admin features. "
                  "After this, the app will open directly in cashier "
                  "mode every time, and you can promote yourself to "
                  "admin with the 'Admin Login' button.",
            font=Theme.F_SMALL, text_color=Theme.TEXT_MUTED,
            wraplength=440,
        ).pack(pady=(0, 16))

        self.ent_pw = StyledEntry(card, placeholder_text="New admin password", show="*")
        self.ent_pw.pack(fill="x", padx=40, pady=6)

        self.ent_pw2 = StyledEntry(card, placeholder_text="Confirm password", show="*")
        self.ent_pw2.pack(fill="x", padx=40, pady=6)

        self.lbl_err = ctk.CTkLabel(card, text="", font=Theme.F_SMALL,
                                     text_color=Theme.DANGER)
        self.lbl_err.pack(pady=(8, 0))

        PrimaryButton(
            card, text="Create Admin & Start Using",
            command=self._do_setup, width=260,
        ).pack(pady=(20, 24))

        self.ent_pw.focus_set()
        self.bind("<Return>", lambda e: self._do_setup())

    def _do_setup(self):
        p1 = self.ent_pw.get()
        p2 = self.ent_pw2.get()
        if len(p1) < 4:
            self.lbl_err.configure(text="Password must be at least 4 characters")
            return
        if p1 != p2:
            self.lbl_err.configure(text="Passwords do not match")
            return
        ok, msg = self.db.create_admin(Config.DEFAULT_ADMIN_USER, p1)
        if not ok:
            self.lbl_err.configure(text=msg)
            return
        # Log first-run audit
        admin = self.db.authenticate(Config.DEFAULT_ADMIN_USER, p1)
        self.db.log_audit(admin, "FIRST_RUN_SETUP", "user",
                           notes="Admin account created")
        self.setup_done = True
        self.destroy()


# ============================================================
# MAIN APP
# ============================================================
class IronStoreApp(ctk.CTk):
    """
    Main application window.

    Starts in CASHIER MODE — sidebar shows cashier-visible pages only,
    no password required. There's an "Admin Login" button at the bottom
    of the sidebar; clicking it prompts for the admin password and
    switches to ADMIN MODE, where all pages become accessible.

    Admin can demote back to cashier mode at any time via the sidebar.
    """

    # A synthetic user used while in cashier mode (no login).
    # id=None signals "guest cashier" everywhere it's checked.
    GUEST_CASHIER = {"id": None, "username": "cashier", "role": "Cashier"}

    def __init__(self, db):
        super().__init__()
        self.db = db
        # Start in cashier mode — no login required
        self.current_user = dict(self.GUEST_CASHIER)
        self.is_admin = False
        self.session_expires = None  # only meaningful in admin mode

        ctk.set_appearance_mode("Light")
        ctk.set_default_color_theme("blue")

        self.title(Config.APP_NAME)
        self.configure(fg_color=Theme.BG)

        # Best-effort: load app icon if present. Silently ignore on Linux
        # where .ico support is patchy.
        try:
            if os.path.exists("icon.ico"):
                self.iconbitmap("icon.ico")
        except Exception:
            pass

        # Responsive: pick a window size that fits the user's screen.
        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()

        if screen_w <= 1280:
            # Small / netbook screen — go nearly full
            win_w = max(1024, screen_w - 60)
            win_h = max(640, screen_h - 100)
            self.minsize(1000, 620)
        elif screen_w <= 1599:
            win_w, win_h = 1280, 780
            self.minsize(1100, 680)
        elif screen_w <= 1919:
            win_w, win_h = 1440, 860
            self.minsize(1200, 720)
        else:
            # Large monitors — give more room but don't fill the whole screen
            win_w = min(1700, screen_w - 200)
            win_h = min(960, screen_h - 120)
            self.minsize(1300, 760)

        # Center on screen
        x = max(0, (screen_w - win_w) // 2)
        y = max(0, (screen_h - win_h) // 2 - 20)
        self.geometry(f"{win_w}x{win_h}+{x}+{y}")

        apply_treeview_style()

        self.protocol("WM_DELETE_WINDOW", self.on_closing)
        self.frames = {}
        self._build_shell()
        self.show_frame("POS")

    # ----- Shell layout: sidebar + content -----
    def _build_shell(self):
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=1)

        # Sidebar — narrower on small screens, wider on large screens
        screen_w = self.winfo_screenwidth()
        if screen_w <= 1280:
            sidebar_w = 220
        elif screen_w <= 1599:
            sidebar_w = 250
        elif screen_w <= 1919:
            sidebar_w = 270
        else:
            sidebar_w = 290

        self.sidebar_width = sidebar_w
        self.sidebar_visible = True

        self.sidebar = ctk.CTkFrame(
            self, width=sidebar_w, corner_radius=0,
            fg_color=Theme.BG_SIDEBAR,
        )
        self.sidebar.grid(row=0, column=0, sticky="nsew")
        self.sidebar.grid_propagate(False)

        # Sidebar header (brand)
        brand = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        brand.pack(fill="x", pady=(24, 8), padx=(65, 18))

        ctk.CTkLabel(
            brand, text=Config.SHOP_NAME,
            font=Theme.F_H3,
            text_color=Theme.TEXT_INVERSE, anchor="w",
        ).pack(anchor="w")

        ctk.CTkLabel(
            brand, text=Config.SHOP_TAGLINE,
            font=Theme.F_TINY,
            text_color="#9CA3AF", anchor="w",
        ).pack(anchor="w", pady=(2, 0))

        # Divider
        ctk.CTkFrame(
            self.sidebar, height=1, fg_color="#374151",
        ).pack(fill="x", padx=18, pady=(14, 10))

        # Main content area
        self.main_container = ctk.CTkFrame(
            self, corner_radius=0, fg_color=Theme.BG,
        )
        self.main_container.grid(row=0, column=1, sticky="nsew",
                                  padx=14, pady=(55, 14))
        self.main_container.grid_rowconfigure(0, weight=1)
        self.main_container.grid_columnconfigure(0, weight=1)

        self._create_sidebar_buttons()
        self._init_pages()

        # Hamburger toggle button (placed floating at x=20, y=20)
        self.toggle_btn = ctk.CTkButton(
            self, text="☰", width=36, height=36,
            font=("Segoe UI", 16, "bold"),
            fg_color=Theme.BG_SIDEBAR,
            hover_color=Theme.BG_SIDEBAR_HOVER,
            text_color=Theme.TEXT_INVERSE,
            command=self.toggle_sidebar,
            corner_radius=6,
        )
        self.toggle_btn.place(x=20, y=20)
        self.toggle_btn.lift()
        
        # Escape key close binding
        self.bind("<Escape>", lambda e: self.close_sidebar_on_esc())

        # Live Clock (Top-right corner, works online & offline)
        self.lbl_clock = ctk.CTkLabel(
            self, text="",
            font=("Segoe UI", 13, "bold"),
            text_color=Theme.TEXT_MUTED,
            anchor="e"
        )
        self.lbl_clock.place(relx=1.0, x=-20, y=20, anchor="ne")
        self.update_clock()

    # Nav items used by both modes. Each tuple is:
    # (label, page_key, accent_color, allowed_roles).
    NAV_ITEMS = [
        ("📊  Dashboard",          "Dashboard",      None,           {"Admin"}),
        ("🛒  Sell Item (POS)",    "POS",            None,           {"Admin", "Cashier"}),
        ("📦  Inventory",          "Inventory",      None,           {"Admin", "Cashier"}),
        ("🚚  Shipping (Riders)",  "Shipping",       None,           {"Admin"}),
        ("👥  Customers",          "Customers",      None,           {"Admin", "Cashier"}),
        ("🏭  Suppliers",          "Suppliers",      None,           {"Admin"}),
        ("📒  Customer Ledger",    "CustomerLedger", None,           {"Admin", "Cashier"}),
        ("📈  Rate Updates",       "Formulas",       None,           {"Admin"}),
        ("💸  Expenses",           "Expenses",       None,           {"Admin"}),
        ("📈  Profit & Loss",      "ProfitLoss",     None,           {"Admin"}),
        ("📦  Stock Valuation",    "StockValuation", None,           {"Admin"}),
        ("🛎  Reorder Alerts",     "Reorder",        None,           {"Admin"}),
        ("📊  Reports & History",  "Reports",        None,           {"Admin"}),
        ("🧾  Bills",              "Bills",          None,           {"Admin", "Cashier"}),
        ("⏳  Pending Payments",   "Pending",        None,           {"Admin", "Cashier"}),
        ("👤  Users",              "Users",          None,           {"Admin"}),
        ("⚙️  Settings",           "Settings",       None,           {"Admin"}),
    ]

    def toggle_sidebar(self):
        if self.sidebar_visible:
            # Hide sidebar
            self.sidebar.grid_forget()
            self.sidebar_visible = False
            # Add left padding to main_container so the hamburger button fits
            self.main_container.grid(row=0, column=0, columnspan=2, sticky="nsew", padx=(65, 14), pady=(55, 14))
            # Update toggle button colors for light background
            self.toggle_btn.configure(
                fg_color=Theme.BG,
                text_color=Theme.TEXT,
                hover_color="#E2E8F0"
            )
        else:
            # Show sidebar
            self.sidebar.grid(row=0, column=0, sticky="nsew")
            self.sidebar_visible = True
            # Reset main_container padding
            self.main_container.grid(row=0, column=1, columnspan=1, sticky="nsew", padx=14, pady=(55, 14))
            # Update toggle button colors for dark sidebar background
            self.toggle_btn.configure(
                fg_color=Theme.BG_SIDEBAR,
                text_color=Theme.TEXT_INVERSE,
                hover_color=Theme.BG_SIDEBAR_HOVER
            )
        self.toggle_btn.lift()

    def update_clock(self):
        now = datetime.now()
        # Format: Mon, Jun 22, 2026   ·   06:17:14 PM
        time_str = now.strftime("%a, %b %d, %Y   ·   %I:%M:%S %p")
        if hasattr(self, "lbl_clock"):
            self.lbl_clock.configure(text=time_str)
            self.lbl_clock.lift()
        self.after(1000, self.update_clock)

    def close_sidebar_on_esc(self):
        if self.sidebar_visible:
            self.toggle_sidebar()

    def _create_sidebar_buttons(self):
        """
        Build the static sidebar structure (container, scroll area, bottom row).
        The dynamic parts (user pill, nav buttons, mode-specific buttons) are
        populated by _rebuild_sidebar_dynamic() which is also called when the
        user promotes/demotes between modes.
        """
        # User pill container (rebuilt on mode change)
        self.user_pill_container = ctk.CTkFrame(self.sidebar,
                                                  fg_color="transparent")
        self.user_pill_container.pack(fill="x", padx=12, pady=(0, 10))

        # Scrollable nav container — many menu items on small screens
        self.nav_scroll = ctk.CTkScrollableFrame(
            self.sidebar, fg_color="transparent",
            scrollbar_button_color=Theme.BG_SIDEBAR_HOVER,
            scrollbar_button_hover_color="#4B5563",
        )
        self.nav_scroll.pack(fill="both", expand=True, padx=0, pady=0)

        # Divider above bottom controls
        ctk.CTkFrame(self.sidebar, height=1, fg_color="#374151").pack(
            side="bottom", fill="x", padx=18, pady=(0, 12)
        )

        # Bottom-pinned controls (rebuilt on mode change)
        self.bottom_controls = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        self.bottom_controls.pack(side="bottom", fill="x", padx=12, pady=14)

        # Populate the dynamic bits
        self.nav_buttons = {}
        self._rebuild_sidebar_dynamic()

    def _rebuild_sidebar_dynamic(self):
        """
        Rebuilds:
          - the user pill at the top (cashier or admin info)
          - the nav buttons filtered by current role
          - the bottom controls (Admin Login vs Switch to Cashier)
        Called once on startup, and again whenever the mode changes.
        """
        # --- Clear existing widgets ---
        for w in self.user_pill_container.winfo_children():
            w.destroy()
        for w in self.nav_scroll.winfo_children():
            w.destroy()
        for w in self.bottom_controls.winfo_children():
            w.destroy()
        self.nav_buttons.clear()

        # --- User pill ---
        pill = ctk.CTkFrame(self.user_pill_container,
                             fg_color="#111827", corner_radius=8)
        pill.pack(fill="x")

        if self.is_admin:
            username_text = f"  👤  {self.current_user.get('username', '?')}"
            role_text = "  ADMIN MODE"
            role_color = "#22D3EE"
        else:
            username_text = "  🛒  Cashier Counter"
            role_text = "  No login required"
            role_color = "#FCD34D"

        ctk.CTkLabel(
            pill, text=username_text,
            anchor="w", font=Theme.F_BODY_BOLD,
            text_color=Theme.TEXT_INVERSE,
        ).pack(fill="x", padx=10, pady=(8, 0))

        ctk.CTkLabel(
            pill, text=role_text,
            anchor="w", font=Theme.F_TINY,
            text_color=role_color,
        ).pack(fill="x", padx=10, pady=(0, 8))

        # --- Nav buttons (filtered by current role) ---
        role = self.current_user.get("role", "Cashier")
        for label, key, accent, allowed in self.NAV_ITEMS:
            if role not in allowed:
                continue
            btn = ctk.CTkButton(
                self.nav_scroll,
                text=label,
                anchor="w",
                height=40,
                corner_radius=8,
                fg_color="transparent",
                hover_color=Theme.BG_SIDEBAR_HOVER,
                text_color=Theme.TEXT_INVERSE,
                font=Theme.F_NAV,
                command=lambda k=key: self.show_frame(k),
            )
            btn.pack(fill="x", padx=4, pady=2)
            self.nav_buttons[key] = btn

        # --- Bottom controls ---
        if self.is_admin:
            # Admin can change password
            ctk.CTkButton(
                self.bottom_controls, text="🔑  Change Password",
                anchor="w", height=38, corner_radius=8,
                fg_color="transparent", hover_color=Theme.BG_SIDEBAR_HOVER,
                text_color=Theme.TEXT_INVERSE,
                font=Theme.F_NAV_BOTTOM,
                command=self.change_password_popup,
            ).pack(fill="x", pady=2)

            # Demote button — switches back to cashier mode
            ctk.CTkButton(
                self.bottom_controls, text="🔓  Switch to Cashier Mode",
                anchor="w", height=38, corner_radius=8,
                fg_color="transparent", hover_color=Theme.WARNING,
                text_color=Theme.TEXT_INVERSE,
                font=Theme.F_NAV_BOTTOM,
                command=self.demote_to_cashier,
            ).pack(fill="x", pady=2)
        else:
            # Cashier sees the Admin Login button
            ctk.CTkButton(
                self.bottom_controls, text="🔐  Admin Login",
                anchor="w", height=38, corner_radius=8,
                fg_color=Theme.PRIMARY, hover_color=Theme.PRIMARY_HOVER,
                text_color="white",
                font=Theme.F_NAV_BOTTOM,
                command=self.promote_to_admin,
            ).pack(fill="x", pady=2)

        # Exit button — shown in both modes
        ctk.CTkButton(
            self.bottom_controls, text="🚪  Exit",
            anchor="w", height=38, corner_radius=8,
            fg_color="transparent", hover_color=Theme.DANGER,
            text_color=Theme.TEXT_INVERSE,
            font=Theme.F_NAV_BOTTOM,
            command=self.on_closing,
        ).pack(fill="x", pady=2)

    def _init_pages(self):
        """
        Only POS is created upfront — that's the page the user lands on.
        Every other page is built the first time the user navigates to it.
        """
        self.frames["POS"] = POSPage(
            self.main_container, self.db,
            user_role=self.current_user.get("role", "Cashier"),
            current_user=self.current_user,
        )
        self._page_factories = _lazy_page_imports()

    def _get_or_create_page(self, page_name):
        """Lazy-build a page on demand. Returns the frame, or None on error."""
        if page_name in self.frames:
            return self.frames[page_name]

        factory = self._page_factories.get(page_name)
        if not factory:
            return None

        try:
            cls = factory()  # triggers the actual import here

            # Pages that need user_role (admin/cashier-aware UIs)
            takes_user_role = {"Inventory"}
            # Pages that need the full current_user dict (for audit logging)
            takes_current_user = {
                "Inventory", "Expenses", "AuditLog", "Users", "Settings",
                "CashDayBook", "Reorder", "Pending",
            }

            kwargs = {}
            if page_name in takes_user_role:
                kwargs["user_role"] = self.current_user.get("role", "Cashier")
            if page_name in takes_current_user:
                kwargs["current_user"] = self.current_user

            frame = cls(self.main_container, self.db, **kwargs)
            self.frames[page_name] = frame
            logging.info(f"Page lazily built: {page_name}")
            return frame
        except Exception:
            logging.exception(f"Failed to build page: {page_name}")
            messagebox.showerror(
                "Page Error",
                f"Could not open '{page_name}'. Details logged to app_errors.log"
            )
            return None

    # ============= MODE SWITCHING =============
    def promote_to_admin(self):
        """
        Show password prompt; if correct, switch from cashier to admin
        mode (sidebar gets rebuilt with admin pages, session timer starts).
        """
        # Build a styled popup (CTkInputDialog is ugly + small)
        win = ctk.CTkToplevel(self)
        win.title("Admin Login")
        win.geometry("460x340")
        win.resizable(False, False)
        win.configure(fg_color=Theme.BG)
        win.lift(); win.focus_force(); win.grab_set()

        card = Card(win)
        card.pack(fill="both", expand=True, padx=18, pady=18)

        ctk.CTkLabel(card, text="🔐  Admin Login",
                      font=Theme.F_H2,
                      text_color=Theme.TEXT).pack(pady=(20, 4))
        ctk.CTkLabel(card,
                      text="Enter the admin password to unlock all features.",
                      font=Theme.F_SMALL,
                      text_color=Theme.TEXT_MUTED).pack(pady=(0, 14))

        ent_user = StyledEntry(card, placeholder_text="Username")
        ent_user.pack(fill="x", padx=24, pady=4)
        ent_user.insert(0, Config.DEFAULT_ADMIN_USER)

        ent_pw = StyledEntry(card, placeholder_text="Password", show="*")
        ent_pw.pack(fill="x", padx=24, pady=4)

        lbl_err = ctk.CTkLabel(card, text="", font=Theme.F_SMALL,
                                 text_color=Theme.DANGER)
        lbl_err.pack(pady=(6, 0))

        def attempt_login():
            username = ent_user.get().strip()
            pwd = ent_pw.get()
            if not username or not pwd:
                lbl_err.configure(text="Username and password are required")
                return

            user = self.db.authenticate(username, pwd)
            if not user:
                lbl_err.configure(text="Incorrect username or password")
                ent_pw.delete(0, "end")
                return
            if user.get("role") != "Admin":
                lbl_err.configure(text="This account is not an admin")
                ent_pw.delete(0, "end")
                return

            # Promote!
            self.current_user = user
            self.is_admin = True
            self.session_expires = time.time() + Config.SESSION_TIMEOUT_SEC
            self.db.log_audit(user, "ADMIN_LOGIN", "user")

            # Drop pages that render differently for admin vs cashier
            # so they rebuild with the admin-view treatment (e.g. Inventory
            # gets the Cost column back, Restock/Edit tabs appear).
            pages_with_role_split = {"Inventory"}
            for k in list(self.frames.keys()):
                if k in pages_with_role_split:
                    try:
                        self.frames.pop(k).destroy()
                    except Exception:
                        pass

            # POS doesn't need a rebuild — just update its user identity
            # so the cashier-discount-cap stops applying.
            pos = self.frames.get("POS")
            if pos and hasattr(pos, "set_user"):
                pos.set_user(user)

            win.destroy()
            self._rebuild_sidebar_dynamic()
            messagebox.showinfo("Admin Mode",
                                 f"Welcome, {user['username']}. All features unlocked.")

        PrimaryButton(card, text="Login & Unlock",
                       command=attempt_login, width=240).pack(pady=14)
        ent_pw.focus_set()
        win.bind("<Return>", lambda e: attempt_login())

    def demote_to_cashier(self):
        """
        Go back to cashier mode. Clears any admin-only cached pages
        from memory so a fresh build happens next time admin logs in
        (also prevents stale data displaying).
        """
        if not messagebox.askokcancel(
            "Switch to Cashier",
            "Lock admin features and return to the cashier counter?\n\n"
            "Any open admin views will be closed."
        ):
            return

        try:
            self.db.log_audit(self.current_user,
                                "ADMIN_LOGOUT", "user")
            self.db.backup_database()
        except Exception:
            logging.exception("Demote housekeeping failed")

        # Free memory by dropping admin-only frames
        # (cashier-allowed pages can stay cached)
        cashier_pages = {
            key for label, key, accent, allowed in self.NAV_ITEMS
            if "Cashier" in allowed
        }
        # Also drop pages with role-dependent rendering so they rebuild
        # with the cashier-view treatment.
        pages_with_role_split = {"Inventory"}

        to_drop = [
            k for k in self.frames
            if k not in cashier_pages or k in pages_with_role_split
        ]
        for k in to_drop:
            try:
                frame = self.frames.pop(k)
                frame.destroy()
            except Exception:
                pass

        # Switch identity
        self.current_user = dict(self.GUEST_CASHIER)
        self.is_admin = False
        self.session_expires = None

        # Update POS in-place
        pos = self.frames.get("POS")
        if pos and hasattr(pos, "set_user"):
            pos.set_user(self.current_user)

        # Rebuild sidebar
        self._rebuild_sidebar_dynamic()

        # If current view is admin-only, drop to POS
        # (its frame.grid is still showing whatever was last opened)
        self.show_frame("POS")

    # ----- Navigation -----
    def _highlight_nav(self, key):
        for k, btn in self.nav_buttons.items():
            if k == key:
                btn.configure(fg_color=Theme.PRIMARY)
            else:
                btn.configure(fg_color="transparent")

    def _check_session(self) -> bool:
        """
        Admin-mode session timeout check. Cashier mode has no session.
        If admin's session expired, prompt for password to renew it.
        Returns True if access is allowed, False otherwise.
        """
        if not self.is_admin:
            # Should never reach here for cashier — but defensive: refuse.
            return False

        if self.session_expires and time.time() < self.session_expires:
            self.session_expires = time.time() + Config.SESSION_TIMEOUT_SEC
            return True

        # Session expired — re-authenticate the *current* admin
        username = self.current_user.get("username", "")
        dlg = ctk.CTkInputDialog(
            text=f"Admin session expired. Enter password for {username}:",
            title="Session Locked",
        )
        pwd = dlg.get_input()
        if pwd and self.db.authenticate(username, pwd):
            self.session_expires = time.time() + Config.SESSION_TIMEOUT_SEC
            return True
        messagebox.showerror("Locked", "Re-authentication failed. Returning to cashier mode.")
        # Auto-demote on failure
        self.is_admin = False
        self.current_user = dict(self.GUEST_CASHIER)
        self.session_expires = None
        self._rebuild_sidebar_dynamic()
        self.show_frame("POS")
        return False

    # Admin-only pages — cashier can't see these even if URL'd directly.
    # Pages NOT in this set are accessible to both cashier and admin.
    ADMIN_ONLY_PAGES = {
        "Dashboard", "Suppliers", "Formulas", "Reports",
        "Expenses", "ProfitLoss", "StockValuation", "Reorder",
        "AuditLog", "Users", "Settings",
        # Shipping is admin-only too (rider mgmt + payouts)
        "Shipping",
    }

    def show_frame(self, page_name):
        # Gate admin-only pages
        if page_name in self.ADMIN_ONLY_PAGES:
            if not self.is_admin:
                messagebox.showinfo(
                    "Admin Required",
                    "This section requires admin access.\n"
                    "Use the 'Admin Login' button at the bottom of the sidebar."
                )
                return
            # In admin mode: also enforce the session timeout
            if not self._check_session():
                return

        # Lazy-build if first time visiting this page
        frame = self._get_or_create_page(page_name)
        if frame is None:
            messagebox.showwarning("Error", f"Page '{page_name}' not found")
            return

        # Hide every currently-built page (cheap: just grid_forget)
        for f in self.frames.values():
            f.grid_forget()

        frame.grid(row=0, column=0, sticky="nsew")

        # Auto-refresh hook — prefer the page's `refresh()` if defined
        # (it handles per-page logic correctly), otherwise fall back
        # to the older load_* names.
        refresh_methods = (
            "refresh",
            "load_data", "load_inventory", "load_dashboard_data",
            "load_pending_bills", "load_customers",
            "load_suppliers", "load_pending",
        )
        for method in refresh_methods:
            if hasattr(frame, method):
                try:
                    getattr(frame, method)()
                except Exception:
                    logging.exception(f"Refresh failed for {page_name}.{method}")
                break

        self._highlight_nav(page_name)
        if hasattr(self, "toggle_btn"):
            self.toggle_btn.lift()
        if hasattr(self, "lbl_clock"):
            self.lbl_clock.lift()

    def change_password_popup(self):
        if not self._check_session():
            return

        win = ctk.CTkToplevel(self)
        win.title("Change Password")
        win.geometry("480x420")
        win.resizable(False, False)
        win.configure(fg_color=Theme.BG)
        win.lift(); win.focus_force(); win.grab_set()

        card = Card(win)
        card.pack(fill="both", expand=True, padx=20, pady=20)

        ctk.CTkLabel(card, text="Change Your Password",
                     font=Theme.F_H2, text_color=Theme.TEXT).pack(pady=(20, 4))
        ctk.CTkLabel(card,
                     text=f"User: {self.current_user.get('username')}",
                     font=Theme.F_SMALL,
                     text_color=Theme.TEXT_MUTED).pack(pady=(0, 12))

        ent_old = StyledEntry(card, placeholder_text="Current password", show="*")
        ent_old.pack(fill="x", padx=24, pady=4)

        ent_new = StyledEntry(card, placeholder_text="New password", show="*")
        ent_new.pack(fill="x", padx=24, pady=4)

        ent_confirm = StyledEntry(card, placeholder_text="Confirm new password", show="*")
        ent_confirm.pack(fill="x", padx=24, pady=4)

        lbl_err = ctk.CTkLabel(card, text="", text_color=Theme.DANGER,
                                font=Theme.F_SMALL)
        lbl_err.pack(pady=6)

        def do_change():
            username = self.current_user.get("username")
            if not self.db.authenticate(username, ent_old.get()):
                lbl_err.configure(text="Current password is wrong")
                return
            new_pw = ent_new.get()
            if len(new_pw) < 4:
                lbl_err.configure(text="New password must be at least 4 characters")
                return
            if new_pw != ent_confirm.get():
                lbl_err.configure(text="Passwords do not match")
                return
            ok, msg = self.db.reset_user_password(
                self.current_user.get("id"), new_pw
            )
            if ok:
                self.db.log_audit(self.current_user,
                                    "PASSWORD_CHANGED", "user",
                                    entity_id=self.current_user.get("id"))
                messagebox.showinfo("Success", "Password changed successfully")
                win.destroy()
            else:
                lbl_err.configure(text=msg)

        PrimaryButton(card, text="Update Password",
                      command=do_change, width=220).pack(pady=(8, 14))

    def on_closing(self):
        if messagebox.askokcancel(
            "Exit",
            "Close the application?\nA backup will be saved automatically."
        ):
            try:
                self.db.backup_database()
            except Exception:
                logging.exception("Backup on close failed")
            self.destroy()


# ============================================================
# ENTRY POINT
# ============================================================
def main():
    setup_logging()
    install_global_excepthook()

    # 1. Ensure DB folder exists; create DB
    os.makedirs(Config.DB_FOLDER, exist_ok=True)
    db = DatabaseManager()

    # 2. First-run setup ONLY if no admin exists yet.
    #    After this, the app always opens directly in cashier mode.
    if not db.has_admin():
        setup = FirstRunSetupWindow(db)
        setup.mainloop()
        if not setup.setup_done:
            return  # user closed the setup window

    # Make sure the theme is configured even if we skipped setup
    # (FirstRunSetupWindow normally does this on construction).
    import tkinter as _tk
    try:
        _tmp_root = _tk.Tk()
        configure_for_screen(_tmp_root.winfo_screenwidth(),
                              _tmp_root.winfo_screenheight())
        _tmp_root.destroy()
    except Exception:
        pass

    # 3. Main app — starts in cashier mode
    app = IronStoreApp(db)
    app.mainloop()


if __name__ == "__main__":
    main()
