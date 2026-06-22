"""
Centralized theme + reusable widgets.

Improvements in this revision:
  - Larger fonts everywhere (readable for weak eyesight).
  - Responsive sizing helper: scales paddings/fonts down on small screens.
  - One source of truth: change a value here -> every page updates.

Design language:
  - Deep professional blue primary, teal accent.
  - Generous whitespace.
  - Clear hierarchy: bold large headings, muted secondary text.
  - Rounded corners on cards (corner_radius=12).
  - No shouty colors except for danger/return.
"""
import tkinter as tk
from tkinter import ttk
import customtkinter as ctk

from config import Config


# ============================================================
# RESPONSIVE SIZING
# ============================================================
# Set by main.py once we know the screen size; defaults are SAFE
# (i.e. medium screen). The Theme reads these multipliers each time
# a widget is built, so updating them mid-run does NOT refresh existing
# widgets — set them BEFORE the app shell is built.
# ============================================================

class _ResponsiveConfig:
    """Holds the runtime sizing multipliers. Updated by main.py once."""
    font_scale = 1.00     # text size multiplier
    pad_scale = 1.00      # padding multiplier
    is_compact = False    # True on small screens (< 1280 wide)


def configure_for_screen(screen_width: int, screen_height: int):
    """
    Called once at app startup. Picks a font/padding scale based on the
    user's screen size so the UI fits without horizontal scrolling.

    Tiers:
        XS  (<= 1280 wide):  compact mode. Slightly smaller fonts/paddings.
        SM  (1281-1599):     standard size.
        MD  (1600-1919):     +10% fonts (comfortable read).
        LG  (>= 1920):       +20% fonts (large readable monitors).
    """
    if screen_width <= 1280:
        _ResponsiveConfig.font_scale = 0.92
        _ResponsiveConfig.pad_scale = 0.85
        _ResponsiveConfig.is_compact = True
    elif screen_width <= 1599:
        _ResponsiveConfig.font_scale = 1.00
        _ResponsiveConfig.pad_scale = 1.00
        _ResponsiveConfig.is_compact = False
    elif screen_width <= 1919:
        _ResponsiveConfig.font_scale = 1.10
        _ResponsiveConfig.pad_scale = 1.05
        _ResponsiveConfig.is_compact = False
    else:
        _ResponsiveConfig.font_scale = 1.20
        _ResponsiveConfig.pad_scale = 1.10
        _ResponsiveConfig.is_compact = False

    # Initialize Theme fonts once the scale is known
    Theme._rebuild_fonts()


