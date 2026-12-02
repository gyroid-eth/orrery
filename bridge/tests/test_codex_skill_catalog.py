import asyncio

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
import pytest

from codex_skill_catalog import codex_home, enabled_skills
import codex_skill_catalog
import orrery_backend as backend


def test_skill_scope_and_native_enabled_entries(tmp_path):
    home = tmp_path / 'profile'
    assert codex_home(str(home / 'sessions/2026/01/05/rollout-test.jsonl')) == home
    assert codex_home(str(home / 'wrong/2026/01/05/rollout-test.jsonl')) is None
    workspace = tmp_path / 'workspace'
    native = {'data': [
        {'cwd': '/', 'skills': [{'name': 'wrong', 'enabled': True}]},
        {'cwd': str(workspace), 'skills': [
            {'name': 'fixture-check', 'enabled': True, 'path': '/private/example', 'description': 'Check a fixture'},
            {'name': 'disabled', 'enabled': False},
            {'name': 'bad name', 'enabled': True},
        ]},
    ]}
    assert enabled_skills(native, workspace) == [
        {'name': 'fixture-check', 'kind': 'skill', 'description': 'Check a fixture'},
    ]


@pytest.mark.asyncio
async def test_native_error_can_retry_and_catalog_is_scoped_by_pane(monkeypatch, tmp_path):
    seen = []

    async def context(request, name, pane, incarnation):
        return 'codex', tmp_path / name, tmp_path / (name + '-profile')

    async def native(binary, cwd, home):
        seen.append((cwd, home))
        if len(seen) == 1:
            raise ValueError('fixture failure')
        return [dict(kind='skill', name=cwd.name + '-check', description='Fixture')]

    monkeypatch.setattr(backend, 'codex_skill_context', context)
    monkeypatch.setattr(codex_skill_catalog, 'list_skills', native)
    app = web.Application()
    app[backend.CODEX_SKILLS_KEY] = {}
    app[backend.CODEX_SKILLS_LIMIT] = asyncio.Semaphore(2)
    app.router.add_get('/telemetry/skills', backend.serve_skills)
    async with TestClient(TestServer(app)) as client:
        query = dict(program='codex', agent='FixtureOne', paneId='%9', incarnation='c' * 32)
        reply = await client.get('/telemetry/skills', params=query)
        assert reply.status == 200
        assert ('status', 'builtin') in [(item['name'], item['kind']) for item in (await reply.json())['skills']]
        for params, expected in [(query, 'FixtureOne-check'), (query, 'FixtureOne-check'),
                                 ({**query, 'agent': 'FixtureTwo'}, 'FixtureTwo-check')]:
            reply = await client.get('/telemetry/skills', params=params)
            assert reply.status == 200
            assert [item['name'] for item in (await reply.json())['skills'] if item['kind'] == 'skill'] == [expected]
    assert len(seen) == 3

@pytest.mark.asyncio
async def test_workspace_mismatch_still_returns_user_skill(monkeypatch, tmp_path):
    home = tmp_path / 'codex-home'
    skill = home / 'skills' / 'log' / 'SKILL.md'
    skill.parent.mkdir(parents=True)
    skill.write_text('---\nname: log\ndescription: Write a work log.\n---\n')
    row = dict(name='FixtureOne', program='codex',
               transcript_path=str(home / 'sessions/2026/01/01/rollout-fixture.jsonl'))

    async def bound(request, name):
        return row

    async def unavailable(request, name, pane, incarnation):
        raise ValueError('skill workspace unavailable')

    monkeypatch.setattr(backend, 'conversation_bound_row', bound)
    monkeypatch.setattr(backend, 'codex_skill_context', unavailable)
    app = web.Application()
    app[backend.CODEX_SKILLS_KEY] = {}
    app[backend.CODEX_SKILLS_LIMIT] = asyncio.Semaphore(2)
    app.router.add_get('/telemetry/skills', backend.serve_skills)
    async with TestClient(TestServer(app)) as client:
        reply = await client.get('/telemetry/skills', params=dict(
            program='codex', agent='FixtureOne', paneId='%9', incarnation='c' * 32))
        assert reply.status == 200
        assert dict(name='log', kind='skill', description='Write a work log.') in (await reply.json())['skills']


@pytest.mark.asyncio
async def test_no_agent_context_lists_default_user_skill(monkeypatch, tmp_path):
    home = tmp_path / 'codex-home'
    skill = home / 'skills' / 'log' / 'SKILL.md'
    skill.parent.mkdir(parents=True)
    skill.write_text('---\nname: log\ndescription: Write a work log.\n---\n')
    monkeypatch.setenv('CODEX_HOME', str(home))
    app = web.Application()
    app[backend.CODEX_SKILLS_KEY] = {}
    app[backend.CODEX_SKILLS_LIMIT] = asyncio.Semaphore(2)
    app.router.add_get('/telemetry/skills', backend.serve_skills)
    async with TestClient(TestServer(app)) as client:
        reply = await client.get('/telemetry/skills', params=dict(program='codex'))
        assert reply.status == 200
        assert dict(name='log', kind='skill', description='Write a work log.') in (await reply.json())['skills']


