"""Translate only text, never let a provider return trusted HTML."""
import html
import re
from html.parser import HTMLParser

import bleach
from bleach.css_sanitizer import CSSSanitizer

from .providers import TranslationError

TAGS = [
    "p", "div", "span", "br", "hr", "h1", "h2", "h3", "h4", "h5", "h6",
    "strong", "b", "i", "em", "u", "s", "strike", "sub", "sup", "blockquote",
    "ul", "ol", "li", "a", "img", "figure", "figcaption", "pre", "code",
    "table", "thead", "tbody", "tfoot", "tr", "td", "th", "caption",
]
ATTRIBUTES = {
    "*": ["class", "style", "dir", "lang", "title"],
    "a": ["href", "title"],
    "img": ["src", "alt", "width", "height"],
    "td": ["colspan", "rowspan"],
    "th": ["colspan", "rowspan", "scope"],
    "ol": ["start"],
}
CSS = CSSSanitizer(allowed_css_properties=[
    "color", "background-color", "font-size", "font-family", "font-weight",
    "font-style", "text-decoration", "text-align", "line-height", "vertical-align",
    "width", "height", "max-width", "margin-left", "margin-right",
])


def sanitize(value):
    return bleach.clean(value, tags=TAGS, attributes=ATTRIBUTES,
                        protocols=["http", "https", "mailto"], strip=True, css_sanitizer=CSS)


class TextSegments(HTMLParser):
    def __init__(self, source):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.segments = []
        self.feed(sanitize(source))
        self.close()

    def handle_starttag(self, tag, attrs):
        self.parts.append(self.get_starttag_text())

    def handle_startendtag(self, tag, attrs):
        self.parts.append(self.get_starttag_text())

    def handle_endtag(self, tag):
        self.parts.append(f"</{tag}>")

    def handle_data(self, data):
        self._add_text(data)

    def handle_entityref(self, name):
        # Preserve the literal entity, not markup or model instructions.
        self.parts.append(f"&{name};")

    def handle_charref(self, name):
        self.parts.append(f"&#{name};")

    def _add_text(self, data):
        match = re.fullmatch(r"(\s*)(.*?)(\s*)", data, re.DOTALL)
        prefix, text, suffix = match.groups()
        if not text:
            self.parts.append(data)
            return
        self.parts.append((prefix, len(self.segments), suffix))
        self.segments.append(text)

    def render(self, translated):
        if len(translated) != len(self.segments):
            raise TranslationError("Translation segment count mismatch.")
        return sanitize("".join(
            part if isinstance(part, str) else part[0] + html.escape(translated[part[1]]) + part[2]
            for part in self.parts
        ))
