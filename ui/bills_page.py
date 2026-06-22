"""
Bills page — view every bill (sales, returns, paid, pending),
inspect line items, re-print PDF, copy bill PDF location.

This is the unified "bills history browser." It complements:
  - Pending Bills page (just the unpaid)
  - Reports page (aggregated KPIs)
"""
import os
from datetime import datetime
from tkinter import ttk, messagebox
import customtkinter as ctk

try:
    from tkcalendar import DateEntry
    HAS_CAL = True
except ImportError:
    HAS_CAL = False

from config import Config, format_pkr
from logic.bill_manager import BillManager
from ui.components import (
    Theme, Card, HeaderLabel, MutedLabel, SectionLabel,
    PrimaryButton, SecondaryButton, SuccessButton, DangerButton,
    StyledEntry, _ResponsiveConfig,
)


class BillsPage(ctk.CTkFrame):
    """All-bills viewer with filters and line-item drill-down."""

    def __init__(self, parent, db):
        super().__init__(parent, fg_color=Theme.BG)
        self.db = db
        self.current_filter = "all"  # all | paid | pending | returns
        self.sel_bill_id = None
        self.sel_bill_row = None  # dict from fetch_bills_list

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)

        # ---- Header ----
        head = ctk.CTkFrame(self, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        HeaderLabel(head, text="Bills").pack(anchor="w")
        MutedLabel(head, text="Browse every bill — sales, returns, paid, pending").pack(anchor="w")

        # ---- Filter row ----
        filt = Card(self)
        filt.grid(row=1, column=0, sticky="ew", pady=(0, 10))

        bar = ctk.CTkFrame(filt, fg_color="transparent")
        bar.pack(fill="x", padx=14, pady=14)

        ctk.CTkLabel(bar, text="Search:", font=Theme.F_BODY,
                      text_color=Theme.TEXT).pack(side="left", padx=(0, 4))
        self.ent_search = StyledEntry(bar, placeholder_text="Bill ID or customer",
                                       width=220)
        self.ent_search.pack(side="left", padx=4)
        self.ent_search.bind("<KeyRelease>", lambda e: self._debounced_refresh())

        ctk.CTkLabel(bar, text="From:", font=Theme.F_BODY,
                      text_color=Theme.TEXT).pack(side="left", padx=(14, 4))
        if HAS_CAL:
            self.ent_from = DateEntry(bar, width=12, date_pattern="yyyy-mm-dd",
                                       font=(Theme.FONT_FAMILY, Theme.F_BODY[1]))
            self.ent_from.delete(0, "end")
            self.ent_from.bind("<<DateEntrySelected>>",
                                lambda e: self.refresh())
        else:
            self.ent_from = StyledEntry(bar, placeholder_text="YYYY-MM-DD", width=140)
        self.ent_from.pack(side="left", padx=4)

        ctk.CTkLabel(bar, text="To:", font=Theme.F_BODY,
                      text_color=Theme.TEXT).pack(side="left", padx=(10, 4))
        if HAS_CAL:
            self.ent_to = DateEntry(bar, width=12, date_pattern="yyyy-mm-dd",
                                     font=(Theme.FONT_FAMILY, Theme.F_BODY[1]))
            self.ent_to.delete(0, "end")
            self.ent_to.bind("<<DateEntrySelected>>",
                              lambda e: self.refresh())
        else:
            self.ent_to = StyledEntry(bar, placeholder_text="YYYY-MM-DD", width=140)
        self.ent_to.pack(side="left", padx=4)

        SecondaryButton(bar, text="✕  Clear",
                          command=self._clear_filter, width=110).pack(
            side="left", padx=8)

        SecondaryButton(bar, text="↻  Refresh",
                          command=self.refresh, width=110).pack(
            side="left", padx=4)

        # ---- Status segmented filter ----
        self.status_var = ctk.StringVar(value="All")
        ctk.CTkSegmentedButton(
            self,
            values=["All", "Paid", "Pending", "Returns"],
            variable=self.status_var,
            command=self._on_status_change,
            selected_color=Theme.PRIMARY,
            selected_hover_color=Theme.PRIMARY_HOVER,
            font=Theme.F_SMALL_BOLD,
        ).grid(row=2, column=0, sticky="ew", pady=(0, 10))

        # ---- Bills table + actions side-by-side ----
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.grid(row=3, column=0, sticky="nsew")
        body.grid_columnconfigure(0, weight=2, uniform="b")
        body.grid_columnconfigure(1, weight=1, uniform="b")
        body.grid_rowconfigure(0, weight=1)

        # Left: bills table
        wrap_l = Card(body)
        wrap_l.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        wrap_l.grid_rowconfigure(1, weight=1)
        wrap_l.grid_columnconfigure(0, weight=1)

        SectionLabel(wrap_l, "Bills").grid(
            row=0, column=0, sticky="w", padx=14, pady=14)

        tree_wrap = ctk.CTkFrame(wrap_l, fg_color="transparent")
        tree_wrap.grid(row=1, column=0, sticky="nsew", padx=14, pady=(0, 14))
        tree_wrap.grid_rowconfigure(0, weight=1)
        tree_wrap.grid_columnconfigure(0, weight=1)

        cols = ("Date", "Bill ID", "Customer", "Items", "Total", "Status")
        if _ResponsiveConfig.is_compact:
            widths = (120, 110, 150, 60, 110, 100)
        else:
            widths = (140, 130, 200, 70, 130, 110)
        self.tree = ttk.Treeview(tree_wrap, columns=cols, show="headings")
        for c, w in zip(cols, widths):
            anchor = "w" if c in ("Date", "Bill ID", "Customer") else (
                "center" if c in ("Items", "Status") else "e"
            )
            self.tree.heading(c, text=c)
            self.tree.column(c, width=w, anchor=anchor, minwidth=70)
        self.tree.tag_configure("paid", foreground=Theme.SUCCESS)
        self.tree.tag_configure("pending",
                                 foreground=Theme.DANGER,
                                 font=Theme.F_BODY_BOLD)
        self.tree.tag_configure("return", foreground=Theme.WARNING)
        self.tree.grid(row=0, column=0, sticky="nsew")

        self.tree.bind("<<TreeviewSelect>>", self._on_select)

        sb = ttk.Scrollbar(tree_wrap, orient="vertical",
                            command=self.tree.yview)
        sb.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=sb.set)

        # Right: bill details
        wrap_r = Card(body)
        wrap_r.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        wrap_r.grid_rowconfigure(3, weight=1)
        wrap_r.grid_columnconfigure(0, weight=1)

        SectionLabel(wrap_r, "Bill Details").grid(
            row=0, column=0, sticky="w", padx=14, pady=14)

        # Summary card
        summary = ctk.CTkFrame(wrap_r, fg_color=Theme.BG,
                                corner_radius=10, border_width=1,
                                border_color=Theme.BORDER)
        summary.grid(row=1, column=0, sticky="ew", padx=14)
        self.lbl_bill_id = ctk.CTkLabel(
            summary, text="No bill selected",
            font=Theme.F_H3, text_color=Theme.TEXT_MUTED, anchor="w",
        )
        self.lbl_bill_id.pack(anchor="w", padx=14, pady=(10, 2))
        self.lbl_bill_meta = ctk.CTkLabel(
            summary, text="", font=Theme.F_SMALL,
            text_color=Theme.TEXT_MUTED, anchor="w",
        )
        self.lbl_bill_meta.pack(anchor="w", padx=14, pady=(0, 4))
        self.lbl_bill_amount = ctk.CTkLabel(
            summary, text="", font=Theme.F_H2,
            text_color=Theme.TEXT, anchor="w",
        )
        self.lbl_bill_amount.pack(anchor="w", padx=14, pady=(0, 10))

        # Items table
        SectionLabel(wrap_r, "Items").grid(
            row=2, column=0, sticky="w", padx=14, pady=(14, 4))

        items_wrap = ctk.CTkFrame(wrap_r, fg_color="transparent")
        items_wrap.grid(row=3, column=0, sticky="nsew",
                          padx=14, pady=(0, 8))
        items_wrap.grid_rowconfigure(0, weight=1)
        items_wrap.grid_columnconfigure(0, weight=1)

        item_cols = ("Item", "Qty", "Rate", "Total")
        self.items_tree = ttk.Treeview(items_wrap, columns=item_cols, show="headings")
        for c, w in zip(item_cols, (180, 60, 90, 100)):
            anchor = "w" if c == "Item" else ("center" if c == "Qty" else "e")
            self.items_tree.heading(c, text=c)
            self.items_tree.column(c, width=w, anchor=anchor, minwidth=50)
        self.items_tree.grid(row=0, column=0, sticky="nsew")

        sb2 = ttk.Scrollbar(items_wrap, orient="vertical",
                             command=self.items_tree.yview)
        sb2.grid(row=0, column=1, sticky="ns")
        self.items_tree.configure(yscrollcommand=sb2.set)

        # Action row
        actions = ctk.CTkFrame(wrap_r, fg_color="transparent")
        actions.grid(row=4, column=0, sticky="ew", padx=14, pady=(8, 14))
        actions.grid_columnconfigure(0, weight=1)
        actions.grid_columnconfigure(1, weight=1)

        PrimaryButton(actions, text="🖨  Re-print PDF",
                       command=self._reprint, width=140).grid(
            row=0, column=0, sticky="ew", padx=(0, 4))
        SecondaryButton(actions, text="📂  Open PDF Folder",
                          command=self._open_folder, width=140).grid(
            row=0, column=1, sticky="ew", padx=(4, 0))

        self._after_id = None
        self.refresh()

    # ============= LIFE-CYCLE =============
    def refresh(self):
        self.load_bills()

    def load_data(self):
        self.refresh()

    def _debounced_refresh(self):
        """Wait 250ms after the user stops typing before re-querying DB."""
        if self._after_id:
            try:
                self.after_cancel(self._after_id)
            except Exception:
                pass
        self._after_id = self.after(250, self.refresh)

    def _on_status_change(self, value):
        self.current_filter = value.lower()
        self.refresh()

    def _clear_filter(self):
        self.ent_search.delete(0, "end")
        if HAS_CAL:
            self.ent_from.delete(0, "end")
            self.ent_to.delete(0, "end")
        else:
            self.ent_from.delete(0, "end")
            self.ent_to.delete(0, "end")
        self.status_var.set("All")
        self.current_filter = "all"
        self.refresh()

    def load_bills(self):
        # Read filters
        search = self.ent_search.get().strip()
        d_from = self._get_date(self.ent_from)
        d_to = self._get_date(self.ent_to)

        try:
            rows = self.db.fetch_bills_list(
                search=search,
                status=self.current_filter,
                date_from=d_from,
                date_to=d_to,
            )
        except Exception as e:
            return messagebox.showerror("DB Error", str(e))

        for it in self.tree.get_children():
            self.tree.delete(it)
        for r in rows:
            total = float(r["total"] or 0)
            paid = float(r["paid"] or 0)
            is_ret = bool(r["is_return"])

            if is_ret:
                status = "Return"
                tag = "return"
            elif total <= paid:
                status = "Paid"
                tag = "paid"
            else:
                status = f"Pending {format_pkr(total - paid)}"
                tag = "pending"

            self.tree.insert("", "end", values=(
                (r["date_time"] or "")[:16],
                r["bill_id"],
                r["customer_name"] or "—",
                r["item_count"] or 0,
                format_pkr(total),
                status,
            ), tags=(tag,))

        # Clear details if nothing selected
        if not self.tree.selection():
            self._clear_details()

    def _get_date(self, widget):
        if HAS_CAL:
            try:
                raw = widget.get().strip()
                if not raw:
                    return None
                return widget.get_date().strftime("%Y-%m-%d")
            except Exception:
                return None
        else:
            txt = widget.get().strip()
            return txt if txt else None

    def _on_select(self, event):
        sel = self.tree.selection()
        if not sel:
            self.sel_bill_id = None
            return self._clear_details()
        vals = self.tree.item(sel)["values"]
        self.sel_bill_id = vals[1]
        self._show_details(vals)

    def _clear_details(self):
        self.lbl_bill_id.configure(text="No bill selected",
                                    text_color=Theme.TEXT_MUTED)
        self.lbl_bill_meta.configure(text="")
        self.lbl_bill_amount.configure(text="")
        for it in self.items_tree.get_children():
            self.items_tree.delete(it)

    def _show_details(self, row_vals):
        date, bill_id, customer, item_count, total_str, status = row_vals
        self.lbl_bill_id.configure(text=bill_id, text_color=Theme.TEXT)
        self.lbl_bill_meta.configure(
            text=f"{date}  ·  {customer}  ·  {status}"
        )
        self.lbl_bill_amount.configure(text=total_str)

        # Fetch and show line items
        for it in self.items_tree.get_children():
            self.items_tree.delete(it)
        try:
            items = self.db.fetch_bill_items(bill_id)
        except Exception as e:
            return messagebox.showerror("DB Error", str(e))

        # If empty (e.g. pure-return bill), pull raw rows
        if not items:
            try:
                with self.db.get_connection() as conn:
                    raw = conn.execute(
                        "SELECT item_name, quantity_sold, total_amount "
                        "FROM sales WHERE bill_id=?", (bill_id,)
                    ).fetchall()
                for r in raw:
                    qty = float(r["quantity_sold"] or 0)
                    qty_str = f"{int(qty)}" if qty.is_integer() else f"{qty:.2f}"
                    self.items_tree.insert("", "end", values=(
                        r["item_name"], qty_str,
                        "—",
                        format_pkr(r["total_amount"] or 0),
                    ))
            except Exception:
                pass
            return

        for (name, qty, rate, total, itype, profit) in items:
            qty = float(qty)
            qty_str = f"{int(qty)}" if qty.is_integer() else f"{qty:.2f}"
            self.items_tree.insert("", "end", values=(
                name, qty_str,
                format_pkr(rate),
                format_pkr(total),
            ))

    # ============= ACTIONS =============
    def _reprint(self):
        if not self.sel_bill_id:
            return messagebox.showerror("Select", "Please select a bill first")

        # Pull bill data
        try:
            with self.db.get_connection() as conn:
                row = conn.execute("""
                    SELECT MIN(date_time)        AS dt,
                           MAX(customer_name)    AS customer,
                           SUM(total_amount)     AS total,
                           MAX(bill_paid)        AS paid,
                           MAX(is_return)        AS is_return
                    FROM sales WHERE bill_id=?
                """, (self.sel_bill_id,)).fetchone()
                if not row:
                    return messagebox.showerror("Error", "Bill not found")

                items_rows = conn.execute("""
                    SELECT item_name, quantity_sold,
                           CASE WHEN quantity_sold > 0
                                THEN total_amount * 1.0 / quantity_sold
                                ELSE 0 END AS rate,
                           total_amount, COALESCE(item_type,'') AS item_type,
                           COALESCE(profit,0) AS profit
                    FROM sales WHERE bill_id=?
                """, (self.sel_bill_id,)).fetchall()
        except Exception as e:
            return messagebox.showerror("DB Error", str(e))

        cart = [{
            "name": r["item_name"],
            "qty": r["quantity_sold"],
            "rate": r["rate"],
            "total": r["total_amount"],
            "type": r["item_type"],
        } for r in items_rows]

        total = float(row["total"] or 0)
        paid = float(row["paid"] or 0)

        try:
            bm = BillManager(
                printer_name=self.db.get_setting("printer_name"),
                footer_text=self.db.get_setting("receipt_footer"),
            )
            ok, msg = bm.generate_and_print_bill(
                bill_id=self.sel_bill_id,
                cart_items=cart,
                total_amount=total,
                customer_name=row["customer"] or "Cash Customer",
                paid_amount=paid,
                prev_balance=0,
                shipping_fee=0,
                rider_name=None,
                print_copy=True,  # send to printer too
            )
            if ok:
                messagebox.showinfo("Reprinted", "PDF saved and queued to printer")
            else:
                messagebox.showerror("Error", msg)
        except Exception as e:
            messagebox.showerror("Error", str(e))

    def _open_folder(self):
        """Open the bills/ folder for this bill's date in the OS file manager."""
        if not self.sel_bill_id:
            return messagebox.showerror("Select", "Please select a bill first")
        try:
            with self.db.get_connection() as conn:
                row = conn.execute(
                    "SELECT MIN(date_time) AS dt FROM sales WHERE bill_id=?",
                    (self.sel_bill_id,)
                ).fetchone()
            if not row or not row["dt"]:
                return
            date_part = row["dt"][:10]
            folder = os.path.join("bills", date_part)
            if not os.path.exists(folder):
                return messagebox.showinfo(
                    "Not Found",
                    f"No bills folder exists for {date_part} yet."
                )
            self._open_path(os.path.abspath(folder))
        except Exception as e:
            messagebox.showerror("Error", str(e))

    @staticmethod
    def _open_path(path):
        import subprocess
        import sys as _sys
        if _sys.platform.startswith("win"):
            os.startfile(path)  # noqa: pylint
        elif _sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
