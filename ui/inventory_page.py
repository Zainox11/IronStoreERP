"""Inventory management — add, edit, restock, import from Excel."""
import customtkinter as ctk
from tkinter import ttk, messagebox, filedialog
import tkinter as tk
import pandas as pd

from config import format_pkr
from ui.components import (
    Theme, Card, HeaderLabel, MutedLabel, SectionLabel,
    PrimaryButton, SecondaryButton, SuccessButton, DangerButton,
    WarningButton, GhostButton, StyledEntry, safe_float, safe_int,
)


class InventoryPage(ctk.CTkFrame):
    def __init__(self, parent, db, user_role="Admin", current_user=None):
        super().__init__(parent, fg_color=Theme.BG)
        self.db = db
        self.user_role = user_role
        self.current_user = current_user or {}
        self.current_filter = "All"
        self.all_inventory_data = []
        self.sel_id = None
        self.sel_name = ""
        self.sel_type = ""
        self.sel_curr_cp = 0
        self.sel_curr_stock = 0

        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self._build_left_panel()
        self._build_right_panel()
        self.load_data()

    # ============= LEFT (tabs: New / Restock / Edit) =============
    def _build_left_panel(self):
        wrap = Card(self)
        wrap.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        wrap.grid_rowconfigure(0, weight=1)
        wrap.grid_columnconfigure(0, weight=1)

        self.left_panel = ctk.CTkTabview(
            wrap, width=320,
            fg_color=Theme.BG_PANEL,
            segmented_button_fg_color=Theme.BG,
            segmented_button_selected_color=Theme.PRIMARY,
            segmented_button_selected_hover_color=Theme.PRIMARY_HOVER,
            text_color=Theme.TEXT,
        )
        self.left_panel.grid(row=0, column=0, sticky="nsew", padx=10, pady=10)

        self.tab_new = self.left_panel.add("Add New")
        self._setup_new_item_tab()

        if self.user_role == "Admin":
            self.tab_stock = self.left_panel.add("Restock")
            self.tab_edit = self.left_panel.add("Edit / Delete")
            self._setup_purchase_tab()
            self._setup_edit_tab()

    def _setup_new_item_tab(self):
        SecondaryButton(self.tab_new, text="📥  Import from Excel / CSV",
                          command=self._import_from_excel, width=300).pack(
            fill="x", padx=10, pady=10)

        SectionLabel(self.tab_new, "Item Type").pack(
            anchor="w", padx=10, pady=(8, 4))

        self.item_type_var = tk.StringVar(value="Hardware")
        type_frame = ctk.CTkFrame(self.tab_new, fg_color="transparent")
        type_frame.pack(fill="x", padx=10)
        for t in ["Hardware", "Iron", "Pipe", "Round Pipe", "Prime Pipe"]:
            ctk.CTkRadioButton(
                type_frame, text=t, variable=self.item_type_var, value=t,
                command=self._update_inputs_tab1,
                font=Theme.F_BODY, text_color=Theme.TEXT,
                fg_color=Theme.PRIMARY, hover_color=Theme.PRIMARY_HOVER,
            ).pack(anchor="w", pady=2)

        # Common fields
        self.entry_name = StyledEntry(self.tab_new, placeholder_text="Item name (include size)")
        self.entry_name.pack(fill="x", padx=10, pady=(12, 4))
        self.entry_category = StyledEntry(self.tab_new, placeholder_text="Category")
        self.entry_category.pack(fill="x", padx=10, pady=4)

        self.dynamic_frame = ctk.CTkFrame(self.tab_new, fg_color="transparent")
        self.dynamic_frame.pack(fill="x", padx=10, pady=4)
        self.entries = {}

        self.entry_s_name = StyledEntry(self.tab_new, placeholder_text="Supplier name")
        self.entry_s_name.pack(fill="x", padx=10, pady=4)
        self.entry_s_phone = StyledEntry(self.tab_new, placeholder_text="Supplier phone")
        self.entry_s_phone.pack(fill="x", padx=10, pady=(4, 12))

        SuccessButton(self.tab_new, text="✓  Save Item",
                       command=self._add_item, width=300).pack(
            fill="x", padx=10, pady=10)

        self._update_inputs_tab1()

    def _update_inputs_tab1(self):
        for w in self.dynamic_frame.winfo_children():
            w.destroy()
        sel = self.item_type_var.get()
        self.entries = {}

        if sel == "Hardware":
            for key, ph in [
                ("qty", "Opening stock (qty)"),
                ("cp", "Cost price"),
                ("sp", "Selling price"),
                ("alert", "Low-stock alert"),
            ]:
                self.entries[key] = StyledEntry(self.dynamic_frame, placeholder_text=ph)
                self.entries[key].pack(fill="x", pady=3)

        elif sel in ("Pipe", "Round Pipe", "Prime Pipe"):
            for key, ph, default in [
                ("gauge", "Gauge (e.g. 18)", None),
                ("qty", "Total lengths", None),
                ("foot_rate", "Rate per foot (cost)", None),
                ("pipe_len", "Length (default 20)", "20"),
                ("percent", "Profit margin %", None),
                ("alert", "Low-stock alert", None),
            ]:
                e = StyledEntry(self.dynamic_frame, placeholder_text=ph)
                if default:
                    e.insert(0, default)
                e.pack(fill="x", pady=3)
                self.entries[key] = e

        elif sel == "Iron":
            for key, ph in [
                ("weight", "Total weight (kg)"),
                ("cp", "Cost rate per kg"),
                ("sp", "Sale rate per kg"),
                ("alert", "Low-stock alert (kg)"),
            ]:
                self.entries[key] = StyledEntry(self.dynamic_frame, placeholder_text=ph)
                self.entries[key].pack(fill="x", pady=3)

    def _add_item(self):
        name = self.entry_name.get().strip()
        if not name:
            return messagebox.showerror("Error", "Item name is required")
        cat = self.entry_category.get().strip()
        itype = self.item_type_var.get()
        s_name = self.entry_s_name.get().strip()
        s_phone = self.entry_s_phone.get().strip()
        try:
            qty, feet, weight = 0, 0, 0
            gauge, size = "", ""
            alert, cp, sp = 5, 0, 0

            if itype == "Hardware":
                qty = safe_float(self.entries["qty"].get())
                cp = safe_float(self.entries["cp"].get())
                sp = safe_float(self.entries["sp"].get())
                alert = safe_int(self.entries["alert"].get())
            elif itype in ("Pipe", "Round Pipe", "Prime Pipe"):
                gauge = self.entries["gauge"].get()
                qty = safe_float(self.entries["qty"].get())
                foot_rate = safe_float(self.entries["foot_rate"].get())
                pipe_len = safe_float(self.entries["pipe_len"].get()) or 20
                percent = safe_float(self.entries["percent"].get())
                cp = foot_rate * pipe_len
                sp = cp * (1 + percent / 100)
                alert = safe_int(self.entries["alert"].get())
            elif itype == "Iron":
                weight = safe_float(self.entries["weight"].get())
                cp = safe_float(self.entries["cp"].get())
                sp = safe_float(self.entries["sp"].get())
                alert = safe_int(self.entries["alert"].get())

            self.db.add_item(name, cat, itype, gauge, size,
                              round(cp, 2), round(sp, 2),
                              qty, feet, weight, 0, alert, s_name, s_phone)
            messagebox.showinfo("Success", "Item added")
            self.load_data()
            self.entry_name.delete(0, "end")
        except Exception as e:
            messagebox.showerror("Error", str(e))

    # ============= Restock tab =============
    def _setup_purchase_tab(self):
        MutedLabel(self.tab_stock,
                    "Select an item from the table on the right").pack(pady=8)
        self.lbl_sel_stock = ctk.CTkLabel(
            self.tab_stock, text="None selected",
            font=Theme.F_BODY_BOLD, text_color=Theme.TEXT_MUTED,
        )
        self.lbl_sel_stock.pack(pady=8)
        self.purchase_frame = ctk.CTkFrame(self.tab_stock, fg_color="transparent")
        self.purchase_frame.pack(fill="both", expand=True, padx=10)

    def _load_purchase_inputs(self):
        for w in self.purchase_frame.winfo_children():
            w.destroy()
        self.p_entries = {}

        if self.sel_type in ("Pipe", "Round Pipe", "Prime Pipe"):
            MutedLabel(self.purchase_frame,
                        f"Adding stock for: {self.sel_name}").pack(pady=4)
            for key, ph, default in [
                ("qty", "New lengths", None),
                ("foot_rate", "New rate per foot", None),
                ("pipe_len", "Pipe length", "20"),
                ("percent", "Profit %", None),
            ]:
                e = StyledEntry(self.purchase_frame, placeholder_text=ph)
                if default:
                    e.insert(0, default)
                e.pack(fill="x", pady=4)
                self.p_entries[key] = e
            WarningButton(self.purchase_frame, text="➕  Add Stock",
                           command=self._restock_pipe, width=300).pack(pady=10)
        else:
            unit = "kg" if self.sel_type == "Iron" else "pcs"
            MutedLabel(self.purchase_frame,
                        f"Adding stock: {self.sel_name} ({unit})").pack(pady=4)
            for key, ph in [
                ("qty", f"New qty ({unit})"),
                ("cp", "New cost price"),
                ("sp", "New sale price"),
            ]:
                self.p_entries[key] = StyledEntry(self.purchase_frame, placeholder_text=ph)
                self.p_entries[key].pack(fill="x", pady=4)
            WarningButton(self.purchase_frame, text="➕  Add Stock",
                           command=self._restock_general, width=300).pack(pady=10)

    def _restock_pipe(self):
        try:
            new_qty = safe_float(self.p_entries["qty"].get())
            foot_rate = safe_float(self.p_entries["foot_rate"].get())
            pipe_len = safe_float(self.p_entries["pipe_len"].get())
            new_percent = safe_float(self.p_entries["percent"].get())
            if new_qty <= 0:
                return messagebox.showerror("Error", "Quantity must be > 0")

            new_cp_per_pipe = foot_rate * pipe_len
            new_sp = new_cp_per_pipe * (1 + new_percent / 100)

            old_val = self.sel_curr_stock * self.sel_curr_cp
            new_val = new_qty * new_cp_per_pipe
            total_stock = self.sel_curr_stock + new_qty
            avg_cp = (old_val + new_val) / total_stock if total_stock > 0 else new_cp_per_pipe

            self.db.execute_query(
                "UPDATE inventory SET stock_qty=?, cost_price=?, selling_price=? WHERE id=?",
                (total_stock, round(avg_cp, 2), round(new_sp, 2), self.sel_id)
            )
            messagebox.showinfo("Success", "Stock updated")
            self.load_data()
        except Exception as e:
            messagebox.showerror("Error", str(e))

    def _restock_general(self):
        try:
            new_qty = safe_float(self.p_entries["qty"].get())
            new_cp = safe_float(self.p_entries["cp"].get())
            new_sp = safe_float(self.p_entries["sp"].get())
            if new_qty <= 0:
                return messagebox.showerror("Error", "Quantity must be > 0")

            old_val = self.sel_curr_stock * self.sel_curr_cp
            new_val = new_qty * new_cp
            total_stock = self.sel_curr_stock + new_qty
            avg_cp = (old_val + new_val) / total_stock if total_stock > 0 else new_cp

            col = "stock_qty" if self.sel_type == "Hardware" else "stock_weight"
            self.db.execute_query(
                f"UPDATE inventory SET {col}=?, cost_price=?, selling_price=? WHERE id=?",
                (total_stock, round(avg_cp, 2), round(new_sp, 2), self.sel_id)
            )
            messagebox.showinfo("Success", "Stock updated")
            self.load_data()
        except Exception as e:
            messagebox.showerror("Error", str(e))

    # ============= Edit / Delete tab =============
    def _setup_edit_tab(self):
        self.edit_id_lbl = ctk.CTkLabel(
            self.tab_edit, text="ID: —",
            font=Theme.F_BODY_BOLD, text_color=Theme.TEXT,
        )
        self.edit_id_lbl.pack(pady=8)
        self.e_name = StyledEntry(self.tab_edit, placeholder_text="Name (with size)")
        self.e_name.pack(fill="x", padx=10, pady=4)
        self.e_cat = StyledEntry(self.tab_edit, placeholder_text="Category")
        self.e_cat.pack(fill="x", padx=10, pady=4)
        self.e_sp = StyledEntry(self.tab_edit, placeholder_text="Selling price")
        self.e_sp.pack(fill="x", padx=10, pady=4)
        self.e_cp = StyledEntry(self.tab_edit, placeholder_text="Cost price")
        self.e_cp.pack(fill="x", padx=10, pady=4)
        self.e_alert = StyledEntry(self.tab_edit, placeholder_text="Low-stock alert")
        self.e_alert.pack(fill="x", padx=10, pady=4)
        self.e_gauge = StyledEntry(self.tab_edit, placeholder_text="Gauge")
        self.e_gauge.pack(fill="x", padx=10, pady=4)

        # NEW v2.3: barcode + reorder qty + UOM fields
        self.e_barcode = StyledEntry(self.tab_edit,
                                       placeholder_text="Barcode (optional)")
        self.e_barcode.pack(fill="x", padx=10, pady=(8, 4))

        self.e_reorder = StyledEntry(self.tab_edit,
                                       placeholder_text="Suggested reorder qty")
        self.e_reorder.pack(fill="x", padx=10, pady=4)

        # UOM row: sale unit | purchase unit | conversion factor
        uom_lbl = ctk.CTkLabel(self.tab_edit, text="Units (Sale / Purchase / Conversion):",
                                 font=Theme.F_SMALL, text_color=Theme.TEXT_MUTED,
                                 anchor="w")
        uom_lbl.pack(fill="x", padx=10, pady=(8, 0))
        uom_frame = ctk.CTkFrame(self.tab_edit, fg_color="transparent")
        uom_frame.pack(fill="x", padx=10, pady=4)
        self.e_uom_sale = StyledEntry(uom_frame, placeholder_text="sale (e.g. pcs)")
        self.e_uom_sale.pack(side="left", fill="x", expand=True, padx=(0, 2))
        self.e_uom_purchase = StyledEntry(uom_frame, placeholder_text="purchase (e.g. box)")
        self.e_uom_purchase.pack(side="left", fill="x", expand=True, padx=2)
        self.e_uom_conv = StyledEntry(uom_frame, placeholder_text="conv (e.g. 12)")
        self.e_uom_conv.pack(side="left", fill="x", expand=True, padx=(2, 0))

        btn_row = ctk.CTkFrame(self.tab_edit, fg_color="transparent")
        btn_row.pack(fill="x", padx=10, pady=14)
        PrimaryButton(btn_row, text="Update",
                       command=self._save_edit, width=140).pack(side="left", expand=True, padx=4)
        DangerButton(btn_row, text="Delete",
                      command=self._delete_item, width=140).pack(side="right", expand=True, padx=4)

    def _save_edit(self):
        if not self.sel_id:
            return
        try:
            self.db.update_item_details(
                self.sel_id, self.e_name.get(), self.e_cat.get(), self.sel_type,
                self.e_gauge.get(), "",
                safe_float(self.e_cp.get()), safe_float(self.e_sp.get()),
                safe_int(self.e_alert.get()), "", ""
            )
            # Save barcode (may be unique-rejected)
            bc = self.e_barcode.get().strip()
            ok, msg = self.db.update_item_barcode(
                self.sel_id, bc, user=self.current_user
            )
            if not ok:
                messagebox.showwarning("Barcode", msg)
            # Reorder qty
            self.db.update_item_reorder(
                self.sel_id, safe_int(self.e_alert.get()),
                safe_float(self.e_reorder.get()),
                user=self.current_user,
            )
            # UOM (only if user filled something)
            uom_sale = self.e_uom_sale.get().strip() or "pcs"
            uom_purchase = self.e_uom_purchase.get().strip() or uom_sale
            uom_conv = safe_float(self.e_uom_conv.get()) or 1
            self.db.update_item_uom(
                self.sel_id, uom_sale, uom_purchase, uom_conv,
                user=self.current_user,
            )
            messagebox.showinfo("Success", "Updated")
            self.load_data()
        except Exception as e:
            messagebox.showerror("Error", str(e))

    def _delete_item(self):
        if self.sel_id and messagebox.askyesno("Confirm", "Delete this item?"):
            self.db.delete_item(self.sel_id)
            self.load_data()

    # ============= RIGHT (table + search + filter) =============
    def _build_right_panel(self):
        right = Card(self)
        right.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        right.grid_rowconfigure(2, weight=1)
        right.grid_columnconfigure(0, weight=1)

        # Top bar
        top = ctk.CTkFrame(right, fg_color="transparent")
        top.grid(row=0, column=0, sticky="ew", padx=14, pady=14)
        top.grid_columnconfigure(1, weight=1)

        HeaderLabel(top, text="Inventory").grid(row=0, column=0, sticky="w")

        search_row = ctk.CTkFrame(top, fg_color="transparent")
        search_row.grid(row=0, column=1, sticky="e")
        ctk.CTkLabel(search_row, text="🔍",
                      font=(Theme.FONT_FAMILY, 14)).pack(side="left", padx=(0, 4))
        self.ent_search = StyledEntry(search_row, width=260,
                                        placeholder_text="Search name, gauge, type...")
        self.ent_search.pack(side="left")
        self.ent_search.bind("<KeyRelease>", self._filter_data_by_search)
        SecondaryButton(search_row, text="↻  Refresh",
                          command=self.load_data, width=110).pack(side="left", padx=(8, 0))

        # Category filter
        self.filter_var = ctk.StringVar(value="All")
        ctk.CTkSegmentedButton(
            right,
            values=["All", "Hardware", "Pipe", "Round Pipe", "Prime Pipe", "Iron"],
            variable=self.filter_var, command=self._apply_category_filter,
            selected_color=Theme.PRIMARY, selected_hover_color=Theme.PRIMARY_HOVER,
            font=Theme.F_SMALL_BOLD,
        ).grid(row=1, column=0, sticky="ew", padx=14, pady=(0, 10))

        # Treeview
        tree_wrap = ctk.CTkFrame(right, fg_color="transparent")
        tree_wrap.grid(row=2, column=0, sticky="nsew", padx=14, pady=(0, 14))
        tree_wrap.grid_rowconfigure(0, weight=1)
        tree_wrap.grid_columnconfigure(0, weight=1)

        if self.user_role == "Admin":
            cols = ("ID", "Name", "Type", "Gauge", "Stock", "Cost", "Price", "Supplier")
            widths = (50, 220, 90, 60, 90, 80, 80, 130)
        else:
            cols = ("ID", "Name", "Type", "Gauge", "Stock", "Price", "Supplier")
            widths = (50, 240, 100, 70, 100, 90, 150)

        self.tree = ttk.Treeview(tree_wrap, columns=cols, show="headings")
        for c, w in zip(cols, widths):
            self.tree.heading(c, text=c)
            anchor = "center" if c in ("Gauge", "Stock", "ID") else "w"
            self.tree.column(c, width=w, anchor=anchor)
        self.tree.grid(row=0, column=0, sticky="nsew")
        sb = ttk.Scrollbar(tree_wrap, orient="vertical", command=self.tree.yview)
        sb.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=sb.set)

        if self.user_role == "Admin":
            self.tree.bind("<<TreeviewSelect>>", self._on_tree_select)

    def _apply_category_filter(self, value):
        self.current_filter = value
        self._render_table(self.all_inventory_data)

    def _filter_data_by_search(self, event=None):
        self.sel_id = None
        if hasattr(self, "lbl_sel_stock"):
            self.lbl_sel_stock.configure(text="None selected")
        q = self.ent_search.get().lower().strip()
        if not q:
            self._render_table(self.all_inventory_data)
            return
        filtered = []
        for item in self.all_inventory_data:
            text = (
                (item["name"] or "").lower() + " " +
                (item["item_type"] or "").lower() + " " +
                (item["gauge"] or "").lower()
            )
            if q in text:
                filtered.append(item)
        self._render_table(filtered)

    def load_data(self):
        self.all_inventory_data = self.db.fetch_all_items()
        self._render_table(self.all_inventory_data)

    def _render_table(self, data_list):
        for it in self.tree.get_children():
            self.tree.delete(it)
        for r in data_list:
            if self.current_filter != "All" and r["item_type"] != self.current_filter:
                continue
            stock = f"{r['stock_weight']:g} kg" if r["item_type"] == "Iron" \
                     else f"{int(r['stock_qty'])}"
            gauge = r["gauge"] or "—"
            if self.user_role == "Admin":
                self.tree.insert("", "end", values=(
                    r["id"], r["name"], r["item_type"], gauge, stock,
                    format_pkr(r["cost_price"] or 0),
                    format_pkr(r["selling_price"] or 0),
                    r["supplier_name"] or "—",
                ))
            else:
                self.tree.insert("", "end", values=(
                    r["id"], r["name"], r["item_type"], gauge, stock,
                    format_pkr(r["selling_price"] or 0),
                    r["supplier_name"] or "—",
                ))

    def _on_tree_select(self, event):
        sel = self.tree.selection()
        if not sel:
            return
        item_id = self.tree.item(sel)["values"][0]
        full = next((x for x in self.all_inventory_data if x["id"] == item_id), None)
        if not full:
            return
        self.sel_id = full["id"]
        self.sel_name = full["name"]
        self.sel_type = full["item_type"]
        self.sel_curr_cp = full["cost_price"] or 0
        self.sel_curr_stock = full["stock_weight"] if self.sel_type == "Iron" else full["stock_qty"]

        self.lbl_sel_stock.configure(
            text=f"Selected: {self.sel_name}\nCurrent stock: {self.sel_curr_stock:g}",
            text_color=Theme.TEXT,
        )
        self._load_purchase_inputs()

        self.edit_id_lbl.configure(text=f"Editing ID: {self.sel_id}")

        # Safely read new columns (may be missing on a freshly-migrated DB)
        def _safe(key, default=""):
            try:
                v = full[key]
                return v if v is not None else default
            except (KeyError, IndexError):
                return default

        for e, v in [
            (self.e_name, full["name"]),
            (self.e_cat, full["category"] or ""),
            (self.e_cp, str(full["cost_price"] or 0)),
            (self.e_sp, str(full["selling_price"] or 0)),
            (self.e_alert, str(full["low_stock_alert"] or 0)),
            (self.e_gauge, full["gauge"] or ""),
            (self.e_barcode, _safe("barcode")),
            (self.e_reorder, str(_safe("reorder_qty", 0))),
            (self.e_uom_sale, _safe("uom_sale", "pcs")),
            (self.e_uom_purchase, _safe("uom_purchase", "pcs")),
            (self.e_uom_conv, str(_safe("uom_conversion", 1))),
        ]:
            e.delete(0, "end")
            e.insert(0, v)

    # ============= Excel import =============
    def _import_from_excel(self):
        dlg = ctk.CTkToplevel(self)
        dlg.title("Excel Import")
        dlg.geometry("400x220")
        dlg.configure(fg_color=Theme.BG)
        dlg.lift(); dlg.focus_force(); dlg.grab_set()

        card = Card(dlg)
        card.pack(fill="both", expand=True, padx=14, pady=14)

        ctk.CTkLabel(card, text="Choose item type for imported rows",
                      font=Theme.F_H3, text_color=Theme.TEXT).pack(pady=(20, 8))
        type_var = ctk.StringVar(value="Hardware")
        ctk.CTkOptionMenu(
            card, variable=type_var,
            values=["All (use type column)", "Hardware", "Pipe", "Round Pipe", "Prime Pipe", "Iron"],
            fg_color=Theme.PRIMARY, button_color=Theme.PRIMARY,
            button_hover_color=Theme.PRIMARY_HOVER,
        ).pack(pady=4)

        def process():
            sel_mode = type_var.get()
            dlg.destroy()
            path = filedialog.askopenfilename(
                filetypes=[("Excel", "*.xlsx"), ("CSV", "*.csv")]
            )
            if not path:
                return
            try:
                df = pd.read_csv(path) if path.endswith(".csv") else pd.read_excel(path)
                df.columns = df.columns.str.lower().str.strip()
                count = 0
                for _, row in df.iterrows():
                    name = str(row.get("name", "Unknown"))
                    cat = str(row.get("category", "General"))
                    qty = safe_float(row.get("qty", 0))
                    cp = safe_float(row.get("cost", 0))
                    sp = safe_float(row.get("price", 0))
                    supplier = str(row.get("supplier", ""))
                    gauge = str(row.get("gauge", ""))
                    if sel_mode.startswith("All"):
                        itype = str(row.get("type", row.get("item_type", "Hardware")))
                    else:
                        itype = sel_mode
                    weight = 0
                    if itype == "Iron":
                        weight = qty
                        qty = 0
                    self.db.add_item(name, cat, itype, gauge, "",
                                       cp, sp, qty, 0, weight, 0, 10, supplier, "")
                    count += 1
                messagebox.showinfo("Success", f"Imported {count} items")
                self.load_data()
            except Exception as e:
                messagebox.showerror("Import error", str(e))

        PrimaryButton(card, text="Choose File & Import",
                        command=process, width=240).pack(pady=18)
