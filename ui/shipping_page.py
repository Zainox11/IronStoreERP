"""
Shipping (Riders) — manage delivery boys, see pending shipping bills, pay out.
"""
from datetime import datetime
from tkinter import ttk, messagebox
import customtkinter as ctk

from config import format_pkr
from ui.components import (
    Theme, Card, KPICard, HeaderLabel, MutedLabel, SectionLabel,
    PrimaryButton, SecondaryButton, SuccessButton, DangerButton,
    WarningButton, StyledEntry, safe_float,
)


class ShippingPage(ctk.CTkFrame):
    def __init__(self, parent, db):
        super().__init__(parent, fg_color=Theme.BG)
        self.db = db
        self.sel_rider_id = None
        self.sel_rider_name = ""
        self.sel_pending_shipping_id = None
        self.sel_pending_shipping_bill_id = None

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        # Header
        head = ctk.CTkFrame(self, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        HeaderLabel(head, text="Shipping & Riders").pack(anchor="w")
        MutedLabel(head, text="Rider Dashboard, payout logs, and delivery management").pack(anchor="w")

        # Tabview
        self.tabview = ctk.CTkTabview(
            self,
            segmented_button_selected_color=Theme.PRIMARY,
            segmented_button_selected_hover_color=Theme.PRIMARY_HOVER,
        )
        self.tabview.grid(row=1, column=0, sticky="nsew")
        self.tabview._segmented_button.configure(font=Theme.F_BODY_BOLD)

        tab_dash = self.tabview.add("Rider Dashboard")
        tab_manage = self.tabview.add("Manage Riders")
        tab_pending = self.tabview.add("Pending Rider Payments")

        # --- Tab 1: Rider Dashboard ---
        self._build_dashboard(tab_dash)

        # --- Tab 2: Manage Riders ---
        self._build_manage_riders(tab_manage)

        # --- Tab 3: Pending Rider Payments ---
        self._build_pending_payments(tab_pending)

        self.load_data()

    # Tab 2 building method
    def _build_manage_riders(self, tab):
        tab.grid_columnconfigure(0, weight=1, uniform="sh")
        tab.grid_columnconfigure(1, weight=2, uniform="sh")
        tab.grid_rowconfigure(0, weight=1)
        self._build_left(tab)
        self._build_right(tab)

    # Left: rider list + add
    def _build_left(self, parent):
        wrap = Card(parent)
        wrap.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        wrap.grid_rowconfigure(2, weight=1)
        wrap.grid_columnconfigure(0, weight=1)

        SectionLabel(wrap, "Riders").grid(row=0, column=0, sticky="w",
                                            padx=14, pady=(14, 4))

        bar = ctk.CTkFrame(wrap, fg_color="transparent")
        bar.grid(row=1, column=0, sticky="ew", padx=14)
        SecondaryButton(bar, text="↻  Refresh",
                          command=self.load_data, width=110).pack(side="left")
        SuccessButton(bar, text="➕  Add Rider",
                       command=self._add_rider_popup, width=130).pack(side="left", padx=8)

        cols = ("ID", "Name", "Phone", "Pending")
        self.rider_tree = ttk.Treeview(wrap, columns=cols, show="headings")
        for c, w, anchor in [
            ("ID", 50, "center"), ("Name", 160, "w"),
            ("Phone", 120, "w"), ("Pending", 110, "e"),
        ]:
            self.rider_tree.heading(c, text=c)
            self.rider_tree.column(c, width=w, anchor=anchor)
        self.rider_tree.tag_configure("red", foreground=Theme.DANGER)
        self.rider_tree.grid(row=2, column=0, sticky="nsew",
                               padx=14, pady=(8, 14))
        self.rider_tree.bind("<<TreeviewSelect>>", self._on_select)

    # Right: pending shipping bills + actions
    def _build_right(self, parent):
        wrap = Card(parent)
        wrap.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        wrap.grid_rowconfigure(3, weight=1)
        wrap.grid_columnconfigure(0, weight=1)

        self.lbl_sel = ctk.CTkLabel(
            wrap, text="Select a rider from the list",
            font=Theme.F_H3, text_color=Theme.TEXT_MUTED, anchor="w",
        )
        self.lbl_sel.grid(row=0, column=0, sticky="ew", padx=14, pady=14)

        # Action buttons
        actions = ctk.CTkFrame(wrap, fg_color="transparent")
        actions.grid(row=1, column=0, sticky="ew", padx=14, pady=(0, 8))

        SuccessButton(actions, text="💵  Pay All Pending",
                       command=self._pay_all, width=180).pack(side="left")
        WarningButton(actions, text="💸  Pay Single Bill",
                       command=self._pay_single, width=180).pack(side="left", padx=8)
        SecondaryButton(actions, text="📜  History",
                          command=self._history_popup, width=130).pack(side="left")

        SectionLabel(wrap, "Pending Shipping Bills").grid(
            row=2, column=0, sticky="w", padx=14, pady=(8, 4))

        cols = ("Date", "Bill ID", "Amount")
        self.bill_tree = ttk.Treeview(wrap, columns=cols, show="headings")
        for c, w, anchor in [
            ("Date", 160, "w"), ("Bill ID", 200, "w"), ("Amount", 140, "e"),
        ]:
            self.bill_tree.heading(c, text=c)
            self.bill_tree.column(c, width=w, anchor=anchor)
        self.bill_tree.grid(row=3, column=0, sticky="nsew",
                              padx=14, pady=(0, 14))

    # ---- Data ----
    # ---- Data ----
    def load_data(self):
        self.sel_rider_id = None
        self.sel_pending_shipping_id = None
        self.sel_pending_shipping_bill_id = None

        # --- 1. Load Dashboard (Tab 1) ---
        try:
            stats = self.db.fetch_rider_dashboard_stats()
            self.kpi_riders.set_value(str(stats["active_riders"]))
            self.kpi_deliveries.set_value(str(stats["total_deliveries"]))
            self.kpi_paid.set_value(format_pkr(stats["total_paid"]))
            self.kpi_pending.set_value(format_pkr(stats["total_pending"]))

            for it in self.dash_tree.get_children():
                self.dash_tree.delete(it)
            for r in stats["breakdown"]:
                pending_val = r["total_pending"] or 0
                self.dash_tree.insert("", "end", values=(
                    r["id"], r["name"], r["total_deliveries"] or 0,
                    r["paid_deliveries"] or 0, r["pending_deliveries"] or 0,
                    format_pkr(r["total_paid"] or 0), format_pkr(pending_val)
                ), tags=("due" if pending_val > 0 else "",))
        except Exception as e:
            import logging
            logging.error(f"Could not load dashboard stats: {e}")

        # --- 2. Load Manage Riders (Tab 2) ---
        for it in self.rider_tree.get_children():
            self.rider_tree.delete(it)
        for it in self.bill_tree.get_children():
            self.bill_tree.delete(it)
        self.lbl_sel.configure(text="Select a rider from the list",
                                text_color=Theme.TEXT_MUTED)

        try:
            with self.db.get_connection() as conn:
                riders = conn.execute("""
                    SELECT d.id, d.name, d.phone,
                           COALESCE(SUM(CASE WHEN s.status='Pending' THEN s.amount END), 0) AS pending
                    FROM delivery_boys d
                    LEFT JOIN shipping_ledger s ON d.id = s.delivery_boy_id
                    GROUP BY d.id
                    ORDER BY d.name
                """).fetchall()
            for r in riders:
                pending = r["pending"] or 0
                self.rider_tree.insert("", "end", values=(
                    r["id"], r["name"], r["phone"] or "—",
                    format_pkr(pending),
                ), tags=("red" if pending > 0 else "",))
        except Exception as e:
            messagebox.showerror("DB Error", str(e))

        # --- 3. Load Pending Rider Payments (Tab 3) ---
        for it in self.pend_ship_tree.get_children():
            self.pend_ship_tree.delete(it)
        try:
            pending_deliveries = self.db.fetch_pending_shipping_bills_with_customer()
            for pd in pending_deliveries:
                self.pend_ship_tree.insert("", "end", values=(
                    (pd["date_time"] or "")[:16],
                    pd["bill_id"], pd["rider_name"] or "—",
                    pd["customer_name"] or "Cash Customer",
                    format_pkr(pd["amount"] or 0)
                ), tags=("pending_fee",))
        except Exception as e:
            messagebox.showerror("Pending Payments Load Error", f"Could not load pending deliveries: {e}")

    def _on_select(self, event):
        sel = self.rider_tree.selection()
        if not sel:
            return
        vals = self.rider_tree.item(sel)["values"]
        self.sel_rider_id = vals[0]
        self.sel_rider_name = vals[1]
        self.lbl_sel.configure(
            text=f"{vals[1]}   ·   {vals[2]}",
            text_color=Theme.TEXT,
        )

        for it in self.bill_tree.get_children():
            self.bill_tree.delete(it)
        try:
            with self.db.get_connection() as conn:
                rows = conn.execute(
                    "SELECT date_time, bill_id, amount FROM shipping_ledger "
                    "WHERE delivery_boy_id=? AND status='Pending' "
                    "ORDER BY date_time DESC", (self.sel_rider_id,)
                ).fetchall()
        except Exception as e:
            return messagebox.showerror("DB Error", str(e))
        for r in rows:
            self.bill_tree.insert("", "end", values=(
                r["date_time"], r["bill_id"], format_pkr(r["amount"] or 0),
            ))

    def _pay_all(self):
        if not self.sel_rider_id:
            return messagebox.showerror("Select", "Select a rider first")
        if not messagebox.askyesno("Confirm", "Pay all pending bills for this rider?"):
            return
        try:
            ok, result = self.db.pay_delivery_boy(self.sel_rider_id)
        except Exception as e:
            return messagebox.showerror("DB Error", str(e))
        if ok:
            messagebox.showinfo("Paid", f"Paid {format_pkr(result)} to {self.sel_rider_name}")
            self.load_data()
        else:
            messagebox.showinfo("Nothing to pay", str(result))

    def _pay_single(self):
        if not self.sel_rider_id:
            return messagebox.showerror("Select", "Select a rider first")
        sel = self.bill_tree.selection()
        if not sel:
            return messagebox.showerror("Select", "Select a pending bill first")

        vals = self.bill_tree.item(sel)["values"]
        bill_id = vals[1]
        try:
            with self.db.get_connection() as conn:
                row = conn.execute(
                    "SELECT amount FROM shipping_ledger "
                    "WHERE bill_id=? AND delivery_boy_id=? AND status='Pending'",
                    (bill_id, self.sel_rider_id)
                ).fetchone()
                if not row:
                    return messagebox.showerror("Error", "Bill not found")
                amount = row["amount"]
                if not messagebox.askyesno("Confirm", f"Pay {format_pkr(amount)} for {bill_id}?"):
                    return
                conn.execute(
                    "UPDATE shipping_ledger SET status='Paid' WHERE bill_id=? AND delivery_boy_id=?",
                    (bill_id, self.sel_rider_id)
                )
                conn.execute(
                    "INSERT INTO cash_ledger "
                    "(date_time, description, cash_in, cash_out, ref_bill_id) "
                    "VALUES (?,?,?,?,?)",
                    (datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                     f"Rider payout {self.sel_rider_name} ({bill_id})",
                     0, amount, bill_id)
                )
                conn.commit()
            messagebox.showinfo("Paid", "Bill marked as paid")
            self.load_data()
        except Exception as e:
            messagebox.showerror("DB Error", str(e))

    def _add_rider_popup(self):
        win = ctk.CTkToplevel(self)
        win.title("Add Rider")
        win.geometry("500x350")
        win.configure(fg_color=Theme.BG)
        win.lift(); win.focus_force(); win.grab_set()

        card = Card(win)
        card.pack(fill="both", expand=True, padx=16, pady=16)
        ctk.CTkLabel(card, text="Add Delivery Rider", font=Theme.F_H2,
                      text_color=Theme.TEXT).pack(pady=(18, 14))

        ent_name = StyledEntry(card, placeholder_text="Rider name *")
        ent_name.pack(fill="x", padx=22, pady=4)
        ent_phone = StyledEntry(card, placeholder_text="Phone")
        ent_phone.pack(fill="x", padx=22, pady=4)

        def save():
            n = ent_name.get().strip()
            if not n:
                return messagebox.showerror("Error", "Name required", parent=win)
            try:
                self.db.execute_query(
                    "INSERT INTO delivery_boys (name, phone, status) "
                    "VALUES (?,?,'Active')",
                    (n, ent_phone.get().strip())
                )
            except Exception as e:
                return messagebox.showerror("DB Error", str(e), parent=win)
            messagebox.showinfo("Success", "Rider added", parent=win)
            self.load_data()
            win.destroy()

        SuccessButton(card, text="Save Rider",
                       command=save, width=220).pack(pady=20)
        ent_name.focus()

    def _history_popup(self):
        if not self.sel_rider_id:
            return messagebox.showerror("Select", "Select a rider first")

        win = ctk.CTkToplevel(self)
        win.title("Rider History")
        win.geometry("850x580")
        win.configure(fg_color=Theme.BG)

        card = Card(win)
        card.pack(fill="both", expand=True, padx=16, pady=16)

        SectionLabel(card, f"Delivery History — {self.sel_rider_name}").pack(
            anchor="w", padx=14, pady=14)

        cols = ("Date", "Bill ID", "Amount", "Status")
        tree = ttk.Treeview(card, columns=cols, show="headings")
        for c, w in zip(cols, (140, 160, 130, 100)):
            tree.heading(c, text=c)
            tree.column(c, width=w,
                          anchor=("w" if c not in ("Amount",) else "e"))
        tree.pack(fill="both", expand=True, padx=14, pady=(0, 14))

        try:
            with self.db.get_connection() as conn:
                rows = conn.execute(
                    "SELECT date_time, bill_id, amount, status "
                    "FROM shipping_ledger WHERE delivery_boy_id=? "
                    "ORDER BY date_time DESC LIMIT 500", (self.sel_rider_id,)
                ).fetchall()
            for r in rows:
                tree.insert("", "end", values=(
                    r["date_time"], r["bill_id"],
                    format_pkr(r["amount"] or 0), r["status"],
                ))
        except Exception as e:
            messagebox.showerror("DB Error", str(e))

    # ==========================================================
    # RIDER DASHBOARD & PENDING DELIVERIES TAB BUILDERS
    # ==========================================================
    def _build_dashboard(self, parent):
        parent.grid_columnconfigure(0, weight=1)
        parent.grid_rowconfigure(1, weight=1)

        # KPI Container
        kpi_row = ctk.CTkFrame(parent, fg_color="transparent")
        kpi_row.grid(row=0, column=0, sticky="ew", pady=(10, 10))
        kpi_row.grid_columnconfigure(0, weight=1, uniform="kd")
        kpi_row.grid_columnconfigure(1, weight=1, uniform="kd")
        kpi_row.grid_columnconfigure(2, weight=1, uniform="kd")
        kpi_row.grid_columnconfigure(3, weight=1, uniform="kd")

        self.kpi_riders = KPICard(kpi_row, "Active Riders", "0", Theme.PRIMARY, "Registered active riders")
        self.kpi_riders.grid(row=0, column=0, sticky="ew", padx=(0, 4))

        self.kpi_deliveries = KPICard(kpi_row, "Total Deliveries", "0", Theme.SUCCESS, "All-time COD deliveries")
        self.kpi_deliveries.grid(row=0, column=1, sticky="ew", padx=4)

        self.kpi_paid = KPICard(kpi_row, "Paid to Riders", "Rs 0", Theme.WARNING, "Total delivery payouts settled")
        self.kpi_paid.grid(row=0, column=2, sticky="ew", padx=4)

        self.kpi_pending = KPICard(kpi_row, "Pending Payouts", "Rs 0", Theme.DANGER, "Dues outstanding to riders")
        self.kpi_pending.grid(row=0, column=3, sticky="ew", padx=(4, 0))

        # Stats Breakdown Table
        wrap = Card(parent)
        wrap.grid(row=1, column=0, sticky="nsew", pady=(0, 10))
        wrap.grid_rowconfigure(1, weight=1)
        wrap.grid_columnconfigure(0, weight=1)

        SectionLabel(wrap, "Rider Performance & Dues Summary").grid(row=0, column=0, sticky="w", padx=14, pady=10)

        tree_frame = ctk.CTkFrame(wrap, fg_color="transparent")
        tree_frame.grid(row=1, column=0, sticky="nsew", padx=14, pady=(0, 14))
        tree_frame.grid_rowconfigure(0, weight=1)
        tree_frame.grid_columnconfigure(0, weight=1)

        cols = ("Rider ID", "Rider Name", "Deliveries", "Paid Deliv.", "Pend. Deliv.", "Total Paid", "Total Pending")
        self.dash_tree = ttk.Treeview(tree_frame, columns=cols, show="headings")
        for c, w in zip(cols, (60, 180, 100, 100, 100, 130, 130)):
            anchor = "w" if c == "Rider Name" else ("e" if "Total" in c else "center")
            self.dash_tree.heading(c, text=c)
            self.dash_tree.column(c, width=w, anchor=anchor)
        self.dash_tree.tag_configure("due", foreground=Theme.DANGER, font=Theme.F_BODY_BOLD)
        self.dash_tree.grid(row=0, column=0, sticky="nsew")

        sb = ttk.Scrollbar(tree_frame, orient="vertical", command=self.dash_tree.yview)
        sb.grid(row=0, column=1, sticky="ns")
        self.dash_tree.configure(yscrollcommand=sb.set)

    def _build_pending_payments(self, parent):
        parent.grid_columnconfigure(0, weight=1)
        parent.grid_rowconfigure(0, weight=1)

        wrap = Card(parent)
        wrap.grid(row=0, column=0, sticky="nsew", pady=10)
        wrap.grid_rowconfigure(1, weight=1)
        wrap.grid_columnconfigure(0, weight=1)

        SectionLabel(wrap, "All Pending Delivery Fees").grid(row=0, column=0, sticky="w", padx=14, pady=10)

        tree_frame = ctk.CTkFrame(wrap, fg_color="transparent")
        tree_frame.grid(row=1, column=0, sticky="nsew", padx=14, pady=(0, 10))
        tree_frame.grid_rowconfigure(0, weight=1)
        tree_frame.grid_columnconfigure(0, weight=1)

        cols = ("Date", "Bill ID", "Rider Name", "Customer Name", "Shipping Fee")
        self.pend_ship_tree = ttk.Treeview(tree_frame, columns=cols, show="headings")
        for c, w in zip(cols, (130, 130, 150, 180, 120)):
            anchor = "w" if c != "Shipping Fee" else "e"
            self.pend_ship_tree.heading(c, text=c)
            self.pend_ship_tree.column(c, width=w, anchor=anchor)
        self.pend_ship_tree.tag_configure("pending_fee", foreground=Theme.WARNING, font=Theme.F_BODY_BOLD)
        self.pend_ship_tree.grid(row=0, column=0, sticky="nsew")
        self.pend_ship_tree.bind("<<TreeviewSelect>>", self._on_pending_shipping_select)

        sb = ttk.Scrollbar(tree_frame, orient="vertical", command=self.pend_ship_tree.yview)
        sb.grid(row=0, column=1, sticky="ns")
        self.pend_ship_tree.configure(yscrollcommand=sb.set)

        bottom = ctk.CTkFrame(wrap, fg_color="transparent")
        bottom.grid(row=2, column=0, sticky="ew", padx=14, pady=(5, 14))

        SuccessButton(bottom, text="💵  Pay Rider Payout (Settled)",
                       command=self._pay_single_pending_shipping, width=240).pack(side="left")
        SecondaryButton(bottom, text="📜  View Bill Details",
                          command=self._view_bill_details_shipping, width=150).pack(side="right")

    def _on_pending_shipping_select(self, event):
        sel = self.pend_ship_tree.selection()
        if not sel:
            self.sel_pending_shipping_id = None
            self.sel_pending_shipping_bill_id = None
            return
        vals = self.pend_ship_tree.item(sel)["values"]
        self.sel_pending_shipping_bill_id = vals[1]
        self.sel_pending_shipping_rider = vals[2]
        
        # Get raw amount
        raw_amt = vals[4].replace("Rs", "").replace(",", "").strip()
        try:
            self.sel_pending_shipping_fee = float(raw_amt)
        except ValueError:
            self.sel_pending_shipping_fee = 0.0

        # Query ID
        try:
            with self.db.get_connection() as conn:
                row = conn.execute(
                    "SELECT id FROM shipping_ledger WHERE bill_id=? AND status='Pending'",
                    (self.sel_pending_shipping_bill_id,)
                ).fetchone()
                if row:
                    self.sel_pending_shipping_id = row["id"]
        except Exception:
            self.sel_pending_shipping_id = None

    def _pay_single_pending_shipping(self):
        if not self.sel_pending_shipping_id:
            return messagebox.showerror("Select Delivery", "Please select a pending delivery from the list first")
        if not messagebox.askyesno("Confirm Payout", f"Pay Rs {int(self.sel_pending_shipping_fee)} delivery fee for Bill {self.sel_pending_shipping_bill_id} to rider {self.sel_pending_shipping_rider}?"):
            return
            
        try:
            with self.db.get_connection() as conn:
                conn.execute(
                    "UPDATE shipping_ledger SET status='Paid' WHERE id=?",
                    (self.sel_pending_shipping_id,)
                )
                conn.execute(
                    "INSERT INTO cash_ledger (date_time, description, cash_in, cash_out, ref_bill_id) "
                    "VALUES (?,?,?,?,?)",
                    (datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                     f"Rider payout: {self.sel_pending_shipping_rider} ({self.sel_pending_shipping_bill_id})",
                     0, self.sel_pending_shipping_fee, self.sel_pending_shipping_bill_id)
                )
                conn.commit()
            messagebox.showinfo("Success", "Delivery fee paid to rider")
            self.load_data()
        except Exception as e:
            messagebox.showerror("Error", f"Failed to record rider payout: {e}")

    def _view_bill_details_shipping(self):
        if not self.sel_pending_shipping_bill_id:
            return messagebox.showerror("Select Delivery", "Please select a delivery from the list first")
        bill_id = self.sel_pending_shipping_bill_id
        
        # Open details popup
        win = ctk.CTkToplevel(self)
        win.title(f"Bill Details: {bill_id}")
        win.geometry("700x520")
        win.configure(fg_color=Theme.BG)
        win.lift(); win.focus_force(); win.grab_set()
        
        card = Card(win)
        card.pack(fill="both", expand=True, padx=16, pady=16)
        
        ctk.CTkLabel(card, text=f"Bill Details: {bill_id}", font=Theme.F_H2, text_color=Theme.TEXT).pack(pady=(10, 5))
        
        tree_frame = ctk.CTkFrame(card, fg_color="transparent")
        tree_frame.pack(fill="both", expand=True, padx=14, pady=10)
        
        cols = ("Item", "Qty", "Rate", "Total")
        tree = ttk.Treeview(tree_frame, columns=cols, show="headings")
        for c, w in zip(cols, (200, 70, 90, 110)):
            anchor = "w" if c == "Item" else ("center" if c == "Qty" else "e")
            tree.heading(c, text=c)
            tree.column(c, width=w, anchor=anchor)
        tree.pack(side="left", fill="both", expand=True)
        
        sb = ttk.Scrollbar(tree_frame, orient="vertical", command=tree.yview)
        sb.pack(side="right", fill="y")
        tree.configure(yscrollcommand=sb.set)
        
        try:
            items = self.db.fetch_bill_items(bill_id)
            for (name, qty, rate, total, itype, profit) in items:
                qty_str = f"{int(qty)}" if float(qty).is_integer() else f"{qty:.2f}"
                tree.insert("", "end", values=(
                    name, qty_str, format_pkr(rate), format_pkr(total)
                ))
        except Exception as e:
            messagebox.showerror("Error", f"Failed to fetch bill items: {e}", parent=win)
