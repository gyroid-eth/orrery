"""Which notes get an Obsidian button, and what opens. Nothing here starts Obsidian."""
import asyncio
import json
import sys
from pathlib import Path
from types import SimpleNamespace
import unicodedata
from urllib.parse import parse_qs, urlsplit

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import orrery_backend as backend
import vault_notes

NAME = '実験 #3 & 100%?.md'


@pytest.fixture
def home(tmp_path):
    vault = tmp_path / 'Sync/Research Vault'
    (vault / '日誌').mkdir(parents=True)
    (vault / '日誌' / NAME).write_text('note', encoding='utf-8')
    (tmp_path / 'Downloads').mkdir()
    (tmp_path / 'Downloads/loose.md').write_text('loose', encoding='utf-8')
    return SimpleNamespace(root=tmp_path, vault=vault, known=[(vault, str(vault))])


def registry(path, *vaults):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({'vaults': {str(i): {'path': str(v)} for i, v in enumerate(vaults)}}), encoding='utf-8')
    return path


def test_a_note_opens_in_a_new_tab_with_its_whole_name_encoded(home):
    url = vault_notes.note_url(vault_notes.find_note(str(home.vault / '日誌' / NAME), home.known))
    assert parse_qs(urlsplit(url).query) == {'path': [str(home.vault / '日誌' / NAME)], 'paneType': ['tab']}
    assert not urlsplit(url).fragment


def test_a_note_from_another_computer_is_found_by_the_vault_name(home):
    found = vault_notes.find_note(f'/Users/alex/Notes/Research Vault/日誌/{NAME}', home.known)
    assert found[0] == home.vault and str(found[2]) == f'日誌/{NAME}'


@pytest.mark.parametrize('path', [
    '/Users/alex/Notes/Research Vault/日誌/not-synced.md',
    '/Users/alex/Other Vault/日誌/' + NAME,
    '/Users/alex/Research Vault/../Research Vault/日誌/' + NAME,
    'Research Vault/日誌/' + NAME, '/Users/alex/Research Vault/日誌', '', None, '/a\x00.md',
])
def test_a_note_that_cannot_open_here_is_not_offered(home, path):
    assert vault_notes.find_note(path, home.known) is None


def test_a_sticker_of_another_computer_names_the_vault_itself(home):
    note = f'Research Vault/日誌/{NAME}'
    here = str(home.vault / '日誌' / NAME)
    assert vault_notes.find_named(note, home.known) == here
    assert vault_notes.find_note(here, home.known)
    decomposed = home.vault / unicodedata.normalize('NFD', 'ガイド.md')
    decomposed.write_text('x', encoding='utf-8')
    assert vault_notes.find_named('Research Vault/' + unicodedata.normalize('NFC', 'ガイド.md'), home.known) == str(decomposed)
    # Only the first folder is a vault. One further inside the name is not tried.
    assert vault_notes.find_note('/Other/' + note, home.known) and vault_notes.find_named('Other/' + note, home.known) is None
    twin = home.root / 'Elsewhere/Research Vault'
    assert vault_notes.find_named(note, [*home.known, (twin, str(twin))]) is None
    (home.vault.parent / 'loose.md').write_text('x', encoding='utf-8')
    (home.vault / 'plan.txt').write_text('x', encoding='utf-8')
    for name in ('Research Vault/日誌/later.md', 'Research Vault/../loose.md', 'Research Vault/日誌', 'Research Vault/plan.txt',
                 'loose.md', '.md', '/' + note, here, '~/' + note, 'Research Vault/a\x00.md', 'x' * 5000 + '.md', '', None, 1, ['a.md']):
        assert vault_notes.find_named(name, home.known) is None, name


def test_a_local_file_outside_every_vault_is_not_offered(home):
    assert vault_notes.find_note(str(home.root / 'Downloads/loose.md'), home.known) is None
    copy = home.root / 'backup/Research Vault/日誌' / NAME
    copy.parent.mkdir(parents=True)
    copy.write_text('old copy', encoding='utf-8')
    assert vault_notes.find_note(str(copy), home.known) is None


def test_two_vaults_with_the_same_name_offer_nothing_for_another_computer(home):
    twin = home.root / 'Elsewhere/Research Vault'
    twin.mkdir(parents=True)
    known = [*home.known, (twin, str(twin))]
    assert vault_notes.find_note(f'/Users/alex/Research Vault/日誌/{NAME}', known) is None
    assert vault_notes.find_note(str(home.vault / '日誌' / NAME), known)


def test_the_vault_list_comes_from_obsidian_and_may_be_missing_or_broken(home):
    good = registry(home.root / 'obsidian.json', home.vault)
    broken = home.root / 'broken.json'
    broken.write_text('{"vaults": [1]}', encoding='utf-8')
    assert vault_notes.vaults('mac', [good]) == home.known
    assert vault_notes.vaults('mac', [home.root / 'absent.json', broken]) == []


