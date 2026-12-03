import os
import random
import unittest

from brogen import container, des, lzf


class LzfTest(unittest.TestCase):
    def test_round_trip(self):
        rng = random.Random(1)
        samples = [b'', b'a', b'abc' * 5000, bytes(rng.randrange(256) for _ in range(20000)),
                   b''.join(rng.choice([b'<TerrainType>Empty</TerrainType>\r\n', b'<TerrainType>Earth</TerrainType>\r\n'])
                            for _ in range(4000))]
        for data in samples:
            self.assertEqual(lzf.decompress(lzf.compress(data)), data)

    def test_stream_starts_with_separator_byte(self):
        # the game finds the end of a .bfc header by looking for the first 0x1f byte
        data = b'<?xml version="1.0" encoding="utf-8"?>\r\n<Campaign>' + b'<x>1</x>' * 500 + b'</Campaign>'
        self.assertEqual(lzf.compress(data)[0], 0x1F)

    def test_overlapping_match(self):
        # literal "ab" then a match of 6 bytes at offset 2 that overlaps its own output
        self.assertEqual(lzf.decompress(bytes([1, 97, 98, (4 << 5) | 0, 1])), b'abababab')

    def test_rejects_bad_reference(self):
        with self.assertRaises(ValueError):
            lzf.decompress(bytes([0x20, 0x05]))


class DesTest(unittest.TestCase):
    def test_known_answer(self):
        key = bytes.fromhex('133457799BBCDFF1')
        block = des._crypt_block(bytes.fromhex('0123456789ABCDEF'), des._subkeys(key))
        self.assertEqual(block.to_bytes(8, 'big').hex(), '85e813540f0ab405')

    def test_cbc_round_trip(self):
        key, iv = b'8bytekey', container.DES_IV
        for n in (0, 1, 7, 8, 9, 1000):
            data = bytes(range(256)) * 4
            data = data[:n]
            enc = des.cbc_encrypt(data, key, iv)
            self.assertEqual(len(enc) % 8, 0)
            self.assertEqual(des.cbc_decrypt(enc, key, iv), data)

    def test_wrong_key_is_detected(self):
        enc = des.cbc_encrypt(b'x' * 100, b'8bytekey', container.DES_IV)
        try:
            out = des.cbc_decrypt(enc, b'otherkey', container.DES_IV)
        except ValueError:
            return
        self.assertNotEqual(out, b'x' * 100)


class ContainerTest(unittest.TestCase):
    XML = b'<?xml version="1.0" encoding="utf-8"?>\r\n<Campaign>' + b'<v>some level data</v>' * 200 + b'</Campaign>'

    def test_bfc_round_trip(self):
        header = container.header_xml('Test & <Name>', 'me', '', 3)
        raw = container.pack_bfc(header, self.XML)
        got_header, got_xml, verdict = container.unpack(raw, published=False)
        self.assertEqual(got_header, header)
        self.assertEqual(got_xml, self.XML)
        self.assertIsNone(verdict)
        self.assertIn('<name>Test &amp; &lt;Name&gt;</name>', header)
        self.assertIn('<description />', header)

    def test_header_never_contains_the_separator(self):
        header = container.header_xml('bad\x1fname', 'a\x1fb', 'c', 1)
        self.assertNotIn('\x1f', header)

    def test_published_layout_and_md5(self):
        # build a published file the way the game does and read it back
        header = container.header_xml('Name', 'Author', 'Desc', 1)
        body = lzf.compress(self.XML)
        md5 = container.compute_md5(header, body)
        header = container.header_xml('Name', 'Author', 'Desc', 1, md5=md5)
        raw = header.encode() + bytes([container.SEPARATOR]) + des.cbc_encrypt(body, md5[:8].encode(), container.DES_IV)
        _, xml, verdict = container.unpack(raw, published=True)
        self.assertEqual(xml, self.XML)
        self.assertTrue(verdict)


@unittest.skipUnless(os.environ.get('BROFORCE_LEVELS'), 'set BROFORCE_LEVELS to a folder of .bfg files to run')
class RealFilesTest(unittest.TestCase):
    def test_every_published_campaign_verifies(self):
        folder = os.environ['BROFORCE_LEVELS']
        names = [n for n in os.listdir(folder) if n.lower().endswith('.bfg')]
        self.assertTrue(names)
        for name in names:
            _, xml, verdict = container.read_file(os.path.join(folder, name))
            self.assertTrue(verdict, name)
            self.assertTrue(xml.startswith(b'<?xml'), name)


if __name__ == '__main__':
    unittest.main()
