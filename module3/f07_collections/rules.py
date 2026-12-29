"""F07 rules: the groups of late payments."""


GROUPS = ["30+ days late", "8 to 29 days late", "1 to 7 days late", "Due today", "Upcoming"]


def group_for(late):
    if late >= 30: return GROUPS[0]
    if late >= 8: return GROUPS[1]
    if late >= 1: return GROUPS[2]
    return GROUPS[3] if late == 0 else GROUPS[4]
