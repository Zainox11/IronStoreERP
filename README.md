# 🛠️ IronStoreERP — Zain Zahid Traders
[![Python Version](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![License](https://img.shields.io/badge/license-Proprietary-red.svg)]()

A desktop Point-of-Sale (POS), inventory, accounting, and management system specifically designed for a hardware/iron/pipe store, built using **Python** and **CustomTkinter**.

This is **v2.4** — featuring a no-login cashier counter mode with instant admin promotion via the sidebar.

---

## 📋 Table of Contents
1. [Quick Start](#-1-quick-start)
2. [First Run Setup](#-2-first-run-setup)
3. [User Roles](#-3-user-roles)
4. [System Architecture & Data Flows](#-4-system-architecture--data-flows)
   - [High-Level Architecture](#high-level-architecture)
   - [Sales Transaction Sequence](#sales-transaction-sequence)
   - [Database Schema (ERD)](#database-schema-erd)
   - [FIFO Customer Payment Flow](#fifo-customer-payment-flow)
   - [Cash Session Reconciliation](#cash-session-reconciliation)
   - [Security & Timeout Controls](#security--timeout-controls)
5. [Module Guide](#-5-module-guide)
6. [Folder Layout](#-6-folder-layout)
7. [Running Tests](#-7-running-tests)
8. [Backup & Recovery](#-8-backup--recovery)
9. [Troubleshooting](#-9-troubleshooting)
10. [Changelog](#-10-changelog)
11. [Credits](#-11-credits)

---

## ⚡ 1. Quick Start

### Prerequisites
* **Python 3.10** or newer (Windows is recommended for direct thermal printing; Linux/macOS are supported for all other operations).

### Installation

```bash
# Clone the repository
git clone <your-repo> IronStoreERP
cd IronStoreERP

# Create and activate a virtual environment
python -m venv .venv
# On Windows:
.venv\Scripts\activate
# On Linux/macOS:
source .venv/bin/activate

# Install dependencies
pip install -r requirements.txt
```

### Run the Application

```bash
python main.py
```

---

## ⚙️ 2. First Run Setup

> [!IMPORTANT]
> **One-Time Password Configuration**
> On the very first launch, a setup window will prompt you to create a secure Admin password. Please choose a memorable password, as this controls access to sensitive administrative modules.

### Daily Workflow Pattern
1. **Morning**: Open the application. It boots directly into **Cashier Mode** (no password prompt). Open the cash drawer session via the **Cash Day Book**.
2. **Throughout the Day**: Cashiers ring up sales, register customer payments, and record returns freely.
3. **As Needed**: The admin/owner clicks **🔐 Admin Login** at the bottom of the sidebar, inputs the credentials, manages inventory costs, views P&L statements, or updates rates, then clicks **🔓 Switch to Cashier Mode** to lock the system again.
4. **Evening**: Close the cash drawer session, exit the application. A database backup is automatically captured and rotated.

---

## 👥 3. User Roles

The application enforces two access levels to secure business data.

| Feature / Page | Cashier Mode (Default, No Login) | Admin Mode (Password Locked) |
| :--- | :---: | :---: |
| **POS / Cashier Desk** | Yes | Yes |
| **Inventory (Read-Only)** | Yes (Cost Price Hidden) | Yes (Cost Price Visible) |
| **Customers & Ledger** | Yes (Add / View) | Yes (Full Access) |
| **Cash Day Book** | Yes (Open / Close shift) | Yes |
| **Bills & Reprints** | Yes | Yes |
| **Pending Payments** | Yes | Yes |
| **Dashboard KPIs** | No | Yes |
| **Rider & Shipping Ledger** | No | Yes |
| **Suppliers & Ledger** | No | Yes |
| **Rate Updates (Bulk)** | No | Yes |
| **Expenses (P&L Impact)** | No | Yes |
| **Profit & Loss Page** | No | Yes |
| **Stock Valuation** | No | Yes |
| **Reorder Alerts & WhatsApp** | No | Yes |
| **Audit Log (Immutable)** | No | Yes |
| **User & Password Management** | No | Yes |
| **System Settings** | No | Yes |

---

## 🏗️ 4. System Architecture & Data Flows

### High-Level Architecture
The system follows a three-tier architectural layout:
1. **Presentation Layer (UI)**: Built with CustomTkinter. To keep startup memory footprint low (<1 second start), pages (except POS) are lazy-loaded on demand and cached.
2. **Business Logic Layer**: Handles cart mathematics, invoice PDF rendering, and direct printing interfaces.
3. **Data Access Layer**: Centered around SQLite via a custom `DatabaseManager` that implements foreign key checks, transaction safety, and backup rotations.

```mermaid
graph TD
    subgraph UI ["Presentation Layer (Tkinter / CustomTkinter)"]
        main["main.py (App Shell & Navigation)"]
        pos["pos_page.py (POS / Sell Item)"]
        inv["inventory_page.py"]
        ledger["customer_ledger_page.py"]
        cash["cash_daybook_page.py"]
        exp["expenses_page.py"]
        reports["reports_page.py"]
        others["Other Pages (Suppliers, Shipping, Users, Settings, etc.)"]
    end

    subgraph Logic ["Business Logic Layer"]
        sm["sales_manager.py (Cart Math)"]
        bm["bill_manager.py (PDF Generator)"]
        dp["direct_print.py (Thermal Print API)"]
    end

    subgraph DB ["Data Access Layer (SQLite)"]
        dbm["db_manager.py (DatabaseManager)"]
        sqlite[("store_data.db")]
    end

    %% Navigation & Loading
    main -->|Lazy Loads| UI
    main --> dbm
    
    %% Interactions
    pos --> sm
    pos --> dbm
    pos --> bm
    bm --> dp
    
    inv --> dbm
    ledger --> dbm
    cash --> dbm
    exp --> dbm
    reports --> dbm
    others --> dbm
    
    dbm --> sqlite
```

---

### Sales Transaction Sequence
Below is the sequence of interactions when ringing up a sale:

```mermaid
sequenceDiagram
    autonumber
    actor Cashier
    participant UI as pos_page.py
    participant Logic as sales_manager.py
    participant DB as db_manager.py
    participant SQLite as store_data.db
    participant PDF as bill_manager.py
    participant Print as direct_print.py

    Cashier->>UI: Scan Barcode / Add Item to Cart
    UI->>DB: find_item_by_barcode() / Search
    DB->>SQLite: Query Item
    SQLite-->>DB: Item Details
    DB-->>UI: Item (Name, Price, CP, Stock)
    
    Cashier->>UI: Enter Discount/Paid Amount & Click Checkout
    UI->>Logic: calculate_cart_totals(cart, shipping, prev_balance, paid)
    Logic-->>UI: Totals (bill_total, grand_total, net_payable, closing_balance)
    
    UI->>DB: process_sale_transaction(bill_id, cart_items, total_bill, customer_id, paid_amount, ...)
    Note over DB, SQLite: DB starts transaction block
    
    DB->>SQLite: 1. Update stock quantities (Atomic subtraction check)
    DB->>SQLite: 2. Insert sales rows for each item (Sales Table)
    DB->>SQLite: 3. Update customer's current balance (if customer is selected)
    DB->>SQLite: 4. Write to customer_ledger & cash_ledger
    DB->>SQLite: 5. Write shipping_ledger row (if COD/Rider selected)
    
    SQLite-->>DB: Transaction Success
    Note over DB, SQLite: DB commits transaction
    DB-->>UI: "Transaction Successful"

    UI->>PDF: generate_bill_pdf(bill_id, customer_details, cart_items, totals)
    PDF->>PDF: Save PDF to bills/YYYY-MM-DD/
    PDF->>Print: send_to_thermal_printer(pdf_path)
    Print-->>Cashier: Physical Receipt Printed
```

---

### Database Schema (ERD)
The entity-relationship mapping ensures data constraints are maintained across accounting and operational actions:

```mermaid
erDiagram
    users {
        int id PK
        string username
        string password
        string role
        int is_active
    }
    inventory {
        int id PK
        string name
        string category
        string item_type
        real cost_price
        real selling_price
        real stock_qty
        real stock_weight
        string barcode
        real reorder_qty
    }
    sales {
        int id PK
        string bill_id FK
        string date_time
        int customer_id FK
        string customer_name
        string item_name
        real quantity_sold
        real total_amount
        real profit
        int is_return
        real bill_paid
        real discount
        string cashier_name
    }
    customers {
        int id PK
        string name
        string phone
        string address
        real current_balance
    }
    customer_ledger {
        int id PK
        int customer_id FK
        string date_time
        string description
        real debit
        real credit
        real balance
    }
    cash_ledger {
        int id PK
        string date_time
        string description
        real cash_in
        real cash_out
        string ref_bill_id
    }
    cash_sessions {
        int id PK
        string opened_at
        string closed_at
        real opening_cash
        real expected_cash
        real counted_cash
        real variance
    }
    suppliers {
        int id PK
        string name
        string phone
        real balance
    }
    supplier_ledger {
        int id PK
        int supplier_id FK
        string date_time
        string description
        real debit
        real credit
        real balance
    }

    users ||--o{ sales : "processes"
    customers ||--o{ sales : "places"
    customers ||--o{ customer_ledger : "has"
    suppliers ||--o{ supplier_ledger : "has"
    inventory ||--o{ sales : "sold in"
```

* **`sales` & `inventory`**: Rings update `inventory.stock_qty` (or `stock_weight` for iron products) and insert corresponding sale rows.
* **`sales` & `customers`**: Unpaid balances on checkout update `customers.current_balance` directly.
* **`customer_ledger`**: Logs every transaction debit/credit to maintain an audit-friendly customer statement.
* **`cash_ledger`**: Serves as the cash register ledger. All physical cash flows (sales, refunds, cash expenses, payouts) write to this table.
* **`cash_sessions`**: Tracks opening cash, aggregates ledger flows since session open, and computes variance against final counted cash.

---

### FIFO Customer Payment Flow
Customer ledger payments are applied to outstanding unpaid invoices using the FIFO (First-In, First-Out) method, ensuring accounting accuracy.

```mermaid
graph TD
    Start[Customer Payment Received] --> GetBal[Fetch customer's current balance]
    GetBal --> FetchBills[Query customer's unpaid sales bills ordered by Date ASC]
    FetchBills --> Loop{Remaining Payment > 0?}
    
    Loop -- Yes --> CheckBill{Any unpaid bills left?}
    CheckBill -- Yes --> Apply[Apply payment to oldest bill's bill_paid]
    Apply --> Deduct[Deduct applied amount from remaining payment]
    Deduct --> Loop
    
    CheckBill -- No --> Advance[Apply remainder as Advance Credit]
    Loop -- No --> UpdateCust[Update customers.current_balance]
    
    Advance --> UpdateCust
    UpdateCust --> WriteLedger[Write row to customer_ledger]
    WriteLedger --> WriteCash[Write cash_in to cash_ledger]
    WriteCash --> End[End Process]
```

---

### Cash Session Reconciliation
This process guarantees the physical cash drawer balances align perfectly with software logs at closing:

```mermaid
graph TD
    Open[Open Session: Enter opening_cash] --> CreateSession[Insert row in cash_sessions]
    CreateSession --> Transactions[Perform Sales, Refunds, Expenses, Payments]
    Transactions --> WriteLedger[Write cash_in / cash_out to cash_ledger]
    
    subgraph Closing the Shift
        Close[Close Session: Count physical cash] --> FetchLedger[Sum all cash_in & cash_out since session opened]
        FetchLedger --> CalcExpected[expected_cash = opening_cash + cash_in - cash_out]
        CalcExpected --> CalcVariance[variance = counted_cash - expected_cash]
        CalcVariance --> UpdateSession[Update cash_sessions with expected, counted, and variance]
    end
```

---

### Security & Timeout Controls
1. **Cashier Mode (Default)**: Opens immediately on startup. Restricted access prevents reading product cost prices, viewing settings, modifying users, or viewing profit margins.
2. **Admin Mode**: Accessible by clicking **🔐 Admin Login** in the sidebar. Unlocks all dashboards, P&L statements, stock valuations, and user setups.
3. **15-Minute Timeout**: If the admin is idle for 15 minutes, the session is cleared, and the UI drops back to Cashier Mode.

---

## 📦 5. Module Guide

### Dashboard *(Admin Only)*
* Displays high-level KPIs: Today's Sales, Net Profit, and Order Counts.
* Highlights low-stock items with direct supplier details.
* Renders a list of the day's recent transactions.

### Sell Item / POS
* **Fast Checkout**: Barcode scanning automatically adds matching items to the cart. Search supports keyword autocomplete.
* **Smart Discounts**: Toggle between Percentage (%) and Flat Amount (Rs). Cashiers are restricted by a maximum discount limit defined in Settings, whereas admins are uncapped.
* **Delivery/COD Support**: Integrates shipping/rider logs and shipping charges into the transaction receipt.
* **Returns**: Simple return toggle to reverse transactions, update ledger history, and restock items safely.

### Inventory
* Dual-pane layout: Management (Add / Restock / Edit) on the left, interactive data table on the right.
* Categories: Hardware, Iron, Pipe, Round Pipe, and Prime Pipe.
* Unit-of-Measure (UOM) conversions (e.g. buying by box, selling by piece).
* Bulk importing support via Excel/CSV templates.

### Shipping (Riders) *(Admin Only)*
* Rider registry and payout ledger.
* Supports paying riders for individual deliveries or in bulk.
* Payouts write ledger entries to keep cash registers balanced.

### Customers
* Interactive directory showing current balances. Red values represent outstanding debt; green values indicate customer credit (advances).

### Suppliers *(Admin Only)*
* Directory showing running supplier balances, ledger logs (bills vs. payments), and product mappings.

### Customer Ledger
* Displays full transaction history (debits and credits).
* Accepts custom payments, applying them automatically to the oldest pending invoices via FIFO.

### Rate Updates *(Admin Only)*
* Allows bulk updates of pricing for iron and pipe categories (by gauge).
* Hardware price adjustments support a "smart update" that maintains existing profit margins.

### Cash Day Book
* Simple interface to start the day's shift and count drawer cash at night.
* Logs variances into the audit log.

### Expenses *(Admin Only)*
* Records overhead expenses (rent, electricity, salaries, transport, etc.).
* Cash expenses automatically deduct from the cash ledger balance.

### Profit & Loss *(Admin Only)*
* Dynamic financial summary: Gross Sales, Returns, Net Sales, Cost of Goods Sold (COGS), Operating Expenses, and Net Profit.
* Quick date filtering (Today / This Month / This Year).

### Stock Valuation *(Admin Only)*
* Tallies total inventory asset value at cost price and retail price. Supports CSV export.

### Reorder Alerts *(Admin Only)*
* Shows items below threshold. Includes a WhatsApp button to send a pre-formatted order sheet to the supplier's number.

### Reports & History *(Admin Only)*
* Multi-range performance analytics with styled Excel/CSV export capability (zebra-striping, math formulas, summaries).

### Bills
* Archive of all issued invoices. Filterable by payment status, customer, date, or invoice number.

### Pending Payments
* Specific list of outstanding/unpaid invoices. Allows direct allocation of cash to specific bills.

### Audit Log *(Admin Only)*
* Immutable, system-generated log of all critical changes (logins, price changes, deleted records, backups) for accountability.

---

## 📂 6. Folder Layout

```text
IronStoreERP/
├── main.py                  # Application entry point (navigation, main window shell)
├── config.py                # Styling, paths, database configuration, constants
├── requirements.txt         # Package dependencies
├── README.md                # This documentation file
├── icon.ico                 # Application system icon
│
├── database/
│   ├── db_manager.py        # SQLite Database Manager (transactions, audit, user auth)
│   └── store_data.db        # Core database (Created on first run, gitignored)
│
├── logic/
│   ├── bill_manager.py      # PDF receipt generation engine (ReportLab)
│   ├── sales_manager.py     # Pure-function cart calculations & discount distribution
│   └── direct_print.py      # Windows Win32 API direct thermal printing interface
│
├── ui/
│   ├── components.py        # Centralized CustomTkinter widgets (Cards, KPI, Buttons)
│   ├── styles.py            # Legacy theme compatibility layer
│   ├── dashboard_page.py    # Admin Dashboard
│   ├── pos_page.py          # POS Terminal
│   ├── inventory_page.py    # Product Inventory
│   ├── customers_page.py    # Customers
│   ├── suppliers_page.py    # Suppliers
│   ├── customer_ledger_page.py # Customer Ledger & Payments
│   ├── formulas_page.py     # Rate & Price Updates
│   ├── reports_page.py      # Reports & History
│   ├── pending_page.py      # Pending Payments
│   ├── bills_page.py        # Invoices Archive
│   ├── shipping_page.py     # Rider / COD Shipments
│   ├── return_popup.py      # Return transaction wizard
│   ├── cash_daybook_page.py # Shift register / Day Book
│   ├── expenses_page.py     # Expense manager
│   ├── profit_loss_page.py  # Profit & Loss Statement
│   ├── stock_valuation_page.py # Inventory worth calculator
│   ├── reorder_page.py      # Reorder alerts & WhatsApp
│   ├── audit_log_page.py    # Action tracking log
│   ├── users_page.py        # Access management
│   └── settings_page.py     # Application configurations
│
├── tests/
│   ├── test_sales_manager.py # Cart mathematics unit tests
│   └── test_db_manager.py   # SQLite integration tests
│
├── bills/                   # Stored PDF invoices (organized by date, gitignored)
├── backups/                 # Auto-rotated database backups (gitignored)
└── app_errors.log           # Application error trace logs (gitignored)
```

---

## 🧪 7. Running Tests

The test suite consists of 39 integration and unit tests covering accounting rules, inventory constraints, and role permissions.

To run the tests:
```bash
python -m pytest tests/ -q
```

### Covered Test Cases
* **Sales Logic**: Calculates net payables, applies proportional discounts, checks stock availability before checkout.
* **Security & Authentication**: Enforces bcrypt verification, idle session expiration, and locks cashier accounts out from admin actions.
* **Integrity**: Enforces unique barcode schemas, runs atomic operations for stock subtractions, and verifies customer ledger balances.
* **Accounting**: Validates FIFO allocation on pending bills, processes expense deductions, and checks cash book variances.

---

## 💾 8. Backup & Recovery

On closing the application, the database is backed up to the `backups/` folder.
* **Debouncing**: Skips backups if the last successful backup occurred less than **10 minutes** ago to prevent backup spam during development restarts.
* **Rotation**: Keeps the **30 newest** backup files and automatically prunes older ones.

### To Restore a Backup:
1. Stop the application.
2. Go to the `backups/` folder and copy the desired backup file.
3. Paste the file into the `database/` directory, renaming it to `store_data.db` (overwriting the current database).
4. Relaunch the application.

---

## 🔍 9. Troubleshooting

* **Application crashes immediately on startup**
  Check the `app_errors.log` file in the root directory. This contains full stack traces of any exceptions.
* **"Page Error: Could not open page"**
  This suggests that a lazy-loaded page failed to instantiate, usually due to a missing dependency. Run `pip install -r requirements.txt` again to verify all packages are present.
* **Thermal printer is not printing**
  * Note that pywin32 direct printing is only supported on **Windows**.
  * Verify that the printer name configured in **Admin Settings** matches the name in the Windows Control Panel exactly.
* **Forgotten Admin Password**
  To reset the Admin password, close the application, make a backup of `database/store_data.db`, delete the admin row from the `users` table using any SQLite client, and relaunch the application. You will be prompted with the one-time admin setup wizard to configure a new password.

---

## 📈 10. Changelog

### v2.4 — No-login Cashier Desk & Promotable Sessions
* **Direct Boot**: App opens directly to POS/Cashier Mode, bypassing the login window.
* **Admin Promotion**: Promotes session status dynamically via password prompt on sidebar `🔐 Admin Login`.
* **Dynamic Lockout**: Session drops back to cashier status after 15 minutes of idle navigation or instantly on manual switch-back.
* **Role Adaptation**: POS and inventory screens adapt automatically depending on active admin status (showing/hiding cost prices and updating discount limits).

### v2.3 — Production Ready Modules
* Added 12 new administrative modules (Dashboard, Profit & Loss, Valuation, Cash Session, Reorder Alerts, etc.).
* Introduced encryption-backed user credentials (SHA-256 legacy migrated to bcrypt).
* Proportional discount math to split flat discounts across line items.
* WhatsApp integration for direct inventory ordering.
* Multi-unit conversion support (Box/Packet/Pcs).
* Excel template exporter using `openpyxl` with styled reports.

### v2.2 — Bills Page, FIFO Ledger Sync & Lazy Loading
* Unified bills viewer with status filters.
* Re-routed customer payments to settle oldest unpaid invoices first (FIFO).
* Reconfigured UI to lazy-load views on click, lowering boot memory footprint.

### v2.1 — UI Adaptation & Ledger Refactoring
* Scaled interface font sizes based on screen height for high-definition displays.
* Rewrote customer ledger layout. Added debit/credit colored tags and normalized customer phone inputs.

### v2.0 — Legacy Security & Integrity Audit
* Fixed ReportLab PDF pagination overflow bugs.
* Implemented debounced shutdown backup routines.
* Implemented atomic SQLite checks to prevent inventory over-selling.

---

## 🏆 11. Credits

* **Original application concept and database setup**: Zain Zahid.
* **Refactoring, architectural audit, test suites, and admin features (v2.0 - v2.4)**: Antigravity.
