"""
Smart Reorder Alerts.

Items at or below their low-stock threshold, with:
  - Suggested order quantity (either the per-item reorder_qty, or 2× alert)
  - Supplier contact info
  - Estimated cost of the order
  - One-click "Copy supplier WhatsApp message" button
"""
from urllib.parse import quote
from tkinter import ttk, messagebox
import customtkinter as ctk

from config import format_pkr, Config
from ui.components import (
    Theme, Card, KPICard, HeaderLabel, MutedLabel, SectionLabel,
    PrimaryButton, SecondaryButton, SuccessButton, StyledEntry,
    safe_float, safe_int,
)


class ReorderPage(ctk.CTkFrame):
    def __init__(self, parent, db, current_user=None):
        super().__init__(parent, fg_color=Theme.BG)
        self.db = db
        self.current_user = current_user or {}
        self.suggestions = []

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)

        # Header
        head = ctk.CTkFrame(self, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        HeaderLabel(head, text="Reorder Alerts").pack(anchor="w")
        MutedLabel(head,
                    text="Items running low, with suggested order quantities").pack(anchor="w")

        # KPIs
        kpi = ctk.CTkFrame(self, fg_color="transparent")
        kpi.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        for c in range(3):
            kpi.grid_columnconfigure(c, weight=1, uniform="rk")

        self.card_n = KPICard(kpi, "Items to Reorder", value="0",
                                color=Theme.WARNING,
                                sublabel="At or below alert level")
        self.card_n.grid(row=0, column=0, sticky="ew", padx=(0, 6))

        self.card_cost = KPICard(kpi, "Total Est. Cost",
                                    value="Rs 0", color=Theme.PRIMARY,
                                    sublabel="If all suggested orders placed")
        self.card_cost.grid(row=0, column=1, sticky="ew", padx=6)

        self.card_critical = KPICard(kpi, "Out of Stock", value="0",
                                       color=Theme.DANGER,
                                       sublabel="Items at zero")
        self.card_critical.grid(row=0, column=2, sticky="ew", padx=(6, 0))

        # Toolbar
        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        SecondaryButton(bar, text="↻  Refresh",
                          command=self.refresh, width=110).pack(side="left")
        PrimaryButton(bar, text="✏  Edit Reorder Settings",
                       command=self._edit_popup, width=200).pack(side="left", padx=8)
        SuccessButton(bar, text="💬  WhatsApp Supplier",
                       command=self._whatsapp_supplier, width=200).pack(side="right")

        # Table
        wrap = Card(self)
        wrap.grid(row=3, column=0, sticky="nsew")
        wrap.grid_rowconfigure(1, weight=1)
        wrap.grid_columnconfigure(0, weight=1)

        SectionLabel(wrap, "Items Needing Reorder").grid(
            row=0, column=0, sticky="w", padx=14, pady=14)

        tree_wrap = ctk.CTkFrame(wrap, fg_color="transparent")
        tree_wrap.grid(row=1, column=0, sticky="nsew", padx=14, pady=(0, 14))
        tree_wrap.grid_rowconfigure(0, weight=1)
        tree_wrap.grid_columnconfigure(0, weight=1)

        cols = ("Item", "Type", "Current", "Alert", "Suggest", "Est. Cost", "Supplier", "Phone")
        widths = (220, 90, 90, 80, 100, 120, 160, 130)
        self.tree = ttk.Treeview(tree_wrap, columns=cols, show="headings")
        for c, w in zip(cols, widths):
            anchor = "w" if c in ("Item", "Type", "Supplier", "Phone") else \
                ("center" if c in ("Current", "Alert", "Suggest") else "e")
            self.tree.heading(c, text=c)
            self.tree.column(c, width=w, anchor=anchor, minwidth=70)
        self.tree.tag_configure("critical", foreground=Theme.DANGER,
                                 font=Theme.F_BODY_BOLD)
        self.tree.tag_configure("low", foreground=Theme.WARNING)
        self.tree.grid(row=0, column=0, sticky="nsew")

        sb = ttk.Scrollbar(tree_wrap, orient="vertical", command=self.tree.yview)
        sb.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=sb.set)

        self.refresh()

    def refresh(self):
        try:
            self.suggestions = self.db.get_reorder_suggestions()
        except Exception as e:
            return messagebox.showerror("Error", str(e))

        for it in self.tree.get_children():
            self.tree.delete(it)

        total_cost = 0
        critical = 0

        for s in self.suggestions:
            current = s["current_stock"]
            tag = "critical" if current <= 0 else "low"
            if current <= 0:
                critical += 1
            total_cost += s["est_cost"]
            self.tree.insert("", "end", iid=str(s["id"]), values=(
                s["name"], s["item_type"], f"{current:g}",
                f"{s['alert_at']:g}", f"{s['suggested_qty']:g}",
                format_pkr(s["est_cost"]),
                s["supplier_name"] or "—",
                s["supplier_phone"] or "—",
            ), tags=(tag,))

        self.card_n.set_value(str(len(self.suggestions)))
        self.card_cost.set_value(format_pkr(total_cost))
        self.card_critical.set_value(str(critical))

    def _selected(self):
        sel = self.tree.selection()
        if not sel:
            return None
        item_id = int(sel[0])
        return next((s for s in self.suggestions if s["id"] == item_id), None)

    def _edit_popup(self):
        sug = self._selected()
        if not sug:
            return messagebox.showerror("Select", "Pick an item from the list first")

        win = ctk.CTkToplevel(self)
        win.title("Edit Reorder Settings")
        win.geometry("440x360")
        win.configure(fg_color=Theme.BG)
        win.lift(); win.focus_force(); win.grab_set()

        card = Card(win)
        card.pack(fill="both", expand=True, padx=16, pady=16)
        ctk.CTkLabel(card, text=sug["name"], font=Theme.F_H2,
                      text_color=Theme.TEXT).pack(pady=(18, 4))
        ctk.CTkLabel(card, text=f"Currently in stock: {sug['current_stock']:g}",
                      font=Theme.F_BODY,
                      text_color=Theme.TEXT_MUTED).pack(pady=(0, 12))

        ctk.CTkLabel(card, text="Low Stock Alert at:", font=Theme.F_BODY_BOLD,
                      text_color=Theme.TEXT, anchor="w").pack(fill="x", padx=24)
        ent_alert = StyledEntry(card, placeholder_text="Alert when stock falls below this")
        ent_alert.insert(0, str(int(sug["alert_at"])))
        ent_alert.pack(fill="x", padx=24, pady=(2, 10))

        ctk.CTkLabel(card, text="Suggested Reorder Qty:",
                      font=Theme.F_BODY_BOLD,
                      text_color=Theme.TEXT, anchor="w").pack(fill="x", padx=24)
        ent_qty = StyledEntry(card, placeholder_text="How much to order when low")
        ent_qty.insert(0, str(int(sug["suggested_qty"])))
        ent_qty.pack(fill="x", padx=24, pady=(2, 14))

        def save():
            alert = safe_int(ent_alert.get())
            qty = safe_float(ent_qty.get())
            if alert < 0 or qty < 0:
                return messagebox.showerror("Error", "Values must be ≥ 0", parent=win)
            ok, msg = self.db.update_item_reorder(
                sug["id"], alert, qty, user=self.current_user,
            )
            if ok:
                messagebox.showinfo("Saved", msg, parent=win)
                win.destroy()
                self.refresh()
            else:
                messagebox.showerror("Error", msg, parent=win)

        SuccessButton(card, text="Save", command=save, width=200).pack(pady=10)
        ent_alert.focus()

    def _whatsapp_supplier(self):
        sug = self._selected()
        if not sug:
            return messagebox.showerror("Select", "Pick an item from the list first")
        phone = (sug["supplier_phone"] or "").strip()
        if not phone:
            return messagebox.showerror("No phone",
                                          "No phone number on file for this supplier")

        # Build the WhatsApp message
        shop = Config.SHOP_NAME
        msg = (
            f"Salam,\n\nThis is {shop}.\n"
            f"Please send the following:\n\n"
            f"• {sug['name']} — {sug['suggested_qty']:g}\n\n"
            f"Total est. cost: {format_pkr(sug['est_cost'])}\n\n"
            f"Shukria."
        )

        # Normalize phone — try to construct +92 format
        digits = "".join(c for c in phone if c.isdigit())
        if digits.startswith("0"):
            digits = "92" + digits[1:]
        elif not digits.startswith("92"):
            digits = "92" + digits

        url = f"https://wa.me/{digits}?text={quote(msg)}"

        try:
            import webbrowser
            webbrowser.open(url)
        except Exception as e:
            return messagebox.showerror("Error", str(e))
