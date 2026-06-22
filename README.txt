============================================================
  IronStoreERP — Zain Zahid Traders
  Version 2.4
============================================================

A desktop Point-of-Sale, inventory, accounting, and management
system for a hardware/iron/pipe store, built with Python and
CustomTkinter.

This is v2.4 — adds a no-login cashier counter mode with
admin promotion via a sidebar button. See CHANGELOG section
at the bottom for the full history.


------------------------------------------------------------
  TABLE OF CONTENTS
------------------------------------------------------------
  1. Quick Start
  2. First Run Setup
  3. User Roles
  4. Module Guide
  5. Folder Layout
  6. Running Tests
  7. Backup & Recovery
  8. Troubleshooting
  9. CHANGELOG


------------------------------------------------------------
  1. QUICK START
------------------------------------------------------------

Prerequisites:
  - Python 3.10 or newer (Windows recommended for thermal
    printing; Linux/macOS work for everything else)

Install:

    git clone <your-repo> IronStoreERP
    cd IronStoreERP
    python -m venv .venv
    .venv\Scripts\activate          (Windows)
    source .venv/bin/activate       (Linux/macOS)
    pip install -r requirements.txt

Run:

    python main.py


------------------------------------------------------------
  2. FIRST RUN SETUP
------------------------------------------------------------

On the very first launch:
  1. A one-time setup window appears asking you to create an
     admin password. Pick something memorable.
  2. After setup, the main window opens directly in
     CASHIER MODE — no password required, ready to ring sales.

On every launch AFTER the first one:
  - The app opens directly in cashier mode. No login screen.
  - The cashier can start selling immediately.
  - At the bottom of the sidebar there is an "🔐 Admin Login"
    button. Click it, enter the admin password, and the
    sidebar instantly reveals all admin features.
  - In admin mode, the sidebar shows a "🔓 Switch to Cashier
    Mode" button to lock things back down when handing the
    counter off to a staff member.

This means a typical day looks like:
  Morning   →  Open the app, it's in cashier mode.
                Open the cash drawer in Cash Day Book.
  Throughout →  Cashier rings sales freely. No password
                anywhere in the workflow.
  As needed  →  Owner clicks Admin Login, does reports /
                expenses / inventory adjustments, then
                switches back to cashier mode.
  Evening   →  Close the cash drawer, exit. A backup is
                taken automatically.

Forgot the admin password?  See section 8 (Troubleshooting).


------------------------------------------------------------
  3. USER ROLES
------------------------------------------------------------

There are exactly two roles, and the app starts in cashier
mode by default. NO LOGIN is required to use cashier features.

  CASHIER MODE (default — no password)
    The counter terminal is always ready. Visible pages:
      - POS (sell items, returns)
      - Inventory (read-only, NO cost prices shown)
      - Customers (view + add)
      - Customer Ledger (receive payments)
      - Cash Day Book (open / close shift)
      - Bills (browse, reprint)
      - Pending Bills (receive payments)

  ADMIN MODE (password protected)
    Reached via the "🔐 Admin Login" button at the bottom
    of the sidebar. Once promoted, you also see:
      - Dashboard
      - Shipping (rider management & payouts)
      - Suppliers
      - Rate Updates (bulk price changes)
      - Expenses
      - Profit & Loss
      - Stock Valuation
      - Reorder Alerts
      - Reports & History
      - Audit Log
      - Users (add / disable cashiers)
      - Settings

    Admin mode has a 15-minute idle timeout. After that,
    the app auto-returns to cashier mode (the cashier can
    keep working; admin re-enters the password to unlock
    again).

    Click "🔓 Switch to Cashier Mode" anytime to lock
    admin features back down (e.g. when handing the
    counter to a staff member or stepping away).

ADDING CASHIER ACCOUNTS (optional)
  By default there's no per-cashier login — anyone at the
  counter can sell. If you want per-cashier accountability:
    Admin → Users → "Add User" → role: Cashier
  Once added, you can rebuild the flow to log each cashier
  in by name (the underlying authenticate() and audit log
  fully support this — see v2.4 changelog).

  The system enforces that the last active Admin cannot be
  disabled, so you can never lock yourself out.


