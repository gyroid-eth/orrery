"""Scoped document navigation and Reader scroll restoration."""
import asyncio
import json
import unicodedata

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

import orrery_backend as backend
from conversation_preview import ReferenceStore, clicked_path
from test_conversation_review_regressions import cockpit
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
            links=['same',normalized,'folder/same','missing',str(outsider),'../../outside','symlink']
            async with client.post('/note',json={'document':token,'links':links}) as response:
                body=await response.json()
                assert body['available']==[True,True,True,False,False,False,False]
            for target,expected in [('same','Closest note'),('folder/same','Vault duplicate'),(normalized,'# Guide')]:
                async with client.post('/note',json={'document':token,'target':target}) as response:
                    data=await response.json()
                    assert response.status==200 and data['text']==expected and data['document']!=token
            for target in ('missing','../../outside',str(outsider),'symlink','https://fixture.invalid/note'):
                async with client.post('/note',json={'document':token,'target':target}) as response:
                    assert response.status==400 and (await response.json())['error']=='preview_not_found'

    asyncio.run(check())


def test_reader_follows_a_heading_and_returns_to_the_same_scroll_position(cockpit,tmp_path):
    parent=str(tmp_path/'parent.md')
    paragraphs='\n\n'.join(f'Paragraph {i} before the link.' for i in range(85))
    child='# Child\n\n'+paragraphs+'\n\n## Destination\n\n'+paragraphs
    previews={parent:{'ok':True,'kind':'text','document':'A'*32,'text':
                      '# Parent\n\n'+paragraphs+'\n\n[[child#Destination|Jump to section]] [[missing]]\n\n'+paragraphs}}
    js,wait,_=prepare(cockpit,f'[Parent]({parent})',previews,report=parent)
    js("""OrreryConversationSource.Source.prototype.documentLinks=async(document,links)=>({
      available:links.map(link=>link==='child')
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
      return heading.textContent==='Destination'&&Math.abs(heading.getBoundingClientRect().top-body.getBoundingClientRect().top)<2;
    })()""")
    js("document.querySelector('.conversation-preview-back').click()")
    wait("document.querySelector('.conversation-preview-title')?.textContent==='parent.md'&&Boolean(document.querySelector('.markdown-wikilink[href]'))")
    assert abs(js("document.querySelector('.conversation-preview-content').scrollTop")-old)<2
    assert js("!document.querySelector('.conversation-preview-back')")
