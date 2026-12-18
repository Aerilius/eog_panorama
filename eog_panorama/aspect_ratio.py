UNTAGGED_PANORAMA_RATIO_TOLERANCE = 0.05


def is_untagged_panorama_ratio(width, height):
    """Return whether positive image dimensions are within 5% of a 2:1 ratio."""
    if width <= 0 or height <= 0:
        return False
    return abs(width - 2 * height) / (2 * height) <= UNTAGGED_PANORAMA_RATIO_TOLERANCE