------------------------------------------------------------
  4. MODULE GUIDE
------------------------------------------------------------

Each item below corresponds to a sidebar nav entry.

DASHBOARD (Admin only)
  Three KPI cards (today's sale, profit, orders), low-stock
  alerts with supplier contact info, and recent bills list.

SELL ITEM / POS
  Fast cashier workflow:
    - Search by name OR scan a barcode (auto-selects item)
    - Cart with running totals
    - Customer auto-complete by name or phone
    - Discount field with Rs / % toggle (cashiers limited
      by max-discount setting, admin always uncapped)
    - Shipping fee for COD deliveries
    - Old balance shown if customer has dues
    - Counter Sale vs Delivery/COD modes
    - Sale / Return mode toggle
  Every checkout writes to: sales table, customer_ledger,
  cash_ledger, audit_log.

INVENTORY
  Tabbed left panel (Add New / Restock / Edit-Delete) and
  filterable table on the right. Categories: Hardware,
  Iron, Pipe, Round Pipe, Prime Pipe.

  Edit tab also lets you set:
    - Barcode (must be unique across inventory)
    - Suggested reorder quantity
    - Sale unit, purchase unit, and conversion factor
      (e.g. buy by box of 12, sell per piece)

  Import from Excel/CSV: pick the type, choose the file,
  rows are imported with proper schema mapping.

SHIPPING (Riders) (Admin only)
  Add / track riders. Each COD bill creates a shipping_ledger
  row. Pay riders single-bill or in bulk. Payouts hit
  cash_ledger so the books stay accurate.

CUSTOMERS
  Customer list with running balance. Click "Add Customer"
  to register one. Balance shown in red (owes you) or green
  (you owe them / advance).

SUPPLIERS (Admin only)
  Supplier list with running balance, plus ledger view per
  supplier (bills you received, payments you made) and a list
  of items they supply.

CUSTOMER LEDGER
  Pick a customer, see their full debit/credit history.
  Receive payment — applied FIFO to oldest outstanding bill
  first (international accounting standard). If the payment
  exceeds outstanding bills, the remainder becomes an
  advance (negative customer balance).

RATE UPDATES (Admin only)
  Bulk price updates for pipe (by gauge) and iron, plus a
  "smart" cost-price update for hardware that preserves the
  existing margin.

CASH DAY BOOK
  Open the cash drawer with the morning's opening cash.
  See live cash-in / cash-out / expected balance.
  Close at end of day: enter counted cash, system computes
  variance, you optionally add a reason. Every shift is
  recorded in cash_sessions; the audit log captures who
  opened/closed and the variance.

EXPENSES (Admin only)
  Record daily expenses (Rent, Electricity, Salary, Fuel...).
  Categories are seeded but you can add more.
  When paid by Cash, a cash_ledger row is auto-written so
  the Cash Day Book stays accurate.
  KPI cards: today / this month / filtered total.

PROFIT & LOSS (Admin only)
  Standard accounting layout:
      Revenue
    - Returns
    = Net Sales
    - Cost of Goods Sold
    = Gross Profit
    - Expenses
    = Net Profit
  Quick-range buttons: Today / This Month / This Year.
  Expenses are broken out by category with percentage shares.

STOCK VALUATION (Admin only)
  Total worth of inventory at cost and at retail, broken
  down by category. Useful for end-of-month accounting.
  CSV export.

REORDER ALERTS (Admin only)
  Items at or below their alert threshold, with suggested
  order quantity, supplier name/phone, and estimated cost.
  Select a row and click "💬 WhatsApp Supplier" to open
  WhatsApp with a pre-filled message in the supplier's chat.

REPORTS & HISTORY (Admin only)
  Daily / Weekly / Monthly / Yearly tabs with KPI cards
  and transaction list. Export to CSV or Excel (Excel has
  styled headers, zebra striping, KPI summary).

BILLS
  All-bills browser. Filter by status (All / Paid / Pending
  / Returns), date range, customer name, or bill ID. Click
  a bill to see its line items. Reprint the PDF or open the
  bill's folder on disk.

PENDING PAYMENTS
  Bills with outstanding balance. Filter by date or customer
  name. Receive payment for a specific bill (double-click
  a row or click the button). Updates sales.bill_paid AND
  customer.current_balance AND customer_ledger AND
  cash_ledger — so it stays in sync with the Customer
  Ledger page no matter which path you use.

AUDIT LOG (Admin only)
  Immutable trail of who did what. Logs:
    - Logins / logouts
    - Sales / returns
    - Bill payments
    - Inventory changes (barcode, reorder, UOM)
    - Expenses (added / deleted)
    - Cash session open / close
    - User management
    - Settings changes
  Filter by date / user / action; export to CSV.

USERS (Admin only)
  Add new admin/cashier accounts; reset passwords; disable
  or re-enable users. The last active admin cannot be
  disabled (system-enforced).

SETTINGS (Admin only)
  - Thermal printer name (used when checkout has "Print" on)
  - Max discount % a cashier can apply (0 = no limit)
  - Default low-stock alert for new items
  - Receipt footer text


------------------------------------------------------------
  5. FOLDER LAYOUT
------------------------------------------------------------

  IronStoreERP/
   ├── main.py                  Entry point (login + shell)
   ├── config.py                Theme, paths, constants
   ├── requirements.txt
   ├── README.txt               This file
   ├── icon.ico                 App icon (Windows)
   │
   ├── database/
   │   ├── db_manager.py        All SQL + auth + backups
   │   └── store_data.db        Created on first run (gitignored)
   │
   ├── logic/
   │   ├── bill_manager.py      PDF receipt generation
   │   ├── sales_manager.py     Pure-function cart math
   │   └── direct_print.py      Windows thermal printing
   │
   ├── ui/
   │   ├── components.py        Theme + reusable widgets
   │   ├── styles.py            Legacy compatibility shim
   │   ├── dashboard_page.py
   │   ├── pos_page.py
   │   ├── inventory_page.py
   │   ├── customers_page.py
   │   ├── suppliers_page.py
   │   ├── customer_ledger_page.py
   │   ├── formulas_page.py
   │   ├── reports_page.py
   │   ├── pending_page.py
   │   ├── bills_page.py
   │   ├── shipping_page.py
   │   ├── return_popup.py
   │   ├── cash_daybook_page.py    (v2.3)
   │   ├── expenses_page.py        (v2.3)
   │   ├── profit_loss_page.py     (v2.3)
   │   ├── stock_valuation_page.py (v2.3)
   │   ├── reorder_page.py         (v2.3)
   │   ├── audit_log_page.py       (v2.3)
   │   ├── users_page.py           (v2.3)
   │   └── settings_page.py        (v2.3)
   │
   ├── tests/
   │   ├── test_sales_manager.py
   │   └── test_db_manager.py
   │
   ├── bills/                   Generated PDFs (gitignored)
   ├── backups/                 Rotated DB backups (gitignored)
   └── app_errors.log           Rotating log (gitignored)


------------------------------------------------------------
  6. RUNNING TESTS
------------------------------------------------------------

    python -m pytest tests/ -q

You should see 39 tests passing in under 15 seconds.

Test coverage includes:
  - Sales math (cart totals, line items, returns)
  - Authentication (admin + cashier)
  - Inactive users cannot log in
  - Last admin cannot be disabled
  - SHA-256 → bcrypt password migration
  - Customer phone-number normalization (dedup)
  - Atomic stock updates (oversell rejected)
  - Cash refunds writing cash_ledger entries
  - FIFO payment allocation across pending bills
  - Advance payments (customer credit)
  - Bills listing filters
  - Audit log entries
  - Expenses + P&L math
  - Stock valuation
  - Cash sessions (open / close / variance)
  - Barcode uniqueness
  - Reorder suggestions
  - Settings persistence


------------------------------------------------------------
  7. BACKUP & RECOVERY
------------------------------------------------------------

When you exit the app, it automatically takes a backup of
the database into the backups/ folder. The system:
  - Skips backup if last one was less than 10 minutes ago
    (avoids backup spam when you exit/relaunch quickly)
  - Keeps the 30 newest backups
  - Older backups are auto-pruned

To restore: stop the app, copy the desired backup file from
backups/ over database/store_data.db, then restart.

The database file IS the data. Keep periodic copies of the
backups/ folder somewhere safe (USB, cloud, etc.).


------------------------------------------------------------
  8. TROUBLESHOOTING
------------------------------------------------------------

App won't start
  Look at app_errors.log in the project root. Every crash
  writes a stack trace there.

"Page Error: Could not open X"
  The lazy-loaded page failed to build. Check app_errors.log
  for the actual exception. Often a missing dependency
  (run `pip install -r requirements.txt` again).

Printer doesn't print
  - Only works on Windows (pywin32-based direct print).
  - Settings page → confirm the printer name matches
    exactly what appears in Windows "Printers & scanners".
  - The PDF is always saved either way — check bills/<date>/.

Forgot your admin password
  This is recoverable but requires manual DB edit. Easiest:
  back up your DB, then delete the admin row from the
  `users` table and restart the app — it will prompt you
  to create a new admin on next launch.

Login screen shows "Incorrect username or password"
  - Username is case-insensitive but the password is case-
    sensitive.
  - Check the user is not disabled (Admin → Users).

Bills page shows old data
  Click "↻ Refresh" or close-and-reopen the app.

Cash Day Book shows wrong opening cash
  The session is the source of truth. If you opened with
  the wrong amount, close it (any counted value), then
  open a new session with the correct number. The variance
  on the closed session will be a record of the correction.


------------------------------------------------------------
  9. CHANGELOG
------------------------------------------------------------

v2.4 — No-login cashier counter, admin promotion
  - The app now opens DIRECTLY in cashier mode. No login
    screen. Cashier can ring sales immediately.
  - At the bottom of the sidebar is an "Admin Login" button.
    Click it, enter the admin password, and the sidebar
    instantly unlocks all 12 admin pages — no app restart
    needed.
  - Admin can press "Switch to Cashier Mode" anytime to
    lock things back down. The admin-only cached pages are
    dropped from memory at that point (clean handoff).
  - First-run setup window still appears the very first
    time someone launches the app (to create the admin
    password). After that, it never appears again.
  - Admin session timeout: 15 minutes of idle navigation
    in admin mode triggers an auto re-prompt for password.
    If the prompt is cancelled, the app falls back to
    cashier mode gracefully (cashier can keep working).
  - Audit log still records every sale (with cashier_name
    = "cashier" while in cashier mode) and tracks ADMIN_LOGIN
    + ADMIN_LOGOUT events.
  - Inventory page rebuilds itself on mode switch so the
    Cost column appears/disappears correctly.
  - POS dynamically updates its role identity so the
    cashier-discount-cap turns off when admin promotes.

v2.3 — Production-ready: 12 new modules
  - Multi-user system: Admin + Cashier roles
    Cashier sees a restricted subset of the app, never sees
    cost prices, can't access reports or settings. Last
    active admin cannot be disabled.
    Sidebar shows current user with role badge, plus a
    "Switch User" button.
  - Audit Log: every sensitive operation is recorded
    (logins, sales, returns, payments, inventory changes,
    expenses, cash sessions, settings, user management).
    Admin can filter by date/user/action and export CSV.
  - Cash Day Book: open a session with opening cash, see
    live in/out/expected totals, close with counted cash
    and variance. Variance gets logged with a reason.
  - Expenses: full CRUD with categories (Rent, Electricity,
    Salary...). Cash-paid expenses auto-write to cash_ledger.
  - Profit & Loss Statement: revenue, COGS, gross profit,
    expenses-by-category, net profit. Quick range buttons.
  - Stock Valuation: total inventory worth at cost and
    retail, broken down by category. CSV export.
  - Reorder Alerts: smart suggestions with supplier contact
    info and a WhatsApp button that opens a pre-filled
    message.
  - Discount module in POS: Rs or % toggle, cashier limit
    enforced via Settings → "Max cashier discount %".
    Discount is distributed proportionally across cart
    items so profit math stays consistent.
  - Barcode support: a barcode field per item, indexed for
    fast lookup. POS search box auto-selects on exact
    barcode match (acts like a scanner input).
  - Multi-unit inventory: sale unit, purchase unit, and
    conversion factor per item (e.g. buy by box of 12,
    sell per piece).
  - Settings page: printer name, max cashier discount %,
    default low-stock alert, receipt footer text. All
    persisted in the settings table.
  - Excel export on reports (openpyxl): styled headers,
    zebra striping, KPI summary on top, bordered cells.
  - 12 new DB tests covering all the above; 39 tests total.

v2.2 — Bills page, FIFO payment allocation, lazy loading
  - New Bills page: unified browser for every bill with
    filters (status, date range, search). Reprint PDF.
  - FIFO payment allocation: paying via Customer Ledger
    now updates sales.bill_paid for the oldest pending
    bill(s), so the Pending Bills page reflects the same
    reality. This fixed a critical sync bug.
  - Lazy page loading: only POS is built at startup; every
    other page is built on first nav click and cached.
    Faster startup, lower RAM.
  - App icon loaded on Windows.

v2.1 — Readability, responsiveness, ledger audit
  - Larger fonts everywhere; scales 14pt → 18pt based on
    screen size. Comfortable for weak eyesight.
  - Responsive layout: window size, sidebar width, paddings
    adapt to screen tier (≤ 1280 / 1599 / 1919 / ≥ 1920).
  - Pending Bills page rewritten with KPI strip, double-
    click-to-receive-payment, overpayment warning.
  - Customer Ledger page: fixed suggestion-list parsing
    bug, added refresh() that re-reads the active customer,
    debit/credit color tags, empty-state hint.
  - 3 new DB tests; 23 tests total.

v2.0 — Initial audit + rewrite
  CRITICAL FIXES
  - C1: SyntaxError in bill_manager.py that prevented app
    from starting on a clean clone. Rewrote module, added
    missing ThermalPrinter import, actually call
    print_receipt() after generating PDF.
  - C2: Added db.fetch_bill_items() — return popup was
    calling a method that didn't exist.
  - C3: Added db.update_item_smart_cp() and
    db.search_hardware_items() — formulas page was calling
    methods that didn't exist.

  SECURITY
  - H2: Removed hardcoded admin password hash from source.
    First-run setup now prompts the user.
  - H3: Migrated from unsalted SHA-256 to bcrypt (cost
    factor 12). Existing legacy hashes are transparently
    rehashed on next successful login.
  - H4: Single sign-in at app start + 15-minute session
    timeout, replacing the per-page password prompt.

  DATA INTEGRITY
  - H5: Cash refunds and rider payouts now write proper
    rows to a new cash_ledger table.
  - H6: Removed startup backup; on-shutdown backup is now
    debounced (10-min floor) and rotated (keeps newest 30).
  - M2: Stock updates use a single conditional UPDATE,
    eliminating SELECT-then-UPDATE race conditions.
  - M7: Ledger balances computed in Python and written
    explicitly instead of read-after-write subqueries.
  - M8: Receipt PDFs use auto_page_break=True; long carts
    no longer overflow into the footer.

  USABILITY
  - M1: execute_query() now raises DatabaseError on failure.
  - M3: Customers matched on (name, normalized phone).
  - M4: Hardware Smart Update uses a dropdown by id, not a
    free-text LIKE.
  - M5: Reports' order count excludes shipping-only entries.
  - M6: UI uses dict["column_name"] not positional indices.

  UI POLISH
  - New centralized Theme with deep professional blue +
    teal accent palette.
  - Reusable widgets: Card, KPICard, PrimaryButton, etc.
  - Dark sidebar with hover states.

  OTHER
  - requirements.txt now lists all dependencies.
  - .gitignore.
  - Bill IDs include 2-char random suffix.
  - Centralized format_pkr() helper.
  - Rotating log file with global excepthook.


------------------------------------------------------------
  CREDITS
------------------------------------------------------------

  Original system by Zain Zahid.
  v2.0 → v2.3 audit, rewrite, and feature additions completed
  on a per-chunk basis with comprehensive test coverage.

  All 39 tests pass on a clean clone.
  Cold start completes under 1 second.
  Tested on Linux (dev) and Windows (deployment).
