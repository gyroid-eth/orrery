"""Scoped document navigation and Reader scroll restoration."""
import asyncio
import json
import os
from pathlib import Path
import unicodedata

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from PIL import Image
import pytest

import orrery_backend as backend
from conversation_preview import ReferenceStore, clicked_path, root_path
from test_conversation_review_regressions import cockpit
from test_conversation_preview import call, setup
from test_markdown_document_media import vault
from test_markdown_local_images import prepare
from test_preview_markdown_document import run


def test_wikilink_projection_preserves_targets_aliases_and_headings():
    content=('[[note]] [[note|Alias]] [[note#Section]] [[folder/note]] [[#Local heading]] '
             '![[note]] `[[example]]` \\[[escaped]]')
    links=json.loads(run("""
        const links=[];
        md.renderDocument(process.argv[2],new Element('div'),{wikiLink:link=>{
          links.push(link);return new Element('a');
        }});
        console.log(JSON.stringify(links));
    """,content))
    assert links==[
        {'target':'note','label':'note','heading':''},
        {'target':'note','label':'Alias','heading':''},
        {'target':'note','label':'note#Section','heading':'Section'},
        {'target':'folder/note','label':'folder/note','heading':''},
        {'target':'','label':'#Local heading','heading':'Local heading'},
    ]


def test_wikilink_route_searches_the_vault_and_keeps_the_document_scope(vault,tmp_path):
    root,note=vault
    folder=root/'folder'
    folder.mkdir()
    (folder/'same.md').write_text('Vault duplicate',encoding='utf-8')
    note.with_name('same.markdown').write_text('Closest note',encoding='utf-8')
    actual=folder/'ガイド.md'
    actual.write_text('# Guide',encoding='utf-8')
    outsider=tmp_path/'outside.md'
    outsider.write_text('Outside',encoding='utf-8')
    note.with_name('symlink.md').symlink_to(outsider)
    store=ReferenceStore(workspace_roots=[root])
    token=clicked_path(str(note),store)['document']
    normalized=unicodedata.normalize('NFC',actual.stem)
    assert store.document_links(token,['missing'])==[False]

    async def check():
        app=web.Application(middlewares=[backend.own_page_only,backend.json_writes_only])
        app[backend.CONVERSATION_REFERENCES_KEY]=store
        app.router.add_post('/note',backend.preview_markdown_note)
        async with TestClient(TestServer(app)) as client:
            links=['same',normalized,'folder/same','missing',str(outsider),'../../outside','symlink',{'target':'../folder/same.md'}]
            async with client.post('/note',json={'document':token,'links':links}) as response:
                body=await response.json()
                assert body['available']==[True,True,True,False,False,False,False,True]
            async with client.post('/note',json={'document':token,'target':'../folder/same.md','wiki':False}) as response:
                assert response.status==200 and (await response.json())['text']=='Vault duplicate'
            for target,expected in [('same','Closest note'),('folder/same','Vault duplicate'),(normalized,'# Guide')]:
                async with client.post('/note',json={'document':token,'target':target}) as response:
                    data=await response.json()
                    assert response.status==200 and data['text']==expected and data['document']!=token
            for target in ('missing','../../outside',str(outsider),'symlink','https://fixture.invalid/note'):
                async with client.post('/note',json={'document':token,'target':target}) as response:
                    assert response.status==400 and (await response.json())['error']=='preview_not_found'

    asyncio.run(check())


def test_attachment_wikilinks_share_the_embed_search_and_scope(vault,tmp_path):
    root,note=vault
    neighbor=note.parent/'assets'
    neighbor.mkdir()
    (root/'.obsidian'/'app.json').write_text('{"attachmentFolderPath":"./assets"}')
    png=neighbor/'ガイド.png'
    Image.new('RGB',(4,2)).save(png)
    pdf=root/'attachments'/'paper.pdf'
    pdf.write_bytes(b'%PDF-1.4\n')
    outside=tmp_path/'outside.pdf'
    outside.write_bytes(pdf.read_bytes())
    note.with_name('release.json.md').write_text('Dotted note')
    (neighbor/'hidden.pdf').symlink_to(outside)
    store=ReferenceStore(workspace_roots=[root])
    token=clicked_path(str(note),store)['document']
    name=unicodedata.normalize('NFC',png.name)

    assert store.document_links(token,[name,'paper.pdf','release.json','hidden.pdf','../../outside.pdf'])==[
        True,True,True,False,False,
    ]
    assert store.document_media_path(token,name,wiki=True).samefile(png)
    assert store.document_media_path(token,'paper.pdf',wiki=True)==pdf
    image=store.read_document_link(token,name)
    assert image['kind']=='image' and image['width']==4 and image['height']==2
    paper=store.read_document_link(token,'paper.pdf')
    assert len(paper.pop('location'))==64  # a digest naming the file, never its path
    assert paper.pop('document_path')==str(pdf)
    assert paper=={'kind':'pdf','mime':'application/pdf','label':'paper.pdf'}
    assert store.read_document_link(token,'release.json')['text']=='Dotted note'