# ============================================================
# THEME — colors, fonts, dimensions in one place
# ============================================================
class Theme:
    # Colors
    PRIMARY = Config.COLOR_PRIMARY
    PRIMARY_HOVER = Config.COLOR_PRIMARY_HOVER
    PRIMARY_LIGHT = Config.COLOR_PRIMARY_LIGHT
    ACCENT = Config.COLOR_ACCENT
    ACCENT_HOVER = Config.COLOR_ACCENT_HOVER

    SUCCESS = Config.COLOR_SUCCESS
    SUCCESS_HOVER = Config.COLOR_SUCCESS_HOVER
    DANGER = Config.COLOR_DANGER
    DANGER_HOVER = Config.COLOR_DANGER_HOVER
    WARNING = Config.COLOR_WARNING
    WARNING_HOVER = Config.COLOR_WARNING_HOVER
    INFO = Config.COLOR_INFO

    BG = Config.COLOR_BG
    BG_PANEL = Config.COLOR_BG_PANEL
    BG_SIDEBAR = Config.COLOR_BG_SIDEBAR
    BG_SIDEBAR_HOVER = Config.COLOR_BG_SIDEBAR_HOVER

    TEXT = Config.COLOR_TEXT
    TEXT_MUTED = Config.COLOR_TEXT_MUTED
    TEXT_INVERSE = Config.COLOR_TEXT_INVERSE
    BORDER = Config.COLOR_BORDER

    TABLE_HEADER_BG = Config.COLOR_TABLE_HEADER_BG
    TABLE_HEADER_FG = Config.COLOR_TABLE_HEADER_FG
    TABLE_ROW_ALT = Config.COLOR_TABLE_ROW_ALT
    TABLE_SELECTED = Config.COLOR_TABLE_SELECTED

    # Fonts
    FONT_FAMILY = Config.FONT_FAMILY
    FONT_MONO = Config.FONT_FAMILY_MONO

    # ---- BASE FONT SIZES (LARGER for readability) ----
    # These are the source-of-truth pre-scaling sizes.
    # _BASE_* values get multiplied by font_scale on _rebuild_fonts().
    _BASE_DISPLAY = 32
    _BASE_H1 = 26
    _BASE_H2 = 21
    _BASE_H3 = 17
    _BASE_BODY = 15      # was 13 — bumped for readability
    _BASE_SMALL = 13     # was 11
    _BASE_TINY = 12      # was 10
    _BASE_KPI_VALUE = 30
    _BASE_KPI_LABEL = 14
    _BASE_BTN = 14       # button text
    _BASE_NAV = 14       # sidebar nav buttons
    _BASE_NAV_BOTTOM = 13  # sidebar bottom controls

    # Will be set by _rebuild_fonts()
    F_DISPLAY = (FONT_FAMILY, 32, "bold")
    F_H1 = (FONT_FAMILY, 26, "bold")
    F_H2 = (FONT_FAMILY, 21, "bold")
    F_H3 = (FONT_FAMILY, 17, "bold")
    F_BODY = (FONT_FAMILY, 15)
    F_BODY_BOLD = (FONT_FAMILY, 15, "bold")
    F_SMALL = (FONT_FAMILY, 13)
    F_SMALL_BOLD = (FONT_FAMILY, 13, "bold")
    F_TINY = (FONT_FAMILY, 12)
    F_KPI_VALUE = (FONT_FAMILY, 30, "bold")
    F_KPI_LABEL = (FONT_FAMILY, 14)
    F_BTN = (FONT_FAMILY, 14, "bold")
    F_NAV = (FONT_FAMILY, 14)
    F_NAV_BOTTOM = (FONT_FAMILY, 13)
    F_TREE = (FONT_FAMILY, 13)
    F_TREE_HEADING = (FONT_FAMILY, 13, "bold")

    # Sizing (base values; scaled by _rebuild_fonts via PAD/etc.)
    BTN_HEIGHT = 40
    BTN_HEIGHT_LARGE = 48
    BTN_CORNER = 8
    CARD_CORNER = 12
    PAD = 14
    ROW_HEIGHT_TREE = 34

    @classmethod
    def _rebuild_fonts(cls):
        """Recompute font tuples and sizes from the current font_scale."""
        s = _ResponsiveConfig.font_scale
        def sz(n): return max(9, int(round(n * s)))

        family = cls.FONT_FAMILY

        cls.F_DISPLAY = (family, sz(cls._BASE_DISPLAY), "bold")
        cls.F_H1 = (family, sz(cls._BASE_H1), "bold")
        cls.F_H2 = (family, sz(cls._BASE_H2), "bold")
        cls.F_H3 = (family, sz(cls._BASE_H3), "bold")
        cls.F_BODY = (family, sz(cls._BASE_BODY))
        cls.F_BODY_BOLD = (family, sz(cls._BASE_BODY), "bold")
        cls.F_SMALL = (family, sz(cls._BASE_SMALL))
        cls.F_SMALL_BOLD = (family, sz(cls._BASE_SMALL), "bold")
        cls.F_TINY = (family, sz(cls._BASE_TINY))
        cls.F_KPI_VALUE = (family, sz(cls._BASE_KPI_VALUE), "bold")
        cls.F_KPI_LABEL = (family, sz(cls._BASE_KPI_LABEL))
        cls.F_BTN = (family, sz(cls._BASE_BTN), "bold")
        cls.F_NAV = (family, sz(cls._BASE_NAV))
        cls.F_NAV_BOTTOM = (family, sz(cls._BASE_NAV_BOTTOM))
        cls.F_TREE = (family, sz(cls._BASE_SMALL))
        cls.F_TREE_HEADING = (family, sz(cls._BASE_SMALL), "bold")

        # Dimensions also scale up a little on large screens
        ps = _ResponsiveConfig.pad_scale
        cls.PAD = max(8, int(round(14 * ps)))
        cls.BTN_HEIGHT = max(34, int(round(40 * ps)))
        cls.BTN_HEIGHT_LARGE = max(40, int(round(48 * ps)))
        cls.ROW_HEIGHT_TREE = max(28, int(round(34 * ps)))


# Build fonts with defaults so even modules importing Theme before
# configure_for_screen() runs get sensible values.
Theme._rebuild_fonts()


