"""Match Chromium's observed system fonts for the synthetic Viewer controls."""

# CT-221: only the family label can carry the Fontations backend suffix.
POSTSCRIPT_NAMES = {
    ('Liberation Sans', False): 'LiberationSans',
    ('Liberation Sans', True): 'LiberationSans-Bold',
    ('Noto Sans CJK JP', False): 'NotoSansCJKjp-Regular',
    ('Noto Sans CJK JP', True): 'NotoSansCJKjp-Bold',
    ('Noto Color Emoji', False): 'NotoColorEmoji',
}


def matches_fonts(fonts, expected, *, bold):
    """Check each expected family once. A count of None requires positive usage."""
    if not fonts or len(fonts) != len(expected):
        return False
    remaining = dict(expected)
    for font in fonts:
        label = font.get('familyName')
        count = font.get('glyphCount')
        if (not isinstance(label, str) or type(count) is not int or count <= 0
                or font.get('isCustomFont') is not False):
            return False
        family = label.removesuffix(' (Fontations)')
        name = POSTSCRIPT_NAMES.get((family, bold))
        if family not in remaining or not name or font.get('postScriptName') != name:
            return False
        wanted = remaining.pop(family)
        if wanted is not None and count != wanted:
            return False
    return True
