"""Word-wrapping for the pixel font."""

from .. import fonts

LINE_H = fonts.HEIGHT + 2


def wrap(text: str, width: int, scale: int = 1) -> list[str]:
    """Word-wrap to the pixel width; words longer than a line are split."""
    width //= scale
    lines: list[str] = []
    for paragraph in text.splitlines() or [""]:
        line = ""
        for word in paragraph.split():
            while fonts.text_width(word) > width:  # hard-break long words
                cut = len(word)
                while cut > 1 and fonts.text_width(word[:cut]) > width:
                    cut -= 1
                if line:
                    lines.append(line)
                    line = ""
                lines.append(word[:cut])
                word = word[cut:]
            candidate = f"{line} {word}" if line else word
            if fonts.text_width(candidate) <= width:
                line = candidate
            else:
                lines.append(line)
                line = word
        lines.append(line)
    return lines
