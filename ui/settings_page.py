"""
Settings — admin-configurable runtime settings.

Currently:
  - Thermal printer name (sent to OS print queue)
  - Max discount % a cashier can apply without admin override
  - Default low-stock alert threshold for new items
  - Currency display (locked to PKR for now)
  - Receipt footer text

Stored in the `settings` key/value table so they persist.
"""
from tkinter import messagebox
import customtkinter as ctk

from config import Config
from ui.components import (
    Theme, Card, HeaderLabel, MutedLabel, SectionLabel,
    PrimaryButton, SecondaryButton, SuccessButton, StyledEntry,
    safe_float, safe_int,
)


class SettingsPage(ctk.CTkScrollableFrame):
    def __init__(self, parent, db, current_user=None):
        super().__init__(parent, fg_color=Theme.BG)
        self.db = db
        self.current_user = current_user or {}

        # Header
        HeaderLabel(self, text="Settings").pack(anchor="w")
        MutedLabel(self,
                    text="Configure printer, defaults, and shop details").pack(
            anchor="w", pady=(0, 14))

        # --- Printer settings ---
        printer_card = Card(self)
        printer_card.pack(fill="x", pady=(0, 14))
        SectionLabel(printer_card, "🖨  Thermal Printer").pack(
            anchor="w", padx=14, pady=(14, 4))
        MutedLabel(printer_card,
                    text="The exact printer name as it appears in Windows.").pack(
            anchor="w", padx=14, pady=(0, 8))

        ctk.CTkLabel(printer_card, text="Printer Name:",
                      font=Theme.F_BODY_BOLD,
                      text_color=Theme.TEXT, anchor="w").pack(
            fill="x", padx=14, pady=(8, 2))
        self.ent_printer = StyledEntry(printer_card,
                                         placeholder_text="e.g. Star TSP100 Cutter (TSP143)")
        self.ent_printer.pack(fill="x", padx=14, pady=(0, 14))

        # --- POS settings ---
        pos_card = Card(self)
        pos_card.pack(fill="x", pady=(0, 14))
        SectionLabel(pos_card, "🛒  POS").pack(
            anchor="w", padx=14, pady=(14, 4))

        ctk.CTkLabel(pos_card, text="Max Discount % a Cashier can apply:",
                      font=Theme.F_BODY_BOLD,
                      text_color=Theme.TEXT, anchor="w").pack(
            fill="x", padx=14, pady=(8, 2))
        MutedLabel(
            pos_card,
            text="Anything higher requires admin approval. 0 = no limit.",
        ).pack(anchor="w", padx=14, pady=(0, 4))
        self.ent_max_discount = StyledEntry(pos_card,
                                              placeholder_text="e.g. 10")
        self.ent_max_discount.pack(fill="x", padx=14, pady=(0, 14))

        # --- Inventory defaults ---
        inv_card = Card(self)
        inv_card.pack(fill="x", pady=(0, 14))
        SectionLabel(inv_card, "📦  Inventory Defaults").pack(
            anchor="w", padx=14, pady=(14, 4))

        ctk.CTkLabel(inv_card, text="Default low-stock alert threshold:",
                      font=Theme.F_BODY_BOLD,
                      text_color=Theme.TEXT, anchor="w").pack(
            fill="x", padx=14, pady=(8, 2))
        self.ent_low_stock_default = StyledEntry(inv_card,
                                                    placeholder_text="e.g. 5")
        self.ent_low_stock_default.pack(fill="x", padx=14, pady=(0, 14))

        # --- Receipt ---
        recpt_card = Card(self)
        recpt_card.pack(fill="x", pady=(0, 14))
        SectionLabel(recpt_card, "🧾  Receipt").pack(
            anchor="w", padx=14, pady=(14, 4))

        ctk.CTkLabel(recpt_card, text="Footer text on printed bill:",
                      font=Theme.F_BODY_BOLD,
                      text_color=Theme.TEXT, anchor="w").pack(
            fill="x", padx=14, pady=(8, 2))
        self.ent_footer = StyledEntry(recpt_card,
                                        placeholder_text="e.g. Thank you for your business!")
        self.ent_footer.pack(fill="x", padx=14, pady=(0, 14))

        # --- Backups / Restore settings ---
        backup_card = Card(self)
        backup_card.pack(fill="x", pady=(0, 14))
        SectionLabel(backup_card, "💾  Restore Backup").pack(
            anchor="w", padx=14, pady=(14, 4))
        MutedLabel(backup_card,
                    text="Restore database from a previously saved daily backup. Restoring will overwrite current data.").pack(
            anchor="w", padx=14, pady=(0, 8))

        ctk.CTkLabel(backup_card, text="Available Backups:",
                      font=Theme.F_BODY_BOLD,
                      text_color=Theme.TEXT, anchor="w").pack(
            fill="x", padx=14, pady=(8, 2))
            
        backup_row = ctk.CTkFrame(backup_card, fg_color="transparent")
        backup_row.pack(fill="x", padx=14, pady=(0, 14))

        self.combo_backups = ctk.CTkComboBox(
            backup_row, values=[], width=250, state="readonly",
            font=Theme.F_BODY, dropdown_font=Theme.F_BODY
        )
        self.combo_backups.pack(side="left")
        
        SecondaryButton(backup_row, text="📂  Restore Selected Backup",
                        command=self._restore_backup, width=220).pack(side="left", padx=14)

        # --- Save bar ---
        save_bar = ctk.CTkFrame(self, fg_color="transparent")
        save_bar.pack(fill="x", pady=14)
        SuccessButton(save_bar, text="💾  Save All Settings",
                       command=self._save_all, width=240).pack(side="right")
        SecondaryButton(save_bar, text="↻  Reload",
                          command=self.refresh, width=120).pack(side="right", padx=8)

        # Info card
        info = Card(self)
        info.pack(fill="x", pady=(0, 14))
        SectionLabel(info, "ℹ  About").pack(
            anchor="w", padx=14, pady=(14, 4))
        MutedLabel(info,
                    text=f"{Config.APP_NAME}\nVersion {Config.APP_VERSION}\n"
                          f"Shop: {Config.SHOP_NAME}").pack(
            anchor="w", padx=14, pady=(0, 14))

        self.refresh()

    def refresh(self):
        """Load values from DB."""
        self.ent_printer.delete(0, "end")
        self.ent_printer.insert(0, self.db.get_setting(
            "printer_name", "Star TSP100 Cutter (TSP143)"))

        self.ent_max_discount.delete(0, "end")
        self.ent_max_discount.insert(0, self.db.get_setting(
            "max_cashier_discount", "10"))

        self.ent_low_stock_default.delete(0, "end")
        self.ent_low_stock_default.insert(0, self.db.get_setting(
            "default_low_stock", "5"))

        self.ent_footer.delete(0, "end")
        self.ent_footer.insert(0, self.db.get_setting(
            "receipt_footer", "Thank you for your business!"))

        # Populate backups list
        import os
        try:
            os.makedirs(Config.BACKUP_FOLDER, exist_ok=True)
            files = sorted(
                [f for f in os.listdir(Config.BACKUP_FOLDER) if f.startswith("store_backup_") and f.endswith(".db")],
                reverse=True
            )
            self.combo_backups.configure(values=files)
            if files:
                self.combo_backups.set(files[0])
            else:
                self.combo_backups.set("No backups found")
        except Exception:
            self.combo_backups.configure(values=[])
            self.combo_backups.set("No backups found")

    def _restore_backup(self):
        import os
        import shutil
        selected = self.combo_backups.get()
        if not selected or selected == "No backups found":
            return messagebox.showerror("Error", "Please select a valid backup to restore")
            
        backup_path = os.path.join(Config.BACKUP_FOLDER, selected)
        if not os.path.exists(backup_path):
            return messagebox.showerror("Error", "Selected backup file does not exist")
            
        if not messagebox.askyesno(
            "Confirm Restore",
            f"Are you sure you want to restore the database from backup: {selected}?\n\n"
            "WARNING: This will overwrite all current sales, inventory, and customer records with the backup state. "
            "The application will close immediately after restoration, and you must restart it.",
            parent=self.winfo_toplevel()
        ):
            return
            
        try:
            # Overwrite active database file
            shutil.copy(backup_path, Config.DB_PATH)
            messagebox.showinfo(
                "Restored",
                "Database restored successfully!\n\nThe application will now close. Please open it again.",
                parent=self.winfo_toplevel()
            )
            # Destroy application window to close it
            self.winfo_toplevel().destroy()
        except Exception as e:
            messagebox.showerror("Error", f"Failed to restore database: {e}")

    def _save_all(self):
        printer = self.ent_printer.get().strip()
        max_disc = safe_float(self.ent_max_discount.get())
        low = safe_int(self.ent_low_stock_default.get())
        footer = self.ent_footer.get().strip()

        if max_disc < 0 or max_disc > 100:
            return messagebox.showerror("Error",
                                          "Max discount must be 0-100")
        if low < 0:
            return messagebox.showerror("Error",
                                          "Low-stock default cannot be negative")

        try:
            self.db.set_setting("printer_name", printer,
                                  user=self.current_user)
            self.db.set_setting("max_cashier_discount", max_disc,
                                  user=self.current_user)
            self.db.set_setting("default_low_stock", low,
                                  user=self.current_user)
            self.db.set_setting("receipt_footer", footer,
                                  user=self.current_user)
            messagebox.showinfo("Saved",
                                  "Settings saved. Restart printing tasks "
                                  "to pick up the new printer name.")
        except Exception as e:
            messagebox.showerror("Error", str(e))