@pytest.mark.asyncio
@pytest.mark.parametrize('program,prefix', [
    ('claude', '/'), ('codex', '$'), ('dsh', '/'), ('hermes', '/'), ('agy', '/'),
])
async def test_log_and_delegate_in_user_skill_catalog(monkeypatch, tmp_path, program, prefix):
    skills = tmp_path / 'skills'
    for name in ('log', 'delegate'):
        (skills / name).mkdir(parents=True)
        (skills / name / 'SKILL.md').write_text(
            '---\nname: %s\ndescription: Fixture %s.\n---\n' % (name, name))
    if program == 'codex':
        monkeypatch.setenv('CODEX_HOME', str(tmp_path))
    else:
        source = backend.SKILL_SOURCES[program]
        monkeypatch.setitem(backend.SKILL_SOURCES, program, {**source, 'dir': str(skills), 'extra': []})
    monkeypatch.setattr(backend, '_skills_cache', {})
    app = web.Application()
    app[backend.CODEX_SKILLS_KEY] = {}
    app[backend.CODEX_SKILLS_LIMIT] = asyncio.Semaphore(2)
    app.router.add_get('/telemetry/skills', backend.serve_skills)
    async with TestClient(TestServer(app)) as client:
        reply = await client.get('/telemetry/skills', params=dict(program=program))
        assert reply.status == 200
        body = await reply.json()
        assert body['program'] == program
        assert body['prefix'] == prefix
        assert {item['name'] for item in body['skills'] if item['kind'] == 'skill'} == {'log', 'delegate'}


@pytest.mark.asyncio
async def test_dsh_product_and_personal_skills_prefer_personal(monkeypatch, tmp_path):
    product = tmp_path / 'product'
    personal = tmp_path / 'personal'
    for root, description in ((product, 'Product log.'), (personal, 'Personal log.')):
        skill = root / 'log' / 'SKILL.md'
        skill.parent.mkdir(parents=True)
        skill.write_text('---\nname: log\ndescription: %s\n---\n' % description)
    delegate = product / 'delegate' / 'SKILL.md'
    delegate.parent.mkdir(parents=True)
    delegate.write_text('---\nname: delegate\ndescription: Product delegate.\n---\n')
    monkeypatch.setitem(backend.SKILL_SOURCES, 'dsh', {
        'dir': str(product), 'extra': [str(personal)], 'prefix': '/'})
    backend._skills_cache.clear()
    app = web.Application()
    app[backend.CODEX_SKILLS_KEY] = {}
    app[backend.CODEX_SKILLS_LIMIT] = asyncio.Semaphore(2)
    app.router.add_get('/telemetry/skills', backend.serve_skills)
    async with TestClient(TestServer(app)) as client:
        reply = await client.get('/telemetry/skills', params=dict(program='dsh'))
        assert reply.status == 200
        skills = {item['name']: item['description'] for item in (await reply.json())['skills']
                  if item['kind'] == 'skill'}
        assert skills == {'log': 'Personal log.', 'delegate': 'Product delegate.'}


@pytest.mark.asyncio
async def test_hermes_uses_the_product_skills(monkeypatch, tmp_path):
    product = tmp_path / 'product'
    for name in ('log', 'delegate'):
        skill = product / name / 'SKILL.md'
        skill.parent.mkdir(parents=True)
        skill.write_text('---\nname: %s\ndescription: %s.\n---\n' % (name, name))
    monkeypatch.setitem(backend.SKILL_SOURCES, 'hermes', {'dir': str(product), 'prefix': '/'})
    backend._skills_cache.clear()
    app = web.Application()
    app[backend.CODEX_SKILLS_KEY] = {}
    app[backend.CODEX_SKILLS_LIMIT] = asyncio.Semaphore(2)
    app.router.add_get('/telemetry/skills', backend.serve_skills)
    async with TestClient(TestServer(app)) as client:
        reply = await client.get('/telemetry/skills', params=dict(program='hermes'))
        assert reply.status == 200
        assert {item['name'] for item in (await reply.json())['skills']} >= {'log', 'delegate'}


@pytest.mark.asyncio
async def test_agy_reads_config_and_both_cli_skill_roots(monkeypatch, tmp_path):
    config = tmp_path / 'config'
    cli = tmp_path / 'cli'
    app_cli = tmp_path / 'app-cli'
    for root, name, description in (
            (config, 'log', 'Config log.'),
            (config, 'only-config', 'Only config.'),
            (cli, 'delegate', 'CLI delegate.'),
            (app_cli, 'log', 'CLI log wins.')):
        skill = root / name / 'SKILL.md'
        skill.parent.mkdir(parents=True)
        skill.write_text('---\nname: %s\ndescription: %s\n---\n' % (name, description))
    monkeypatch.setitem(backend.SKILL_SOURCES, 'agy', {
        'dir': str(config), 'extra': [str(cli), str(app_cli)], 'prefix': '/'})
    backend._skills_cache.clear()
    app = web.Application()
    app[backend.CODEX_SKILLS_KEY] = {}
    app[backend.CODEX_SKILLS_LIMIT] = asyncio.Semaphore(2)
    app.router.add_get('/telemetry/skills', backend.serve_skills)
    async with TestClient(TestServer(app)) as client:
        reply = await client.get('/telemetry/skills', params=dict(program='agy'))
        assert reply.status == 200
        skills = {item['name']: item['description'] for item in (await reply.json())['skills']
                  if item['kind'] == 'skill'}
        assert skills == {'log': 'CLI log wins.', 'only-config': 'Only config.',
                          'delegate': 'CLI delegate.'}