@pytest.mark.parametrize('marker',[
    'directory','worktree','vault','folder','detached','detached-sha256',
    'empty-git','empty-head','bad-head','bad-gitfile','missing-gitdir',
])
def test_both_readers_resolve_relative_and_wiki_links_from_the_initial_scope(tmp_path,marker):
    workspace=tmp_path/'workspace';workspace.mkdir()
    origin=workspace/'repo'/'docs'/'guide.md';origin.parent.mkdir(parents=True)
    origin.write_text('# Guide')
    repo=origin.parent.parent
    heads={'directory':'ref: refs/heads/main\n','vault':'ref: refs/heads/main\n',
           'detached':'a'*40+'\n','detached-sha256':'b'*64+'\n','empty-head':'','bad-head':'not a ref\n'}
    if marker in heads or marker=='empty-git':
        (repo/'.git').mkdir()
        if marker in heads:(repo/'.git'/'HEAD').write_text(heads[marker])
        else:
            (workspace/'.git').mkdir()
            (workspace/'.git'/'HEAD').write_text('ref: refs/heads/outer\n')
    if marker=='worktree':
        metadata=workspace/'main'/'worktrees'/'repo';metadata.mkdir(parents=True)
        (metadata/'HEAD').write_text('ref: refs/heads/topic\n')
        (repo/'.git').write_text('gitdir: ../main/worktrees/repo\n')
    if marker=='bad-gitfile':(repo/'.git').write_text('other metadata\n')
    if marker=='missing-gitdir':(repo/'.git').write_text('gitdir: ../missing\n')
    if marker=='vault':
        (workspace/'.obsidian').mkdir()
    scope={'directory':repo,'worktree':repo,'vault':workspace,
           'detached':repo,'detached-sha256':repo}.get(marker,origin.parent)
    nested=scope/'nested';nested.mkdir();(nested/'.obsidian').mkdir()
    detail=nested/'Detail page.md';detail.write_text('# Detail')
    image=nested/'plot.png';Image.new('RGB',(4,2)).save(image)
    outside=scope.parent/'outside.md';outside.write_text('# Outside')
    (origin.parent/'outside-link.md').symlink_to(outside)
    (origin.parent/'secrets.env').write_text('private')
    (origin.parent/'source.txt').write_text('source')

    store,row,event=setup(origin.parent,call('read_file',{'path':str(origin)}),workspace_roots=[tmp_path])
    ref=event['references'][0]['id']
    for mobile in (False,True):
        args={'mobile':mobile,'row':row}
        opened=store.read(ref,row,mobile=mobile)
        assert opened['document_path']==str(origin)
        token=opened['document']
        assert store.document_context(token,**args).root==scope
        relative=os.path.relpath(detail,origin.parent).replace(' ','%20')
        escape=os.path.relpath(outside,origin.parent)
        assert store.document_links(token,[{'target':relative},'Detail page','nested/Detail page',{'target':escape},
            {'target':'outside-link.md'},{'target':'secrets.env'},'source.txt'],**args)==[
                True,marker=='vault',True,False,False,False,False,
            ]
        linked=store.read_document_link(token,relative,wiki=False,**args)
        assert linked['document_path']==str(detail)
        child=linked['document']
        assert store.document_context(child,**args).root==scope
        assert store.read_document_link(child,os.path.relpath(origin,nested),wiki=False,**args)['text']=='# Guide'
        if mobile:
            assert store.read_phone_attachment(child,'plot.png',wiki=True,kind='image',row=row)['width']==4
        else:
            assert store.document_media_path(child,'plot.png',wiki=True)==image
    assert bool(store.vault_files)==(marker=='vault')


