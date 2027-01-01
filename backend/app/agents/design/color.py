"""Colour arithmetic: WCAG contrast, transparency and how different two colours look."""

import re

_HEX = re.compile(r"^#?([0-9a-f]{3,4}|[0-9a-f]{6}|[0-9a-f]{8})$", re.I)
_RGB = re.compile(r"^rgba?\(\s*([\d.]+)[\s,]+([\d.]+)[\s,]+([\d.]+)(?:[\s,/]+[\d.]+%?)?\s*\)$", re.I)


def to_hex(red: float, green: float, blue: float) -> str:
    """From channels between 0 and 1."""
    return "#" + "".join(f"{round(min(max(c, 0), 1) * 255):02x}" for c in (red, green, blue))


def parse(value: str) -> str | None:
    """`#abc`, `#aabbcc`, `#aabbccdd` or `rgb(...)` as `#aabbcc`. Transparency is dropped."""
    value = value.strip()
    if match := _HEX.match(value):
        digits = match[1].lower()
        if len(digits) < 6:
            digits = "".join(d * 2 for d in digits)
        return "#" + digits[:6]
    if match := _RGB.match(value):
        return to_hex(*(float(c) / 255 for c in match.groups()))
    return None


def _channels(color: str) -> tuple[float, float, float]:
    return tuple(int(color[i : i + 2], 16) / 255 for i in (1, 3, 5))  # type: ignore[return-value]


def _linear(channel: float) -> float:
    return channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4


def contrast(first: str, second: str) -> float:
    """The WCAG 2.2 contrast ratio, from 1 to 21."""

    def luminance(color: str) -> float:
        red, green, blue = (_linear(c) for c in _channels(color))
        return 0.2126 * red + 0.7152 * green + 0.0722 * blue

    light, dark = sorted((luminance(first), luminance(second)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def blend(top: str, alpha: float, bottom: str) -> str:
    return to_hex(
        *(t * alpha + b * (1 - alpha) for t, b in zip(_channels(top), _channels(bottom), strict=True))
    )


def difference(first: str, second: str) -> float:
    """Distance in OKLab times 100. Below about 2, most people see the same colour."""

    def oklab(color: str) -> tuple[float, float, float]:
        r, g, b = (_linear(c) for c in _channels(color))
        long = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
        medium = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
        short = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
        return (
            0.2104542553 * long + 0.7936177850 * medium - 0.0040720468 * short,
            1.9779984951 * long - 2.4285922050 * medium + 0.4505937099 * short,
            0.0259040371 * long + 0.7827717662 * medium - 0.8086757660 * short,
        )

    return 100 * sum((a - b) ** 2 for a, b in zip(oklab(first), oklab(second), strict=True)) ** 0.5
