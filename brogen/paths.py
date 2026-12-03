"""Locate the Broforce install and its Levels folder."""
import os
import re
import string
import sys

GAME_DIR = os.path.join('steamapps', 'common', 'Broforce')


def _steam_roots():
    roots = []
    if sys.platform == 'win32':
        try:
            import winreg
            for hive, key, value in ((winreg.HKEY_CURRENT_USER, r'Software\Valve\Steam', 'SteamPath'),
                                     (winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\WOW6432Node\Valve\Steam', 'InstallPath')):
                try:
                    with winreg.OpenKey(hive, key) as k:
                        roots.append(winreg.QueryValueEx(k, value)[0])
                except OSError:
                    pass
        except ImportError:
            pass
        roots += [r'C:\Program Files (x86)\Steam', r'C:\Program Files\Steam']
        for letter in string.ascii_uppercase:
            roots += [letter + ':/SteamLibrary', letter + ':/Steam']
    else:
        home = os.path.expanduser('~')
        roots += [os.path.join(home, '.steam', 'steam'), os.path.join(home, '.local', 'share', 'Steam'),
                  os.path.join(home, 'Library', 'Application Support', 'Steam')]
    return roots


def _libraries(root):
    """A Steam root plus every extra library listed in its libraryfolders.vdf."""
    libs = [root]
    vdf = os.path.join(root, 'steamapps', 'libraryfolders.vdf')
    try:
        with open(vdf, encoding='utf-8', errors='replace') as f:
            # the file escapes backslashes by doubling them
            libs += [p.replace(chr(92) * 2, chr(92)) for p in re.findall(r'"path"\s+"([^"]+)"', f.read())]
    except OSError:
        pass
    return libs


def find_game_dir():
    """Return the Broforce install folder, or None. BROFORCE_DIR overrides the search."""
    override = os.environ.get('BROFORCE_DIR')
    if override:
        return override if os.path.isdir(override) else None
    seen = set()
    for root in _steam_roots():
        for lib in _libraries(root):
            key = os.path.normcase(os.path.normpath(lib))
            if key in seen:
                continue
            seen.add(key)
            game = os.path.join(lib, GAME_DIR)
            if os.path.isdir(game):
                return game
    return None


def find_levels_dir():
    """Return the folder the game loads custom campaigns from, or None if the game was not found."""
    game = find_game_dir()
    return os.path.join(game, 'Levels') if game else None