@pytest.mark.parametrize('case_alias',[False,True])
def test_home_directory_never_becomes_a_document_scope(tmp_path,monkeypatch,case_alias):
    home=tmp_path/'FixtureHome';home.mkdir()
    (home/'start.md').write_text('# Home')
    checkout=home/'checkout';checkout.mkdir()
    (checkout/'.git').mkdir()
    (checkout/'.git'/'HEAD').write_text('ref: refs/heads/main\n')
    (checkout/'start.md').write_text('# Checkout')
    monkeypatch.setattr(Path,'home',lambda:home)
    spelling=home.with_name('fIXTUREhOME') if case_alias else home
    if case_alias and not spelling.exists():
        pytest.skip('case-insensitive filesystem required for the alternate spelling')
    assert spelling.samefile(home)
    store=ReferenceStore()
    assert 'document' not in clicked_path(str(spelling/'start.md'),store)
    assert 'document' in clicked_path(str(spelling/'checkout'/'start.md'),store)


@pytest.mark.parametrize('spelling',['/System/Volumes/Data','/System/Volumes/dATA'])
def test_macos_data_volume_never_becomes_a_document_scope(spelling):
    path=Path(spelling)
    if not path.is_dir():
        pytest.skip('macOS Data volume spelling required')
    assert path.samefile('/System/Volumes/Data')
    assert root_path(path) is None


@pytest.mark.parametrize('link,wiki',[('[[child#Destination|Jump to section]]',True),
    ('[**Jump to section**](../docs/child.md#section-destination)',False)])
def test_reader_follows_a_heading_and_returns_to_the_same_scroll_position(cockpit,tmp_path,link,wiki):
    parent=str(tmp_path/'parent.md')
    paragraphs='\n\n'.join(f'Paragraph {i} before the link.' for i in range(85))
    destination='Destination' if wiki else 'Section: Destination'
    child='# Child\n\n'+paragraphs+'\n\n## '+destination+'\n\n'+paragraphs
    previews={parent:{'ok':True,'kind':'text','document':'A'*32,'text':
                      '# Parent\n\n'+paragraphs+'\n\n'+link+' [[missing]]\n\n'+paragraphs}}
    js,wait,_=prepare(cockpit,f'[Parent]({parent})',previews,report=parent)
    js("""OrreryConversationSource.Source.prototype.documentLinks=async(document,links)=>({
      available:links.map(link=>link==='child'||link.target==='../docs/child.md')
    });
    OrreryConversationSource.Source.prototype.documentNote=async()=>({
      kind:'text',document:'B'.repeat(32),label:'child.md',text:"""+json.dumps(child)+"""
    });""")
    wait("Boolean(document.querySelector('.conversation-text a[data-local-path]'))")
    js("document.querySelector('.conversation-text a[data-local-path]').click()")
    wait("Boolean(document.querySelector('.markdown-wikilink[href]'))")
    assert js("document.querySelector('.markdown-wikilink[aria-disabled=true]').textContent")=='missing'
    old=js("""(()=>{
        const link=document.querySelector('.markdown-wikilink[href]'),body=link.closest('.conversation-preview-content');
        link.scrollIntoView({block:'center'});
        const saved=body.scrollTop;link.click();return saved;
    })()""")
    assert old>0
    wait("document.querySelector('.conversation-preview-title')?.textContent==='child.md'&&Boolean(document.querySelector('.conversation-preview-markdown h2'))")
    assert js("""(()=>{
      const heading=document.querySelector('.conversation-preview-markdown h2'),body=heading.closest('.conversation-preview-content');
      return heading.textContent==="""+json.dumps(destination)+"""&&Math.abs(heading.getBoundingClientRect().top-body.getBoundingClientRect().top)<2;
    })()""")
    js("document.querySelector('.conversation-preview-back').click()")
    wait("document.querySelector('.conversation-preview-title')?.textContent==='parent.md'&&Boolean(document.querySelector('.markdown-wikilink[href]'))")
    assert abs(js("document.querySelector('.conversation-preview-content').scrollTop")-old)<2
    assert js("!document.querySelector('.conversation-preview-back')")