# ============================================================
# Apply Tk ttk styles (Treeview) globally
# ============================================================
def apply_treeview_style():
    """Call once after creating root window."""
    style = ttk.Style()
    style.theme_use("clam")

    style.configure(
        "Treeview",
        font=Theme.F_TREE,
        rowheight=Theme.ROW_HEIGHT_TREE,
        background=Theme.BG_PANEL,
        foreground=Theme.TEXT,
        fieldbackground=Theme.BG_PANEL,
        borderwidth=0,
        relief="flat",
        gridcolor="#E2E8F0",
    )
    style.configure(
        "Treeview.Heading",
        font=Theme.F_TREE_HEADING,
        background=Theme.TABLE_HEADER_BG,
        foreground=Theme.TABLE_HEADER_FG,
        borderwidth=0,
        relief="flat",
        padding=(10, 8),
    )
    style.map(
        "Treeview",
        background=[("selected", Theme.TABLE_SELECTED)],
        foreground=[("selected", "white")],
    )
    style.map(
        "Treeview.Heading",
        background=[("active", Theme.PRIMARY_LIGHT)],
    )

    # Scrollbars
    style.configure("TScrollbar", background=Theme.BG_PANEL)


# Alternate row striping global patch
_original_treeview_init = ttk.Treeview.__init__
def _patched_treeview_init(self, *args, **kwargs):
    _original_treeview_init(self, *args, **kwargs)
    self.tag_configure("even", background=Theme.BG_PANEL)
    self.tag_configure("odd", background="#F1F5F9")

ttk.Treeview.__init__ = _patched_treeview_init


_original_treeview_insert = ttk.Treeview.insert
def _patched_treeview_insert(self, parent, index, *args, **kwargs):
    siblings = self.get_children(parent)
    tag = "odd" if len(siblings) % 2 == 1 else "even"
    
    if "tags" in kwargs:
        existing_tags = kwargs["tags"]
        if isinstance(existing_tags, str):
            kwargs["tags"] = (existing_tags, tag)
        else:
            kwargs["tags"] = tuple(existing_tags) + (tag,)
    else:
        kwargs["tags"] = (tag,)
        
    return _original_treeview_insert(self, parent, index, *args, **kwargs)

ttk.Treeview.insert = _patched_treeview_insert


# ============================================================
# Input helpers (kept here so every UI page can import from one place)
# ============================================================
def safe_float(value, default=0.0):
    if value is None or value == "":
        return default
    try:
        return float(value)
    except (ValueError, TypeError):
        return default


def safe_int(value, default=0):
    if value is None or value == "":
        return default
    try:
        return int(float(value))
    except (ValueError, TypeError):
        return default


# ============================================================
# Reusable Widgets
# ============================================================
class Card(ctk.CTkFrame):
    """A rounded panel for grouping content."""
    def __init__(self, parent, **kw):
        super().__init__(
            parent,
            fg_color=Theme.BG_PANEL,
            corner_radius=Theme.CARD_CORNER,
            border_width=1,
            border_color=Theme.BORDER,
            **kw,
        )


class SectionLabel(ctk.CTkLabel):
    def __init__(self, parent, text, **kw):
        super().__init__(parent, text=text, font=Theme.F_H3,
                         text_color=Theme.TEXT, anchor="w", **kw)


class MutedLabel(ctk.CTkLabel):
    def __init__(self, parent, text, **kw):
        super().__init__(parent, text=text, font=Theme.F_SMALL,
                         text_color=Theme.TEXT_MUTED, anchor="w", **kw)


class HeaderLabel(ctk.CTkLabel):
    def __init__(self, parent, text, **kw):
        super().__init__(parent, text=text, font=Theme.F_H1,
                         text_color=Theme.TEXT, anchor="w", **kw)


class BaseButton(ctk.CTkButton):
    def __init__(self, parent, text, command=None, color=None,
                 hover=None, text_color="white", width=140, **kw):
        super().__init__(
            parent,
            text=text,
            command=command,
            fg_color=color or Theme.PRIMARY,
            hover_color=hover or Theme.PRIMARY_HOVER,
            text_color=text_color,
            corner_radius=Theme.BTN_CORNER,
            height=Theme.BTN_HEIGHT,
            width=width,
            font=Theme.F_BTN,
            **kw,
        )


class PrimaryButton(BaseButton):
    def __init__(self, parent, text, command=None, **kw):
        super().__init__(parent, text, command,
                         Theme.PRIMARY, Theme.PRIMARY_HOVER, **kw)


