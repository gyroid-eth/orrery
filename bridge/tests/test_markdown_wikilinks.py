"""Scoped document navigation and Reader scroll restoration."""
import asyncio
import json
import unicodedata

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from PIL import Image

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
    assert store.read_document_link(token,'paper.pdf')=={
        'kind':'pdf','mime':'application/pdf','label':'paper.pdf',
    }
    assert store.read_document_link(token,'release.json')['text']=='Dotted note'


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
