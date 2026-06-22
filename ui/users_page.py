"""
Users — admin-only user management.

Admin can:
  - Add new users (Admin or Cashier role)
  - Disable / re-enable users
  - Reset any user's password

Last active admin cannot be disabled (DB enforces this).
"""
from tkinter import ttk, messagebox
import customtkinter as ctk

from ui.components import (
    Theme, Card, HeaderLabel, MutedLabel, SectionLabel,
    PrimaryButton, SecondaryButton, SuccessButton, DangerButton,
    WarningButton, StyledEntry,
)


class UsersPage(ctk.CTkFrame):
    def __init__(self, parent, db, current_user=None):
        super().__init__(parent, fg_color=Theme.BG)
        self.db = db
        self.current_user = current_user or {}

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        # Header
        head = ctk.CTkFrame(self, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        HeaderLabel(head, text="Users").pack(anchor="w")
        MutedLabel(head,
                    text="Manage admin and cashier accounts").pack(anchor="w")

        # Toolbar
        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.grid(row=1, column=0, sticky="ew", pady=(0, 10))

        SecondaryButton(bar, text="↻  Refresh",
                          command=self.refresh, width=110).pack(side="left")
        SuccessButton(bar, text="➕  Add User",
                       command=self._add_popup, width=160).pack(side="right")

        # Table
        wrap = Card(self)
        wrap.grid(row=2, column=0, sticky="nsew")
        wrap.grid_rowconfigure(1, weight=1)
        wrap.grid_columnconfigure(0, weight=1)

        SectionLabel(wrap, "All Users").grid(
            row=0, column=0, sticky="w", padx=14, pady=14)

        tree_wrap = ctk.CTkFrame(wrap, fg_color="transparent")
        tree_wrap.grid(row=1, column=0, sticky="nsew", padx=14, pady=(0, 14))
        tree_wrap.grid_rowconfigure(0, weight=1)
        tree_wrap.grid_columnconfigure(0, weight=1)

        cols = ("ID", "Username", "Role", "Status")
        self.tree = ttk.Treeview(tree_wrap, columns=cols, show="headings")
        for c, w in zip(cols, (60, 220, 140, 140)):
            anchor = "w" if c == "Username" else "center"
            self.tree.heading(c, text=c)
            self.tree.column(c, width=w, anchor=anchor)
        self.tree.tag_configure("inactive", foreground=Theme.TEXT_MUTED)
        self.tree.tag_configure("admin", foreground=Theme.PRIMARY,
                                 font=Theme.F_BODY_BOLD)
        self.tree.grid(row=0, column=0, sticky="nsew")

        # Action row
        actions = ctk.CTkFrame(wrap, fg_color="transparent")
        actions.grid(row=2, column=0, sticky="ew", padx=14, pady=(0, 14))
        PrimaryButton(actions, text="🔑  Reset Password",
                       command=self._reset_popup, width=180).pack(side="left")
        WarningButton(actions, text="🚫  Disable User",
                       command=lambda: self._set_active(False),
                       width=180).pack(side="left", padx=8)
        SuccessButton(actions, text="✓  Re-enable User",
                       command=lambda: self._set_active(True),
                       width=180).pack(side="left", padx=8)

        self.refresh()

    def refresh(self):
        for it in self.tree.get_children():
            self.tree.delete(it)
        try:
            rows = self.db.list_users(include_inactive=True)
        except Exception as e:
            return messagebox.showerror("Error", str(e))
        for u in rows:
            status = "Active" if u["is_active"] else "Disabled"
            tags = []
            if u["role"] == "Admin":
                tags.append("admin")
            if not u["is_active"]:
                tags.append("inactive")
            self.tree.insert("", "end", iid=str(u["id"]), values=(
                u["id"], u["username"], u["role"], status,
            ), tags=tuple(tags))

    def _selected(self):
        sel = self.tree.selection()
        if not sel:
            return None
        vals = self.tree.item(sel[0])["values"]
        return {"id": int(vals[0]), "username": vals[1],
                "role": vals[2], "status": vals[3]}

    def _add_popup(self):
        win = ctk.CTkToplevel(self)
        win.title("Add User")
        win.geometry("440x420")
        win.configure(fg_color=Theme.BG)
        win.lift(); win.focus_force(); win.grab_set()

        card = Card(win)
        card.pack(fill="both", expand=True, padx=16, pady=16)

        ctk.CTkLabel(card, text="Add New User", font=Theme.F_H2,
                      text_color=Theme.TEXT).pack(pady=(18, 14))

        ent_user = StyledEntry(card, placeholder_text="Username")
        ent_user.pack(fill="x", padx=24, pady=4)

        ent_pw = StyledEntry(card, placeholder_text="Password (min 4 chars)", show="*")
        ent_pw.pack(fill="x", padx=24, pady=4)

        ent_pw2 = StyledEntry(card, placeholder_text="Confirm password", show="*")
        ent_pw2.pack(fill="x", padx=24, pady=4)

        ctk.CTkLabel(card, text="Role:", font=Theme.F_BODY_BOLD,
                      text_color=Theme.TEXT, anchor="w").pack(fill="x", padx=24, pady=(8, 2))
        role_var = ctk.StringVar(value="Cashier")
        ctk.CTkSegmentedButton(
            card, values=["Cashier", "Admin"], variable=role_var,
            selected_color=Theme.PRIMARY,
            selected_hover_color=Theme.PRIMARY_HOVER,
            font=Theme.F_BODY_BOLD,
        ).pack(fill="x", padx=24, pady=4)

        def save():
            username = ent_user.get().strip()
            if not username:
                return messagebox.showerror("Error", "Username required",
                                              parent=win)
            pw1 = ent_pw.get()
            pw2 = ent_pw2.get()
            if pw1 != pw2:
                return messagebox.showerror("Error", "Passwords don't match",
                                              parent=win)
            ok, msg = self.db.create_user(username, pw1, role_var.get())
            if ok:
                self.db.log_audit(self.current_user, "USER_CREATED", "user",
                                    new_value=f"{username} ({role_var.get()})")
                messagebox.showinfo("Created",
                                      f"User '{username}' created.",
                                      parent=win)
                win.destroy()
                self.refresh()
            else:
                messagebox.showerror("Error", msg, parent=win)

        SuccessButton(card, text="Create User",
                       command=save, width=220).pack(pady=14)
        ent_user.focus()

    def _set_active(self, active):
        sel = self._selected()
        if not sel:
            return messagebox.showerror("Select", "Select a user first")
        if sel["id"] == self.current_user.get("id") and not active:
            return messagebox.showerror("Cannot",
                                          "You can't disable your own account")
        verb = "re-enable" if active else "disable"
        if not messagebox.askyesno("Confirm",
                                     f"Really {verb} user '{sel['username']}'?"):
            return
        ok, msg = self.db.set_user_active(sel["id"], active)
        if ok:
            self.db.log_audit(self.current_user,
                                "USER_ACTIVATED" if active else "USER_DEACTIVATED",
                                "user", entity_id=sel["id"],
                                notes=sel["username"])
            messagebox.showinfo("Done", msg)
            self.refresh()
        else:
            messagebox.showerror("Error", msg)

    def _reset_popup(self):
        sel = self._selected()
        if not sel:
            return messagebox.showerror("Select", "Select a user first")

        win = ctk.CTkToplevel(self)
        win.title("Reset Password")
        win.geometry("440x320")
        win.configure(fg_color=Theme.BG)
        win.lift(); win.focus_force(); win.grab_set()

        card = Card(win)
        card.pack(fill="both", expand=True, padx=16, pady=16)

        ctk.CTkLabel(card, text="Reset Password", font=Theme.F_H2,
                      text_color=Theme.TEXT).pack(pady=(18, 4))
        ctk.CTkLabel(card, text=f"User: {sel['username']}",
                      font=Theme.F_BODY,
                      text_color=Theme.TEXT_MUTED).pack(pady=(0, 12))

        ent_pw = StyledEntry(card, placeholder_text="New password", show="*")
        ent_pw.pack(fill="x", padx=24, pady=4)
        ent_pw2 = StyledEntry(card, placeholder_text="Confirm new password", show="*")
        ent_pw2.pack(fill="x", padx=24, pady=4)

        def save():
            pw1 = ent_pw.get()
            pw2 = ent_pw2.get()
            if pw1 != pw2:
                return messagebox.showerror("Error", "Passwords don't match",
                                              parent=win)
            ok, msg = self.db.reset_user_password(sel["id"], pw1)
            if ok:
                self.db.log_audit(self.current_user,
                                    "PASSWORD_RESET", "user",
                                    entity_id=sel["id"],
                                    notes=sel["username"])
                messagebox.showinfo("Done", msg, parent=win)
                win.destroy()
            else:
                messagebox.showerror("Error", msg, parent=win)

        SuccessButton(card, text="Reset Password",
                       command=save, width=220).pack(pady=14)
        ent_pw.focus()
