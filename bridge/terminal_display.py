"""Shared text presentation for pane snapshots and recorded tool details."""
import re
import unicodedata


SECRET_KEYS = frozenset({
    'authorization', 'cookie', 'setcookie', 'token', 'registrationtoken', 'accesstoken',
    'refreshtoken', 'apitoken', 'apikey', 'password', 'clientsecret',
})
_KEY = r'authorization|(?:set[-_ ]?)?cookie|(?:registration|access|refresh|api)[-_ ]?token|token|api[-_ ]?key|password|client[-_ ]?secret'
_HEADER = re.compile(r'(?im)^([ \t]*(?:[+-][ \t]*)?(?:authorization|cookie|set-cookie)[ \t]*:[ \t]*)[^\r\n]+')
_VALUE = re.compile(
    rf'''(?i)(?<![\w-])(["']?(?:{_KEY})["']?[ \t]*[:=][ \t]*)'''
    r'''(\[redacted\]|"(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*'|[^\s,;}\]]+)'''
)
_FLAG = re.compile(rf'''(?i)(--(?:{_KEY})[ \t]+)("[^"\n]*"|'[^'\n]*'|[^\s]+)''')
_BEARER = re.compile(r'(?i)(\bbearer[ \t]+)[A-Za-z0-9._~+/=-]+')


def clean_terminal_text(text):
    # Remove complete and unterminated control sequences before looking for
    # credentials. Formatting inside a token must not hide it from masking.
    text = re.sub(r'(?:\x1b\]|\x9d).*?(?:\x07|\x1b\\|\x9c|$)', '', text, flags=re.S)
    text = re.sub(r'(?:\x1b[P^_]|[\x90\x98\x9e\x9f]).*?(?:\x1b\\|\x9c|$)', '', text, flags=re.S)
    text = re.sub(r'(?:\x1b\[|\x9b)[0-?]*[ -/]*(?:[@-~]|$)', '', text)
    text = re.sub(r'\x1b[ -/]*[0-~]?', '', text)
    return ''.join(c for c in text if c in '\n\t' or unicodedata.category(c) not in {'Cc','Cf','Cs','Zl','Zp'})


def mask_terminal_text(text):
    text = _HEADER.sub(r'\1[redacted]', text)
    # Run the bearer rule before the key rule, so "Authorization: Bearer xyz"
    # cannot leave the credential behind after replacing the scheme.
    text = _BEARER.sub(r'\1[redacted]', text)
    def replace(match):
        value = match[2]
        quote = value[0] if value[0] in ('"', "'") and value[-1] == value[0] else ''
        return match[1] + quote + '[redacted]' + quote
    return _FLAG.sub(replace, _VALUE.sub(replace, text))


def terminal_display(text):
    return mask_terminal_text(clean_terminal_text(text))
