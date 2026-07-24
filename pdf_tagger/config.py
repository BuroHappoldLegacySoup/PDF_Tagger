"""Application constants."""

DEFAULT_SCALE = 200

# Call-out FreeText body size (PDF points).
DEFAULT_CALLOUT_FONT_SIZE = 6.0
MIN_CALLOUT_FONT_SIZE = 3.0

# Compass code used when UI picks "top". See ``UI_CALLOUT_LOCATION_TO_DIRECTION``.
DEFAULT_CALLOUT_DIRECTION = "N"

UI_CALLOUT_LOCATION_OPTIONS: tuple[str, ...] = (
    "top",
    "bottom",
    "right",
    "left",
    "bottom right",
    "bottom left",
    "top right",
    "top left",
)

# Dropdown labels → internal compass codes (N, NE, E, SE, S, SW, W, NW).
UI_CALLOUT_LOCATION_TO_DIRECTION: dict[str, str] = {
    "top": "N",
    "bottom": "S",
    "right": "E",
    "left": "W",
    "bottom right": "SE",
    "bottom left": "SW",
    "top right": "NE",
    "top left": "NW",
}

# Minimum distance from the page edge the callout sits next to (PDF points: 1 cm).
CALLOUT_PAGE_EDGE_INSET_CM = 1.5

# Gap from the hatch rectangle to the callout anchor (center), in document cm.
CALLOUT_HATCH_OFFSET_HORIZONTAL_CM = 0.75
CALLOUT_HATCH_OFFSET_VERTICAL_CM = 0.75

# Outward offset from hatch edges: dXX/YY Text Boxes are only considered if their
# center lies inside this region (bounds of the conceptual offset curve; not drawn).
D_SLASH_TEXT_BOX_SEARCH_OFFSET_CM = 1.0

# Shear reinforcement defaults (GUI and tagging).
DEFAULT_SHEAR_DIAMETER_MM = 12
DEFAULT_SHEAR_X_SPACING_CM = 30.0
DEFAULT_SHEAR_Y_SPACING_CM = 30.0

ANNOTATION_MODE_REGULAR = "regular"
ANNOTATION_MODE_SHEAR = "shear"
