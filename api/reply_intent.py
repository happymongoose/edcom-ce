"""Conservative opt-out recognition in new human reply text; no body persistence."""
import re
import unicodedata
from email import policy
from email.parser import BytesParser
from html.parser import HTMLParser

LIMIT = 256 * 1024
REQUESTS = [
    ('unsubscribe', r'unsubscribe(?: me)?(?: from (?:your |the )?(?:mailing list|email list|emails))?'),
    ('opt out', r'(?:i (?:want|would like) to )?opt[ -]?out'),
    ('remove from mailing list', r'(?:remove me from|take me off) (?:your |the )?(?:mailing|email) list'),
    ('remove email address', r'remove my email address'),
    ('stop emailing', r'stop (?:emailing me|sending me emails)'),
    ('do not email', r"(?:don't|do not) (?:email|contact) me again"),
    ('no more emails', r'no more emails'),
    ('do not want emails', r"i (?:don't|do not) want (?:any )?more emails"),
    ('no longer wish to receive emails', r'i no longer wish to receive (?:your )?emails'),
    ('cancel email subscription', r'cancel my email subscription'),
]
COURTESY = r'(?:(?:please|kindly|can you|could you|would you)(?: please)? )?'
TAIL = r'(?: (?:please|thanks|thank you|now))*'
PATTERNS = [(name, re.compile('^' + COURTESY + phrase + TAIL + '$')) for name, phrase in REQUESTS]
DENIAL = re.compile(r"\b(?:don't|do not|never|not to)\s+(?:please\s+)?(?:unsubscribe|opt[ -]?out|remove)|\bkeep me (?:subscribed|on)|\baccidentally unsubscribed")
AMBIGUOUS = re.compile(r'\b(?:unsubscribe|opt[ -]?out|delete my details)\b|^(?:stop|remove me|not interested|no thanks|leave me alone|cancel)$')
QUOTE = re.compile(r'^(?:on .{1,1000}wrote:|[-_ ]*(?:original|forwarded) message[-_ :]*|from:\s|sent:\s|begin forwarded message:)', re.I)
SIGNATURE = re.compile(r'^(?:--\s*|sent from my .+|get outlook for .+|(?:best |kind |warm )?regards[,!]?|thanks[,!]?|thank you[,!]?|cheers[,!]?)$', re.I)


class NewHTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.output = []
        self.quoted_tail = False
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        marker = ' '.join((attrs.get('class', ''), attrs.get('id', ''))).lower()
        if any(value in marker for value in ('gmail_quote', 'yahoo_quoted', 'moz-cite-prefix', 'divrplyfwdmsg')): self.quoted_tail = True
        hidden = self.quoted_tail or tag in ('script', 'style', 'head', 'blockquote') or any(value in marker for value in (
            'gmail_quote', 'gmail_signature', 'yahoo_quoted', 'moz-cite-prefix', 'moz-signature', 'divrplyfwdmsg', 'outlooksignature'))
        hidden = hidden or bool(re.search(r'display\s*:\s*none|visibility\s*:\s*hidden', attrs.get('style', ''), re.I))
        blocked = hidden or any(item[1] for item in self.stack)
        if tag in ('p', 'div', 'br', 'li', 'tr', 'hr') and not blocked: self.output.append('\n')
        if tag not in ('br', 'hr', 'img', 'meta', 'link', 'input', 'wbr', 'source'):
            if len(self.stack)>=256:raise ValueError('html_nesting')
            self.stack.append((tag, blocked))
        if tag == 'hr': self.output.append('\n--- Original message\n')
    def handle_endtag(self, tag):
        for index in range(len(self.stack)-1, -1, -1):
            if self.stack[index][0] == tag:
                self.stack = self.stack[:index]
                break
        if tag in ('p', 'div', 'li', 'tr'): self.output.append('\n')
    def handle_data(self, data):
        if not any(item[1] for item in self.stack): self.output.append(data)


def new_text(value):
    lines = []
    for raw in value.replace('\r\n', '\n').replace('\r', '\n').split('\n'):
        line = raw.strip()
        if QUOTE.match(line): break
        if line.startswith('>'): continue
        if SIGNATURE.fullmatch(line) and (lines or line.startswith('--') or re.match(r'(?:sent from|get outlook)', line, re.I)): break
        if not lines and re.fullmatch(r'(?:hi|hello|dear|good morning|good afternoon)(?: [\w -]{1,60})?[,!]?', line, re.I): continue
        if line: lines.append(line)
    return '\n'.join(lines)


def classify_text(value):
    normal = unicodedata.normalize('NFKC', new_text(value)).lower().replace('’', "'").replace('‘', "'")
    normal = normal.replace('‑', '-').replace('–', '-').replace('—', '-')
    normal = re.sub(r'\be[- ]mail(s|ing)?\b', r'email\1', normal)
    if DENIAL.search(normal): return {'reply_intent': 'review', 'review_reason': 'negated_or_conflicting_request'}
    clauses = [re.sub(r'\s+', ' ', part).strip(' \t-:') for part in re.split(r'[\n.!;,]+', normal)]
    matches = [name for part in clauses for name, pattern in PATTERNS if pattern.fullmatch(part)]
    if matches: return {'reply_intent': 'unsubscribe', 'opt_out_request': matches[0]}
    if any(AMBIGUOUS.search(part) for part in clauses): return {'reply_intent': 'review', 'review_reason': 'ambiguous_request'}
    return {'reply_intent': 'ordinary'}


def classify(raw):
    try:
        msg = BytesParser(policy=policy.default).parsebytes(raw)
        results = []
        for kind in ('plain', 'html'):
            part = msg.get_body(preferencelist=(kind,))
            if part is None: continue
            if len(part.get_payload(decode=True) or b'') > LIMIT: return {'reply_intent': 'review', 'review_reason': 'body_too_large'}
            content = part.get_content()
            if not isinstance(content, str): continue
            if kind == 'html':
                parser = NewHTML(); parser.feed(content); content = ''.join(parser.output)
            if new_text(content).strip(): results.append(classify_text(content))
        if not results: return {'reply_intent': 'ordinary'}
        if any(item['reply_intent'] == 'unsubscribe' for item in results) and any(item['reply_intent'] != 'unsubscribe' for item in results):
            return {'reply_intent': 'review', 'review_reason': 'conflicting_mime_alternatives'}
        return next((item for item in results if item['reply_intent'] != 'ordinary'), results[0])
    except (ValueError, LookupError, UnicodeError, RecursionError):
        return {'reply_intent': 'review', 'review_reason': 'body_unreadable'}
