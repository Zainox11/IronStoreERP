"""
Backwards-compatible Styles object that maps to the new Theme.
Any UI module that did `from ui.styles import Styles` keeps working.
"""
from ui.components import Theme


class Styles:
    # Fonts
    FONT_HEADING = Theme.F_DISPLAY
    FONT_SUBHEADING = Theme.F_H2
    FONT_NORMAL = Theme.F_BODY
    FONT_BOLD = Theme.F_BODY_BOLD
    FONT_SMALL = Theme.F_SMALL

    # Colors
    COLOR_PRIMARY = Theme.PRIMARY
    COLOR_SUCCESS = Theme.SUCCESS
    COLOR_DANGER = Theme.DANGER
    COLOR_WARNING = Theme.WARNING

    COLOR_WHITE = "#FFFFFF"
    COLOR_GRAY = Theme.BG
    COLOR_TEXT_DARK = Theme.TEXT

    # Dimensions
    BUTTON_HEIGHT = Theme.BTN_HEIGHT
    ROW_PADDING = Theme.PAD
