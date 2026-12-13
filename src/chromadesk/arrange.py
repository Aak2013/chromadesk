# a lot of imports
from chromadesk.icons import extract_icons
from chromadesk.color import colors_for

icons = extract_icons()
colors = colors_for(icons)


def arrange():
    # Exclude uncolored
    uncolored = [p for p, (_, c, h) in colors.items() if h < 0]
    colored = [p for p, (_, c, h) in colors.items() if h >= 0]
    