def test_windows_vault_lists_are_reached_without_walking_each_profile(home, monkeypatch):
    users = home.root / 'Users'
    listed = registry(users / 'alex/AppData/Roaming/obsidian/obsidian.json', '/mnt/c/Notes')
    (users / 'Public').mkdir()
    (users / 'desktop.ini').write_text('x', encoding='utf-8')
    monkeypatch.setattr(vault_notes, 'WINDOWS_USERS', users)
    opened = []
    for name in ('listdir', 'scandir'):
        real = getattr(vault_notes.os, name)
        monkeypatch.setattr(vault_notes.os, name, lambda path, real=real: opened.append(path) or real(path))
    files = vault_notes.registries('wsl')
    assert listed in files and [str(path) for path in opened] == [str(users)]
    monkeypatch.setattr(vault_notes, 'registries', lambda kind: files)
    assert vault_notes.vaults('mac') == [(Path('/mnt/c/Notes'), '/mnt/c/Notes')]


def test_a_computer_without_the_windows_folder_has_no_vault_list(home, monkeypatch):
    monkeypatch.setattr(vault_notes, 'WINDOWS_USERS', home.root / 'absent')
    assert vault_notes.registries('wsl') == []


def test_only_a_missing_note_makes_the_path_check_read_the_vault_list(home, monkeypatch):
    looked = []
    monkeypatch.setattr(vault_notes, 'vaults', lambda kind: looked.append(kind) or home.known)

    def probe(*texts):
        async def body():
            return {'texts': list(texts)}
        response = asyncio.run(backend.probe_conversation_paths(SimpleNamespace(query={}, json=body)))
        return json.loads(response.body)['paths']

    here = str(home.vault / '日誌' / NAME)
    assert probe(here, '/gone/plot.py')[1] is None and not looked
    away = f'/Users/alex/Research Vault/日誌/{NAME}'
    assert probe(here, away)[1] == {'shown': away, 'note': away} and len(looked) == 1
    upper = '/Users/alex/Research Vault/README.MD'
    (home.vault / 'README.MD').write_text('x', encoding='utf-8')
    assert probe(upper)[0]['note'] == upper


def test_a_path_in_prose_ends_at_the_note(home):
    path = f'/Users/alex/Research Vault/日誌/{NAME}'
    assert vault_notes.note_in_text(path + 'を見てください。', home.known) == path
    assert vault_notes.note_in_text(path + ' and /other.md', home.known) == path
    assert vault_notes.note_in_text('/Users/alex/a.md', home.known) is None


def test_windows_vault_paths_map_to_wsl_and_back(monkeypatch):
    monkeypatch.setenv('WSL_DISTRO_NAME', 'Ubuntu')
    assert vault_notes.local_root('C:\\Notes\\My Vault', 'wsl') == Path('/mnt/c/Notes/My Vault')
    assert vault_notes.local_root('\\\\wsl.localhost\\Ubuntu\\home\\alex\\Vault', 'wsl') == Path('/home/alex/Vault')
    assert vault_notes.local_root('\\\\wsl$\\Debian\\home\\alex\\Vault', 'wsl') is None
    url = vault_notes.note_url((None, 'C:\\Notes\\My Vault', Path('sub/a b.md')))
    assert parse_qs(urlsplit(url).query)['path'] == ['C:\\Notes\\My Vault\\sub\\a b.md']


def call(payload):
    async def body():
        return payload
    response = asyncio.run(backend.obsidian(SimpleNamespace(json=body)))
    return response.status, json.loads(response.body)


def test_the_endpoint_answers_in_one_batch_and_opens_only_vault_notes(home, monkeypatch):
    opened = []
    monkeypatch.setattr(vault_notes, 'vaults', lambda kind: home.known)
    monkeypatch.setattr(backend, 'launch_url', lambda url, **options: opened.append((url, options)))
    note, loose = str(home.vault / '日誌' / NAME), str(home.root / 'Downloads/loose.md')
    assert call({'paths': [note, loose, '/x.md']}) == (200, {'ok': True, 'available': True, 'notes': [True, False, False]})
    assert call({'open': loose})[0] == 404 and not opened
    assert call({'open': note})[0] == 200
    assert opened == [(vault_notes.note_url(vault_notes.find_note(note, home.known)), {'use_wslview': False})]
    away = f'Research Vault/日誌/{NAME}'
    assert call({'named': away}) == (200, {'ok': True, 'path': note}) and len(opened) == 1
    assert call({'named': 'Research Vault/gone.md'}) == call({'named': None}) == (200, {'ok': True, 'path': None})
    for bad in ({}, [], {'named': away, 'open': note}, {'paths': 'x'}, {'paths': ['/a.md'] * 201}, {'paths': [], 'open': note}):
        assert call(bad)[0] == 400
    monkeypatch.setattr(vault_notes, 'vaults', lambda kind: [])
    assert call({'paths': [note]})[1] == {'ok': True, 'available': False, 'notes': [False]}
