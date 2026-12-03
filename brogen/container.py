"""The campaign file envelope.

.bfc (unpublished): CampaignHeader XML, then the LZF-compressed Campaign XML. There is no separator:
     the game looks for the first 0x1f byte, which is the first LZF control byte.
.bfg (published):   CampaignHeader XML, a 0x1f separator, then DES-CBC(LZF(Campaign XML)). The DES key
     is the first 8 characters of the md5 stored in the header.
"""
import hashlib
import re
from xml.sax.saxutils import escape

from . import des, lzf

SEPARATOR = 0x1F
DES_IV = bytes.fromhex('0502b103011c0d45')
_XML_DECL = '<?xml version="1.0" encoding="utf-8"?>'
_NS = 'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns:xsd="http://www.w3.org/2001/XMLSchema"'
_CONTROL = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f]')


def clean_text(s):
    """Drop control characters. A 0x1f in the header would be mistaken for the end of the header."""
    return _CONTROL.sub('', s or '')


def header_xml(name, author, description, length, md5=None, game_mode='Campaign',
               brotality_scoreboard=False, time_scoreboard=False):
    def text(tag, value):
        value = clean_text(value)
        return '  <%s>%s</%s>' % (tag, escape(value), tag) if value else '  <%s />' % tag

    lines = [_XML_DECL, '<CampaignHeader %s>' % _NS, text('name', name), text('author', author),
             text('description', description), '  <length>%d</length>' % length]
    if md5:
        lines.append('  <md5>%s</md5>' % md5)
    lines += ['  <hasBrotalityScoreboard>%s</hasBrotalityScoreboard>' % str(bool(brotality_scoreboard)).lower(),
              '  <hasTimeScoreBoard>%s</hasTimeScoreBoard>' % str(bool(time_scoreboard)).lower(),
              '  <gameMode>%s</gameMode>' % game_mode, '</CampaignHeader>']
    return '\r\n'.join(lines)


def _tag(xml, name):
    m = re.search(r'<%s>(.*?)</%s>' % (name, name), xml, re.S)
    if not m:
        return ''
    s = m.group(1)
    for a, b in (('&lt;', '<'), ('&gt;', '>'), ('&quot;', '"'), ('&apos;', "'"), ('&amp;', '&')):
        s = s.replace(a, b)
    return s


def compute_md5(header, body):
    """FileIO.ComputeMD5, quirk included.

    The game means to hash body + utf8(author + name + length + description), but copies the text to
    offset len(text) instead of len(body): the text overwrites body[len(text):2 * len(text)] and the
    last len(text) bytes of the buffer stay zero. Published files only verify with this layout.
    """
    text = (_tag(header, 'author') + _tag(header, 'name') + _tag(header, 'length')
            + _tag(header, 'description')).encode('utf-8')
    buf = bytearray(len(body) + len(text))
    buf[:len(body)] = body
    buf[len(text):2 * len(text)] = text
    return hashlib.md5(bytes(buf)).hexdigest()


def pack_bfc(header, campaign_xml):
    """Build the bytes of an unpublished campaign file from header XML and Campaign XML."""
    head = header.encode('utf-8')
    if SEPARATOR in head:
        raise ValueError('the campaign header must not contain the byte 0x1f')
    body = lzf.compress(campaign_xml)
    if not body or body[0] != SEPARATOR:
        raise ValueError('compressed campaign must start with 0x1f; the campaign XML is too short')
    return head + body


def unpack(raw, published):
    """Split a campaign file into (header XML, Campaign XML bytes, md5 verdict or None)."""
    sep = raw.index(bytes([SEPARATOR]))
    header = raw[:sep].decode('utf-8-sig')
    verdict = None
    if published:
        md5 = _tag(header, 'md5')
        body = des.cbc_decrypt(raw[sep + 1:], md5[:8].encode('ascii'), DES_IV)
        verdict = compute_md5(header, body) == md5
    else:
        body = raw[sep:]
    return header, lzf.decompress(body), verdict


def read_file(path):
    with open(path, 'rb') as f:
        raw = f.read()
    return unpack(raw, published=not str(path).lower().endswith('.bfc'))
