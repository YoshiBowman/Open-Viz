"""The sheets of launcher/pdf.py as SVG: the same drawing calls, for a page in a browser to show a
sheet as it will be printed and to pick things on it.

`Document` and `Page` take what pdf.Document and pdf.Page take, in points from the lower left
corner. What is drawn between `Page.mark(name)` and `Page.unmark()` becomes a group that carries that
name, which is how a page finds the fixture that was clicked. Pictures are left as names ("Im1"),
since a page's own rules say where pictures may come from: `Document.pictures` has them as PNG or JPEG.

Standard library only.
"""

import math
import struct
import time
import zlib
from xml.sax.saxutils import escape, quoteattr

import pdf

FACES = {"regular": "", "bold": ' font-weight="700"', "italic": ' font-style="italic"'}


def _number(value):
    return f"{value:.2f}".rstrip("0").rstrip(".") if math.isfinite(value) else "0"


def _shade(shade):
    parts = (shade,) * 3 if isinstance(shade, (int, float)) else shade
    return "#" + "".join(f"{round(min(max(part, 0.0), 1.0) * 255):02x}" for part in parts)


def png(width, height, data, channels, clear=None):
    """A PNG of 8-bit grey (1) or RGB (3) pixels, rows from the top; `clear`: a grey that is see-through."""
    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
    row = width * channels
    raw = b"".join(b"\0" + data[at:at + row] for at in range(0, row * height, row))
    see_through = chunk(b"tRNS", struct.pack(">H", clear)) if clear is not None and channels == 1 else b""
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 0 if channels == 1 else 2, 0, 0, 0)) + see_through + chunk(b"IDAT", zlib.compress(raw, 4)) + chunk(b"IEND", b"")


class Page:
    def __init__(self, width, height):
        self.width, self.height = width, height
        self._out = []
        self._clips = 0      # clip paths made so far, for their names
        self._open = 0

    def _path(self, d, stroke, fill, width, dash):
        if stroke is None and fill is None:
            return
        said = f'<path d="{d}" fill="{_shade(fill) if fill is not None else "none"}"'
        if stroke is not None:
            said += f' stroke="{_shade(stroke)}" stroke-width="{_number(width)}"'
            if dash:
                said += f' stroke-dasharray="{" ".join(_number(part) for part in dash)}"'
        self._out.append(said + "/>")

    def _at(self, x, y):
        return f"{_number(x)} {_number(self.height - y)}"

    def line(self, x1, y1, x2, y2, stroke=0.0, width=0.5, dash=None):
        self._path(f"M{self._at(x1, y1)}L{self._at(x2, y2)}", stroke, None, width, dash)

    def lines(self, ends, stroke=0.0, width=0.5):
        d = "".join(f"M{self._at(ends[k], ends[k + 1])}L{self._at(ends[k + 2], ends[k + 3])}" for k in range(0, len(ends) - 3, 4))
        if d:
            self._path(d, stroke, None, width, None)

    def polygon(self, points, stroke=0.0, fill=None, width=0.5, dash=None, closed=True):
        points = list(points)
        if len(points) >= 2:
            self._path("M" + "L".join(self._at(*point) for point in points) + ("Z" if closed else ""), stroke, fill if closed else None, width, dash)

    def rect(self, x, y, width, height, stroke=0.0, fill=None, line=0.5, dash=None):
        self.polygon([(x, y), (x + width, y), (x + width, y + height), (x, y + height)], stroke, fill, line, dash)

    def circle(self, x, y, radius, stroke=0.0, fill=None, width=0.5, dash=None):
        r = _number(radius)
        self._path(f"M{self._at(x - radius, y)}a{r} {r} 0 1 0 {_number(2 * radius)} 0a{r} {r} 0 1 0 {_number(-2 * radius)} 0Z", stroke, fill, width, dash)

    def text(self, x, y, text, size=8.0, font="regular", align="left", shade=0.0, angle=0.0, halo=0.0, only_halo=False):
        words = pdf.encode(text).decode("cp1252", "replace")
        if not words.strip():
            return
        wide = pdf.text_width(text, size, font)
        shift = 0.0 if align == "left" else wide * (0.5 if align == "center" else 1.0)
        c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        x, y = x - shift * c, y - shift * s
        turned = f' transform="rotate({_number(-angle)} {self._at(x, y)})"' if angle else ""
        place = f'<text x="{_number(x)}" y="{_number(self.height - y)}" font-size="{_number(size)}"{FACES[font]} textLength="{_number(max(wide, 0.01))}" lengthAdjust="spacingAndGlyphs"{turned}'
        if halo > 0.0:
            self._out.append(f'{place} fill="none" stroke="#ffffff" stroke-width="{_number(halo * 2)}" stroke-linejoin="round" aria-hidden="true">{escape(words)}</text>')
        if not only_halo:
            self._out.append(f'{place} fill="{_shade(shade)}">{escape(words)}</text>')

    def image(self, x, y, width, height, picture):
        self._out.append(f'<image x="{_number(x)}" y="{_number(self.height - y - height)}" width="{_number(width)}" height="{_number(height)}" preserveAspectRatio="none" data-picture={quoteattr(picture)}/>')

    def clip(self, x, y, width, height):
        self._clips += 1
        name = f"clip{self._clips}"
        self._out.append(f'<clipPath id="{name}"><rect x="{_number(x)}" y="{_number(self.height - y - height)}" width="{_number(width)}" height="{_number(height)}"/></clipPath><g clip-path="url(#{name})">')
        self._open += 1

    def unclip(self):
        if self._open:
            self._out.append("</g>")
            self._open -= 1

    def mark(self, name, kind="fixture"):
        """Until `unmark`, what is drawn belongs to `name`."""
        self._out.append(f"<g class={quoteattr(kind)} data-id={quoteattr(str(name))}>")

    def unmark(self):
        self._out.append("</g>")

    def markup(self):
        return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {_number(self.width)} {_number(self.height)}" font-family="Helvetica, Arial, sans-serif">'
                f'<rect width="{_number(self.width)}" height="{_number(self.height)}" fill="#ffffff"/>' + "".join(self._out) + "</g>" * self._open + "</svg>")


class Document:
    def __init__(self, title="", author="", created=None):
        self.title = title
        self.author = author
        self.created = time.localtime() if created is None else created
        self.pages = []
        self.pictures = {}    # name: (what it is, its file's bytes)

    def _keep(self, kind, data):
        name = f"Im{len(self.pictures) + 1}"
        self.pictures[name] = (kind, data)
        return name

    def image(self, width, height, rgb):
        if width <= 0 or height <= 0 or len(rgb) != width * height * 3:
            raise ValueError("a picture's pixels do not match its size")
        return self._keep("image/png", png(width, height, bytes(rgb), 3))

    def grey(self, width, height, levels):
        if width <= 0 or height <= 0 or len(levels) != width * height:
            raise ValueError("a picture's pixels do not match its size")
        return self._keep("image/png", png(width, height, bytes(levels), 1, clear=255))

    def jpeg(self, data):
        size = pdf.jpeg_size(data)
        return (self._keep("image/jpeg", bytes(data)), size[0], size[1]) if size else None

    def page(self, width, height):
        self.pages.append(Page(width, height))
        return self.pages[-1]
