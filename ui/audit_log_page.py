"""
Audit Log Viewer (admin only).

Shows the immutable trail of who did what:
  - Logins / logouts
  - Sales / returns
  - Inventory changes (barcode, reorder, UOM)
  - Expenses (added / deleted)
  - Cash sessions
  - User management
  - Settings changes
"""
import csv
from datetime import datetime, timedelta
from tkinter import ttk, messagebox, filedialog
import customtkinter as ctk

try:
    from tkcalendar import DateEntry
    HAS_CAL = True
except ImportError:
    HAS_CAL = False

from ui.components import (
    Theme, Card, HeaderLabel, MutedLabel, SectionLabel,
    PrimaryButton, SecondaryButton, StyledEntry, _ResponsiveConfig,
)


class AuditLogPage(ctk.CTkFrame):
    def __init__(self, parent, db, current_user=None):
        super().__init__(parent, fg_color=Theme.BG)
        self.db = db
        self.current_user = current_user or {}

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        # Header
        head = ctk.CTkFrame(self, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        HeaderLabel(head, text="Audit Log").pack(anchor="w")
        MutedLabel(head,
                    text="Who did what — sensitive actions are recorded here").pack(anchor="w")

        # Filter bar
        bar = Card(self)
        bar.grid(row=1, column=0, sticky="ew", pady=(0, 10))

        inner = ctk.CTkFrame(bar, fg_color="transparent")
        inner.pack(fill="x", padx=14, pady=14)

        ctk.CTkLabel(inner, text="From:", font=Theme.F_BODY,
                      text_color=Theme.TEXT).pack(side="left", padx=(0, 4))
        if HAS_CAL:
            self.ent_from = DateEntry(inner, width=12, date_pattern="yyyy-mm-dd",
                                       font=(Theme.FONT_FAMILY, Theme.F_BODY[1]))
            try:
                self.ent_from.set_date((datetime.now() - timedelta(days=7)).date())
            except Exception:
                pass
            self.ent_from.bind("<<DateEntrySelected>>", lambda e: self.refresh())
        else:
            self.ent_from = StyledEntry(inner, placeholder_text="YYYY-MM-DD", width=140)
        self.ent_from.pack(side="left", padx=4)

        ctk.CTkLabel(inner, text="To:", font=Theme.F_BODY,
                      text_color=Theme.TEXT).pack(side="left", padx=(10, 4))
        if HAS_CAL:
            self.ent_to = DateEntry(inner, width=12, date_pattern="yyyy-mm-dd",
                                     font=(Theme.FONT_FAMILY, Theme.F_BODY[1]))
            self.ent_to.bind("<<DateEntrySelected>>", lambda e: self.refresh())
        else:
            self.ent_to = StyledEntry(inner, placeholder_text="YYYY-MM-DD", width=140)
            self.ent_to.insert(0, datetime.now().strftime("%Y-%m-%d"))
        self.ent_to.pack(side="left", padx=4)

        ctk.CTkLabel(inner, text="User:", font=Theme.F_BODY,
                      text_color=Theme.TEXT).pack(side="left", padx=(14, 4))
        self.ent_user = StyledEntry(inner, placeholder_text="username", width=140)
        self.ent_user.bind("<KeyRelease>", lambda e: self.refresh())
        self.ent_user.pack(side="left", padx=4)

        ctk.CTkLabel(inner, text="Action:", font=Theme.F_BODY,
                      text_color=Theme.TEXT).pack(side="left", padx=(14, 4))
        self.ent_action = StyledEntry(inner, placeholder_text="e.g. SALE", width=140)
        self.ent_action.bind("<KeyRelease>", lambda e: self.refresh())
        self.ent_action.pack(side="left", padx=4)

        SecondaryButton(inner, text="↻  Refresh",
                          command=self.refresh, width=110).pack(side="left", padx=8)
        PrimaryButton(inner, text="⬇  Export CSV",
                       command=self._export, width=140).pack(side="right")

        # Table
        wrap = Card(self)
        wrap.grid(row=2, column=0, sticky="nsew")
        wrap.grid_rowconfigure(1, weight=1)
        wrap.grid_columnconfigure(0, weight=1)

        SectionLabel(wrap, "Activity").grid(
            row=0, column=0, sticky="w", padx=14, pady=14)

        tree_wrap = ctk.CTkFrame(wrap, fg_color="transparent")
        tree_wrap.grid(row=1, column=0, sticky="nsew", padx=14, pady=(0, 14))
        tree_wrap.grid_rowconfigure(0, weight=1)
        tree_wrap.grid_columnconfigure(0, weight=1)

        cols = ("Time", "User", "Action", "Entity", "Entity ID",
                 "Old → New", "Notes")
        widths = (160, 110, 160, 100, 80, 260, 220) if not _ResponsiveConfig.is_compact \
                  else (140, 90, 140, 90, 70, 200, 160)
        self.tree = ttk.Treeview(tree_wrap, columns=cols, show="headings")
        for c, w in zip(cols, widths):
            self.tree.heading(c, text=c)
            self.tree.column(c, width=w, anchor="w", minwidth=60)
        self.tree.grid(row=0, column=0, sticky="nsew")

        sb = ttk.Scrollbar(tree_wrap, orient="vertical",
                            command=self.tree.yview)
        sb.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=sb.set)

        self.refresh()

    def refresh(self):
        d_from = self._date(self.ent_from)
        d_to = self._date(self.ent_to)
        user = self.ent_user.get().strip() or None
        action = self.ent_action.get().strip() or None

        try:
            rows = self.db.fetch_audit_log(
                date_from=d_from, date_to=d_to,
                user_filter=user, action_filter=action,
                limit=2000,
            )
        except Exception as e:
            return messagebox.showerror("Error", str(e))

        for it in self.tree.get_children():
            self.tree.delete(it)
        for r in rows:
            old = r["old_value"] or ""
            new = r["new_value"] or ""
            if old and new:
                change = f"{old} → {new}"
            elif new:
                change = new
            elif old:
                change = old
            else:
                change = ""
            self.tree.insert("", "end", values=(
                r["date_time"], r["username"] or "—",
                r["action"], r["entity_type"] or "",
                r["entity_id"] or "", change,
                r["notes"] or "",
            ))

    def _date(self, widget):
        if HAS_CAL:
            try:
                raw = widget.get().strip()
                if not raw:
                    return None
                return widget.get_date().strftime("%Y-%m-%d")
            except Exception:
                return None
        txt = widget.get().strip()
        return txt if txt else None

    def _export(self):
        path = filedialog.asksaveasfilename(
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv")],
            initialfile=f"audit_log_{datetime.now().strftime('%Y%m%d')}.csv",
        )
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(["Time", "User", "Action", "Entity",
                              "Entity ID", "Old", "New", "Notes"])
                d_from = self._date(self.ent_from)
                d_to = self._date(self.ent_to)
                user = self.ent_user.get().strip() or None
                action = self.ent_action.get().strip() or None
                rows = self.db.fetch_audit_log(
                    date_from=d_from, date_to=d_to,
                    user_filter=user, action_filter=action,
                    limit=10000,
                )
                for r in rows:
                    w.writerow([
                        r["date_time"], r["username"], r["action"],
                        r["entity_type"], r["entity_id"],
                        r["old_value"], r["new_value"], r["notes"],
                    ])
            messagebox.showinfo("Exported", f"Saved to:\n{path}")
        except Exception as e:
            messagebox.showerror("Error", str(e))
