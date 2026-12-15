"""Run in the image build and on a Linux host with libxkbcommon."""
import ctypes as c
import json
import os
from pathlib import Path
import pwd
import re
import socket
import tempfile
import unittest
from unittest.mock import patch

import regional as r


class Regional(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cfg = Path(tmp.name)
        self.state = self.cfg / 'state'

    def test_catalog(self):
        codes = 'de_DE de_CH de_AT en_US en_GB fr_FR fr_CH it_IT it_CH es_ES nl_NL pt_BR ja_JP'
        self.assertEqual(list(r.LOCALES), codes.split())
        messages = json.loads((r.ROOT / 'messages.json').read_text())
        keys = re.findall(r'trText\("([^"]+)"\)', (r.ROOT / 'Welcome.qml').read_text())
        self.assertEqual(set(keys), set(messages))
        for code, locale in r.LOCALES.items():
            self.assertEqual(locale, code + '.UTF-8')
            self.assertEqual(r.language_id(code.replace('_', '-')), code)
            self.assertEqual(r.language_id(code[:2], locale), code)
            for row in messages.values():
                self.assertTrue(row[code[:2]].strip())

    def test_language_keyboard_defaults(self):
        expected = {
            'de_DE': 'de', 'de_CH': 'ch', 'de_AT': 'at',
            'en_US': 'us', 'en_GB': 'gb', 'fr_FR': 'fr', 'fr_CH': 'ch:fr',
            'it_IT': 'it', 'it_CH': 'it', 'es_ES': 'es', 'nl_NL': 'nl',
            'pt_BR': 'br', 'ja_JP': 'jp',
        }
        self.assertEqual({code: r.default_keyboard(code) for code in r.LOCALES}, expected)

    def test_keymaps(self):
        class Names(c.Structure):
            _fields_ = [(n, c.c_char_p) for n in 'rules model layout variant options'.split()]
        lib = c.CDLL('libxkbcommon.so.0')
        ptr = c.c_void_p
        lib.xkb_context_new.restype = lib.xkb_keymap_new_from_names.restype = ptr
        ctx = ptr(lib.xkb_context_new(0))
        self.assertTrue(ctx)
        for key, virtual in r.VIRTUAL.items():
            self.assertIn(virtual, r.LOCALES)
            layout, _, variant = key.partition(':')
            names = Names(b'evdev', b'pc105', layout.encode(), variant.encode(), b'')
            keymap = ptr(lib.xkb_keymap_new_from_names(ctx, c.byref(names), 0))
            self.assertTrue(keymap, key)
            if key in ('ch', 'us', 'ch:fr'):
                lib.xkb_state_new.restype = ptr
                state = ptr(lib.xkb_state_new(keymap))
                self.assertEqual(lib.xkb_state_key_get_utf32(state, 29), ord('y' if key == 'us' else 'z'))
                lib.xkb_state_unref(state)
            lib.xkb_keymap_unref(keymap)
        lib.xkb_context_unref(ctx)

    def test_seed_and_update(self):
        r.seed(self.cfg, self.state, 'de_CH', 'ch:fr')
        self.assertEqual(r.current(self.cfg), ('de_CH.UTF-8', 'de_CH', 'de_CH'))
        self.assertIn('VariantList=fr', (self.cfg / 'kxkbrc').read_text())
        self.assertIn('enabledLocales=fr_CH', (self.cfg / 'plasmakeyboardrc').read_text())
        (self.cfg / 'plasma-localerc').write_text('[Formats]\nLANG=de_CH.UTF-8\n[Translations]\nLANGUAGE=fr_CH:de\n')
        (self.cfg / 'kxkbrc').unlink()
        r.seed(self.cfg, self.state, 'en_US', 'us')
        self.assertFalse((self.cfg / 'kxkbrc').exists())
        self.assertEqual(r.current(self.cfg), ('de_CH.UTF-8', 'fr_CH:de', 'fr_CH'))

    def test_upgrade(self):
        (self.cfg / 'plasma-localerc').write_text('[Formats]\nLANG=en_GB.UTF-8\n[Translations]\nLANGUAGE=en\n')
        (self.cfg / 'kxkbrc').write_text('[Layout]\nLayoutList=gb\n')
        r.seed(self.cfg, self.state, 'de_DE', 'ch')
        self.assertEqual(r.current(self.cfg)[2], 'en_GB')
        self.assertIn('enabledLocales=en_GB', (self.cfg / 'plasmakeyboardrc').read_text())

    def test_peer_and_packets(self):
        owner = self.cfg / 'owner'
        def send(payload):
            client, server = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
            with client, server:
                client.sendall(payload)
                r.receive(server)
        with patch.object(r, 'STATE', self.cfg):
            owner.write_text('root')
            send(b'ja_JP')
            target = self.cfg / 'locale'
            self.assertFalse(target.exists())
            owner.write_text(pwd.getpwuid(os.getuid()).pw_name)
            for data in (b'fr_CH\n', b'fr_CH' + b'x'*1024, b'en', b'xx_XX', b'\xff'*5):
                send(data)
                self.assertFalse(target.exists())
            if os.getuid():
                send(b'ja_JP')
            else:
                r.save('ja_JP')
            self.assertEqual(r.stored(), 'ja_JP')
            self.assertEqual(target.stat().st_mode & 0o777, 0o644)


if __name__ == '__main__':
    unittest.main()