class SecondaryButton(BaseButton):
    """Subtle outlined-style button."""
    def __init__(self, parent, text, command=None, **kw):
        super().__init__(
            parent, text, command,
            color="transparent",
            hover=Theme.PRIMARY_LIGHT,
            text_color=Theme.PRIMARY,
            border_width=2,
            border_color=Theme.PRIMARY,
            **kw,
        )


class SuccessButton(BaseButton):
    def __init__(self, parent, text, command=None, **kw):
        super().__init__(parent, text, command,
                         Theme.SUCCESS, Theme.SUCCESS_HOVER, **kw)


class DangerButton(BaseButton):
    def __init__(self, parent, text, command=None, **kw):
        super().__init__(parent, text, command,
                         Theme.DANGER, Theme.DANGER_HOVER, **kw)


class WarningButton(BaseButton):
    def __init__(self, parent, text, command=None, **kw):
        super().__init__(parent, text, command,
                         Theme.WARNING, Theme.WARNING_HOVER,
                         text_color="white", **kw)


class GhostButton(BaseButton):
    """No background, used in toolbars."""
    def __init__(self, parent, text, command=None, **kw):
        super().__init__(
            parent, text, command,
            color="transparent",
            hover=Theme.BG,
            text_color=Theme.TEXT_MUTED,
            **kw,
        )


class IconButton(ctk.CTkButton):
    """Small square button for icons."""
    def __init__(self, parent, text, command=None, color=None, **kw):
        super().__init__(
            parent,
            text=text,
            command=command,
            width=Theme.BTN_HEIGHT,
            height=Theme.BTN_HEIGHT,
            corner_radius=Theme.BTN_CORNER,
            fg_color=color or Theme.PRIMARY,
            hover_color=Theme.PRIMARY_HOVER,
            text_color="white",
            font=(Theme.FONT_FAMILY, 16),
            **kw,
        )


class StyledEntry(ctk.CTkEntry):
    def __init__(self, parent, placeholder_text="", **kw):
        super().__init__(
            parent,
            placeholder_text=placeholder_text,
            height=Theme.BTN_HEIGHT,
            corner_radius=Theme.BTN_CORNER,
            border_width=1,
            border_color=Theme.BORDER,
            fg_color=Theme.BG_PANEL,
            text_color=Theme.TEXT,
            font=Theme.F_BODY,
            **kw,
        )


class KPICard(ctk.CTkFrame):
    """
    Polished KPI card with label + big value + optional sublabel.
    """
    def __init__(self, parent, title, value="0", color=None, sublabel="", **kw):
        super().__init__(
            parent,
            fg_color=Theme.BG_PANEL,
            corner_radius=Theme.CARD_CORNER,
            border_width=1,
            border_color=Theme.BORDER,
            **kw,
        )
        accent = color or Theme.PRIMARY

        bar = ctk.CTkFrame(self, fg_color=accent, width=4, corner_radius=2)
        bar.pack(side="left", fill="y", padx=(0, 0), pady=12)

        inner = ctk.CTkFrame(self, fg_color="transparent")
        inner.pack(side="left", fill="both", expand=True, padx=18, pady=14)

        self._title = ctk.CTkLabel(
            inner, text=title, font=Theme.F_KPI_LABEL,
            text_color=Theme.TEXT_MUTED, anchor="w",
        )
        self._title.pack(anchor="w")

        self._value = ctk.CTkLabel(
            inner, text=value, font=Theme.F_KPI_VALUE,
            text_color=accent, anchor="w",
        )
        self._value.pack(anchor="w", pady=(2, 0))

        if sublabel:
            self._sub = ctk.CTkLabel(
                inner, text=sublabel, font=Theme.F_SMALL,
                text_color=Theme.TEXT_MUTED, anchor="w",
            )
            self._sub.pack(anchor="w")
        else:
            self._sub = None

    def set_value(self, value):
        self._value.configure(text=value)

    def set_sublabel(self, text):
        if self._sub is None:
            return
        self._sub.configure(text=text)


class Toolbar(ctk.CTkFrame):
    """A consistent top-of-page toolbar."""
    def __init__(self, parent, **kw):
        super().__init__(
            parent,
            fg_color=Theme.BG_PANEL,
            corner_radius=Theme.CARD_CORNER,
            border_width=1,
            border_color=Theme.BORDER,
            height=68,
            **kw,
        )
