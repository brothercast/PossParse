# sanitize.py
"""
Allowlist HTML sanitizer for content that is rendered unescaped.

COS content, charters and AI coaching messages are stored as HTML fragments
(they carry <ce>/<sys> tags and rendered pills), so they cannot simply be
escaped. Everything that reaches a `|safe` filter or `innerHTML` goes through
`sanitize_html` first: unknown tags are unwrapped, dangerous ones are removed
with their contents, and only a short list of attributes survives.
"""
import json
import re
from bs4 import BeautifulSoup, Comment, Doctype, ProcessingInstruction, CData, Declaration

# Tags removed together with everything inside them.
_DROP_WITH_CONTENT = {
    'script', 'style', 'iframe', 'object', 'embed', 'template', 'noscript',
    'svg', 'math', 'link', 'meta', 'base', 'form', 'input', 'button',
    'textarea', 'select', 'frame', 'frameset', 'applet', 'audio', 'video',
    'source', 'title', 'head',
}

# Tags kept, with the attributes each may carry.
_ALLOWED = {
    'p': set(), 'br': set(), 'strong': set(), 'b': set(), 'em': set(),
    'u': set(), 'ul': set(), 'ol': set(), 'li': set(), 'h3': set(),
    'h4': set(), 'h5': set(), 'blockquote': set(), 'code': set(),
    'i': {'class'},
    'span': {'class', 'title', 'style', 'data-ce-id', 'data-ce-type', 'data-type'},
    'ce': {'type', 'id'},
    'sys': {'type'},
}

_CLASS_RE = re.compile(r'^[A-Za-z0-9_\- ]{1,200}$')
_TOKEN_RE = re.compile(r'^[A-Za-z0-9_\- ]{1,80}$')
# Only CSS custom properties holding a hex colour, e.g. "--node-color: #ff7043;"
_STYLE_RE = re.compile(r'^(\s*--[a-z\-]{1,40}\s*:\s*#[0-9a-fA-F]{3,8}\s*;?)+\s*$')

_ATTR_CHECKS = {
    'class': _CLASS_RE,
    'style': _STYLE_RE,
    'type': _TOKEN_RE,
    'id': _TOKEN_RE,
    'data-ce-id': _TOKEN_RE,
    'data-ce-type': _TOKEN_RE,
    'data-type': _TOKEN_RE,
}


def sanitize_html(content) -> str:
    """Returns `content` with only allowlisted tags and attributes."""
    if content is None:
        return ""
    soup = BeautifulSoup(str(content), 'html.parser')

    for node in soup.find_all(string=lambda s: isinstance(
            s, (Comment, Doctype, ProcessingInstruction, CData, Declaration))):
        node.extract()

    for tag in soup.find_all(True):
        if tag.decomposed:
            continue
        name = (tag.name or '').lower()
        if name in _DROP_WITH_CONTENT:
            tag.decompose()
            continue
        if name not in _ALLOWED:
            tag.unwrap()
            continue

        allowed_attrs = _ALLOWED[name]
        for attr in list(tag.attrs):
            value = tag.attrs[attr]
            if isinstance(value, list):
                value = ' '.join(value)
            key = attr.lower()
            if key not in allowed_attrs:
                del tag.attrs[attr]
                continue
            check = _ATTR_CHECKS.get(key)
            if check is not None and not check.match(str(value)):
                del tag.attrs[attr]
            elif key == 'title' and len(str(value)) > 200:
                tag.attrs[attr] = str(value)[:200]

    return str(soup)


def html_to_text(content) -> str:
    """Plain text of an HTML fragment (for prompts and logs)."""
    if not content:
        return ""
    return BeautifulSoup(str(content), 'html.parser').get_text(separator=' ', strip=True)


def js_string(value) -> str:
    """
    A JavaScript string literal for use inside an HTML attribute such as
    onclick. json.dumps handles quotes and backslashes; '<' and '>' are
    escaped so the literal can never close a tag or script block.
    BeautifulSoup escapes the surrounding double quotes when it serializes.
    """
    return json.dumps(str(value)).replace('<', '\\u003c').replace('>', '\\u003e')


_PDF_URL_ATTRS = ('src', 'href', 'data', 'action', 'poster', 'background', 'xlink:href')


def sanitize_for_pdf(html: str, allowed_url_prefixes=()) -> str:
    """
    Prepares client-supplied HTML for wkhtmltopdf: no scripts, frames or
    embedded objects, no event handlers, and URLs only to our own static
    files (or inline data: images).
    """
    soup = BeautifulSoup(str(html or ''), 'html.parser')
    for tag in soup.find_all(['script', 'iframe', 'frame', 'frameset', 'object',
                              'embed', 'link', 'meta', 'base', 'form', 'applet']):
        tag.decompose()
    for tag in soup.find_all(True):
        if tag.decomposed:
            continue
        for attr in list(tag.attrs):
            key = attr.lower()
            value = tag.attrs[attr]
            if isinstance(value, list):
                value = ' '.join(value)
            value = str(value).strip()
            if key.startswith('on'):
                del tag.attrs[attr]
            elif key in _PDF_URL_ATTRS:
                ok = value.startswith('data:image/') or value.startswith('#') or any(
                    value.startswith(p) for p in allowed_url_prefixes if p)
                if not ok:
                    del tag.attrs[attr]
            elif key == 'style' and re.search(r'url\s*\(|expression\s*\(|@import', value, re.I):
                del tag.attrs[attr]
    for style in soup.find_all('style'):
        if style.string and re.search(r'url\s*\(|@import', style.string, re.I):
            style.decompose()
    return str(soup)
