"""LZF codec compatible with the game's CLZF2 class.

Stream format: a control byte below 32 starts a literal run of ``ctrl + 1`` bytes. Otherwise the top
three bits hold the match length (7 means "add the next byte") and the low five bits plus the next
byte hold the back-reference offset; the match copies ``length + 2`` bytes.
"""

MAX_LITERAL = 32
MAX_OFFSET = 8192
MAX_MATCH = 264


def decompress(src):
    out = bytearray()
    i, n = 0, len(src)
    while i < n:
        ctrl = src[i]
        i += 1
        if ctrl < 32:
            run = ctrl + 1
            if i + run > n:
                raise ValueError('LZF literal run overruns the input at offset %d' % i)
            out += src[i:i + run]
            i += run
            continue
        length = ctrl >> 5
        if length == 7:
            length += src[i]
            i += 1
        ref = len(out) - ((ctrl & 0x1F) << 8) - src[i] - 1
        i += 1
        if ref < 0:
            raise ValueError('LZF back-reference points before the start at offset %d' % i)
        length += 2
        if ref + length <= len(out):
            out += out[ref:ref + length]
        else:  # overlapping copy repeats the bytes it has just written
            for _ in range(length):
                out.append(out[ref])
                ref += 1
    return bytes(out)


def compress(data):
    """Compress ``data``.

    The first 32 bytes are always emitted as a single literal run, so the stream starts with the
    byte 0x1f. The game finds the end of the XML header in a .bfc file by searching for that byte.
    """
    data = bytes(data)
    n = len(data)
    out = bytearray()
    table = {}
    lookup = table.get
    lit = 0
    i = 0
    limit = n - 2
    while i < limit:
        key = data[i:i + 3]
        ref = lookup(key)
        table[key] = i
        if ref is None or i < MAX_LITERAL or i - ref > MAX_OFFSET:
            i += 1
            continue
        # longest common prefix, found by bisecting with slice comparisons
        lo, hi = 3, min(n - i, MAX_MATCH)
        while lo < hi:
            mid = (lo + hi + 1) >> 1
            if data[ref + lo:ref + mid] == data[i + lo:i + mid]:
                lo = mid
            else:
                hi = mid - 1
        while lit < i:
            run = min(MAX_LITERAL, i - lit)
            out.append(run - 1)
            out += data[lit:lit + run]
            lit += run
        offset = i - ref - 1
        length = lo - 2
        if length < 7:
            out.append((length << 5) | (offset >> 8))
        else:
            out.append(0xE0 | (offset >> 8))
            out.append(length - 7)
        out.append(offset & 0xFF)
        i += lo
        lit = i
    while lit < n:
        run = min(MAX_LITERAL, n - lit)
        out.append(run - 1)
        out += data[lit:lit + run]
        lit += run
    return bytes(out)
