"""Reading and writing campaign files in the game's Levels folder."""
import os
import re

from . import container, des, lzf
from .level import Campaign

AUTHOR = 'brogen'
EXTENSIONS = ('.bfg', '.bfc')


def campaign_bytes(campaign, published=True):
    """Serialize a campaign to the bytes of a .bfg (published form) or .bfc (unpublished form) file.

    Both forms show up in the game's custom campaign list. The published form is the default because
    finishing an unpublished campaign makes the game play the arcade ending and reset the arcade
    "Continue" position in the save file; a published one ends on the custom campaign victory screen.
    Both scoreboard flags are off, so nothing is ever submitted anywhere.
    """
    campaign.validate()
    xml = campaign.to_xml()
    args = (campaign.name, campaign.author, campaign.description, len(campaign.levels))
    if not published:
        return container.pack_bfc(container.header_xml(*args), xml)
    body = lzf.compress(xml)
    md5 = container.compute_md5(container.header_xml(*args), body)
    header = container.header_xml(*args, md5=md5).encode('utf-8')
    if container.SEPARATOR in header:
        raise ValueError('the campaign header must not contain the byte 0x1f')
    return header + bytes([container.SEPARATOR]) + des.cbc_encrypt(body, md5[:8].encode('ascii'), container.DES_IV)


def file_name(name):
    """A safe file name for a campaign name (the game lists campaigns by header name, loads by file name)."""
    cleaned = re.sub(r'[^A-Za-z0-9 _\-#]+', '', name).strip() or 'campaign'
    return cleaned[:60]


def read_header(path):
    """Header fields of a campaign file as a dict, without decoding the body."""
    with open(path, 'rb') as f:
        raw = f.read(8192)
    end = raw.find(bytes([container.SEPARATOR]))
    text = raw[:end if end >= 0 else len(raw)].decode('utf-8', 'replace')
    return {key: container._tag(text, key) for key in ('name', 'author', 'description', 'length', 'gameMode')}


def is_ours(path):
    try:
        return read_header(path).get('author') == AUTHOR
    except OSError:
        return False


def save(campaign, folder, published=True):
    """Write the campaign into ``folder`` and return the path.

    A file this tool generated earlier under the same name is replaced; anything else is left
    alone and a numbered name is used instead.
    """
    os.makedirs(folder, exist_ok=True)
    ext = '.bfg' if published else '.bfc'
    base = file_name(campaign.name)
    path = os.path.join(folder, base + ext)
    n = 2
    while os.path.exists(path) and not is_ours(path):
        path = os.path.join(folder, '%s %d%s' % (base, n, ext))
        n += 1
    data = campaign_bytes(campaign, published)
    tmp = path + '.tmp'
    with open(tmp, 'wb') as f:
        f.write(data)
    os.replace(tmp, path)
    return path


def load(path):
    """Read a campaign file. Returns (header XML, Campaign, md5 verdict or None for .bfc)."""
    header, xml, verdict = container.read_file(path)
    campaign = Campaign.from_xml(xml)
    campaign.author = container._tag(header, 'author')
    campaign.description = container._tag(header, 'description')
    return header, campaign, verdict


def generated(folder):
    """Paths of the campaigns in ``folder`` that this tool wrote."""
    if not os.path.isdir(folder):
        return []
    out = []
    for name in sorted(os.listdir(folder)):
        path = os.path.join(folder, name)
        if name.lower().endswith(EXTENSIONS) and os.path.isfile(path) and is_ours(path):
            out.append(path)
    return out
