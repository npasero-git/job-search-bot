"""Read-only checks for one saved brief and its employer description."""
import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

_LINK = re.compile(r'\[([^\]\n]+)\]\((?:<([^>\n]+)>|([^\s)]+))\)')
_HTML = re.compile(r'(?:<|&lt;)/?(?:div|span|p|ul|ol|li|br|a|h[1-6]|strong|html|body|section|table|script)(?=[\s/>]|&gt;)', re.I)


def check_pair(brief, jd, posting_url):
    """Return mechanical issues only. Supply independently verified paths and URL.

    Reads only the two local files provided. Does not fetch or open link targets.
    An empty list cannot establish completeness, employer identity or fit.
    """
    brief, jd = Path(brief), Path(jd)
    if not brief.is_file() or not jd.is_file():
        return ['Missing brief or local description']
    if jd.suffix.lower() != '.md' or brief.samefile(jd):
        return ['Use a separate Markdown description']
    issues = []
    notes = brief.read_text(encoding='utf-8')
    body = jd.read_text(encoding='utf-8')
    linked = False
    for label, angle, plain in _LINK.findall(notes):
        try:
            url = urlsplit(angle or plain)
            target = Path(unquote(url.path))
            if (url.scheme in ('', 'file') and not url.netloc and target.name == jd.name
                    and (brief.parent / target).resolve() == jd.resolve()):
                linked = True
                continue
        except (OSError, RuntimeError, ValueError):
            pass  # Malformed links cannot establish a valid local target.
        if re.fullmatch(r'full (?:JD|job description)', label.strip(), re.I):
            issues.append('Full JD label points elsewhere')
    if not linked:
        issues.append('Brief lacks a direct link to the expected Markdown file')
    if not body.strip() or body.lstrip().startswith(('{', '[{', '```json')):
        issues.append('Empty description or raw JSON')
    if _HTML.search(body):
        issues.append('Possible raw or escaped HTML')
    if not posting_url or not posting_url.startswith(('https://', 'http://')) or not re.search(
            r'(?<![\w/])' + re.escape(posting_url) + r'(?=$|[\s)>])', body):
        issues.append('Expected employer posting URL missing or different')
    return issues
