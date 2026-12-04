"""Word-wrapping for the pixel fonts."""

from .. import fonts


def wrap(text: str, width: int, font: fonts.Font | None = None) -> list[str]:
    """Word-wrap to the pixel width; words longer than a line are split."""
    f = font or fonts.get(1)
    w = lambda s: fonts.text_width(s, font=f)
    lines: list[str] = []
    for paragraph in text.splitlines() or [""]:
        line = ""
        for word in paragraph.split():
            while w(word) > width:  # hard-break long words
                cut = len(word)
                while cut > 1 and w(word[:cut]) > width:
                    cut -= 1
                if line:
                    lines.append(line)
                    line = ""
                lines.append(word[:cut])
                word = word[cut:]
            candidate = f"{line} {word}" if line else word
            if w(candidate) <= width:
                line = candidate
            else:
                lines.append(line)
                line = word
        lines.append(line)
    return lines
