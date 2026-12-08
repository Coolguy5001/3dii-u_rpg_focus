"""Self-check for what the 2.0 window added in gui.py: every text ui/Main.qml shows has its Dutch translation (lang/nl.json) and the
translations name no text the window lacks; the language follows the setting; a finished build lands in the history and marks a game built by an
older Builder; the compatibility list from GitHub is checked, kept per app version and read back; a shared problem report names the user's
folder by its variable. No network, and the user's settings are never touched. python builder/test_window_features.py"""
import io
import json
import os
import re
import shutil
import sys
import tempfile
from types import SimpleNamespace

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
sys.path.insert(0, HERE)

from PySide6.QtWidgets import QApplication  # noqa: E402
import gui  # noqa: E402

base = tempfile.mkdtemp()
try:
    settings = os.path.join(base, 'settings.json')
    gui.settings_file = lambda: settings
    gui.updater.home = lambda: os.path.join(base, 'app')
    gui.pipeline.WORK = os.path.join(base, 'work')
    os.makedirs(os.path.join(base, 'keys'))
    json.dump({'keys': os.path.join(base, 'keys'), 'language': 'en'}, open(settings, 'w'))
    qt = QApplication(['test'])

    # every tr("...") in the window has a Dutch text, and the Dutch file has nothing the window doesn't show (a stage or a status counts)
    qml = open(os.path.join(HERE, 'ui', 'Main.qml'), encoding='utf-8').read()
    shown = set(re.findall(r'tr\("([^"]*)"\)', qml))
    shown |= {n for n, _ in gui.pipeline.STAGES} | {'Queued', 'Building', 'Done', 'Failed', 'Cancelled', 'Plays', 'Limited', 'Untested', 'Complete'}
    nl = json.load(open(os.path.join(HERE, 'lang', 'nl.json'), encoding='utf-8'))
    missing = sorted(t for t in shown if t not in nl and not t.startswith('.'))
    assert not missing, f'lang/nl.json lacks {missing}'
    holes = re.compile(r'\{(\w+)\}')
    bad = sorted(k for k, v in nl.items() if set(holes.findall(k)) != set(holes.findall(v)))
    assert not bad, f'translations whose {{holes}} differ from their English: {bad}'
    for key, value in gui.HELP.values():  # the Info buttons' texts have theirs
        assert key in nl and value in nl, key
    faq, faq_nl = gui.faq_for('en'), gui.faq_for('nl')
    assert len(faq) == len(faq_nl) and faq != faq_nl, 'faq.nl.json has a different number of questions than faq.json'
    assert 'nl' in gui.ui_languages() and gui.ui_strings('en') == {} and gui.ui_strings('xx') == {}

    state = gui.App()
    assert state.uiLanguage == 'en' and state.strings == {}
    assert state.translate('Where should it go?') == 'Where should it go?', 'English changed'
    state.setLanguage('nl')
    assert state.strings['Your games'] == 'Je games' and json.load(open(settings))['language'] == 'nl'
    assert state.faq == faq_nl
    # gui.py's messages: as they are, and with names in them; the parts filled in are translated too where the file has them
    assert state.translate('Where should it go?') == 'Waar moet hij heen?'
    assert state.translate('Found an update for Mario Kart 7') == 'Gevonden: een update voor Mario Kart 7'
    assert state.translate('v1.1  ·  x.cia\n\nUse it? It adds the latest version of the game, with its fixes.') == \
        'v1.1  ·  x.cia\n\nGebruiken? Het voegt de nieuwste versie van de game, met de fixes toe.'
    assert state.translate('Something new nobody translated') == 'Something new nobody translated'
    state.tell('That isn\'t a game', 'It looks like a system title.')
    assert state.dialog['title'] == 'Dat is geen game' and state.dialog['yes'] == 'OK'
    state.answer(True)
    state.setLanguage('klingon')
    assert state.uiLanguage == 'nl', 'a language without a file was taken'
    state.setLanguage('system')
    assert state.uiLanguage == 'system' and state.strings == gui.ui_strings(gui.system_language())

    # a finished build: in the history, and the library tile knows it was built, by this Builder
    game = os.path.join(base, 'A game.3ds')
    state.st['library'] = [dict(path=game, name='A game', id='0004000000033500', product='CTR-P-AQEE', icon='')]
    job = gui.BuildJob('A game', ('x',), os.path.join(base, 'out'), False, {}, '', game_path=game, title='0004000000033500', started=1.0)
    state.record(job, True, os.path.join(base, 'out', 'A game'))
    assert state.history[0]['ok'] and state.history[0]['name'] == 'A game'
    tile = state.library[0]
    assert tile['built'] and tile['lastOk'] and not tile['stale'] and tile['status'] == 'Plays', tile
    state.st['history'][0]['version'] = '0.9'
    state.refresh_library()
    assert state.library[0]['stale'], 'a game built by an older Builder is not marked'
    state.record(job, False, 'it stopped')
    assert not state.history[0]['ok'] and state.history[0]['detail'] == 'it stopped' and state.library[0]['built']
    state.clearHistory()
    assert state.history == [] and not state.library[0]['built']

    # the compatibility list from GitHub: read, kept with this app's version, read back; a wrong one is refused and nothing kept
    compat = json.load(open(os.path.join(HERE, 'compat.json'), encoding='utf-8'))
    assert compat['_edition'] == 'fe-edition'
    for tid in ('00040000000A0500', '0004000000179800'):
        assert compat['_wiiu'][tid]['status'] == 'Plays' and 'FE optimized' in compat['_wiiu'][tid]['note']
        assert tid not in compat, 'Display-only FE reports must not change build recipes'
    compat['0004000000033600']['status'] = 'Plays'

    class Reply(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    assert gui.COMPAT_URL == 'https://raw.githubusercontent.com/Coolguy5001/3dii-u_rpg_focus/main/builder/compat.json'
    got, when = gui.fetch_compat(lambda req, timeout: Reply(json.dumps(compat).encode()))
    assert got == compat and when
    assert gui.cached_compat() == (compat, when)
    state.compat_fetched((got, when))
    eur = next(r for r in state.compatList if r['program_id'] == '0004000000033600')
    assert eur['wiiu_status'] == 'Plays' and state.compatFetched == when and state.compatState == 'done'
    kept = json.load(open(gui.compat_cache(), encoding='utf-8'))
    kept['app'] = 'an older app'
    json.dump(kept, open(gui.compat_cache(), 'w', encoding='utf-8'))
    assert gui.cached_compat() == (None, ''), "an older app's list was used"
    os.remove(gui.compat_cache())
    try:
        gui.fetch_compat(lambda req, timeout: Reply(b'[1, 2]'))
        raise AssertionError('a list that is no list was taken')
    except ValueError:
        pass
    assert not os.path.exists(gui.compat_cache())
    try:
        gui.fetch_compat(lambda req, timeout: Reply(json.dumps({k:v for k,v in compat.items() if k != '_edition'}).encode()))
        raise AssertionError('unbranded catalog accepted')
    except ValueError:
        pass
    assert not os.path.exists(gui.compat_cache())
    state.compat_fetched(OSError('offline'))
    assert state.compatState == 'failed' and eur['wiiu_status'] == 'Plays'

    # what goes to GitHub names the user's folder by %USERPROFILE%
    home = os.path.expanduser('~')
    assert gui.private(os.path.join(home, 'games', 'x.3ds')) == os.path.join('%USERPROFILE%', 'games', 'x.3ds')

    # remembered extras: a mod chosen for a game is kept for it, and forgetting drops it
    state.game = SimpleNamespace(title_id=0x0004000000033500, path=game, unique=1, encrypted=lambda: False)
    state.set_extra('mod', os.path.join(base, 'mod.zip'), 'some files')
    assert state.st['extras']['0004000000033500']['mod'] == os.path.join(base, 'mod.zip')
    state.resetGameOptions()
    assert '0004000000033500' not in state.st['extras'] and not state.hasMod
    state.game = None
    print('window features ok')
finally:
    shutil.rmtree(base, ignore_errors=True)
