"""The file preview's Markdown document view (conversation_markdown.js renderDocument).

Runs in node with a minimal DOM that serializes what the renderer built. Every
text reaches it as a text node, so a `<` in the output is always markup the
renderer made itself, never the file's.
"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

MARKDOWN = Path(__file__).resolve().parents[1] / 'conversation_markdown.js'

DOM = r"""
const esc=s=>String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
class Text{constructor(t){this.data=String(t);}get textContent(){return this.data;}html(){return esc(this.data);}}
class Element{
  constructor(tag){this.tag=tag;this.children=[];this.className='';this.dataset={};this.style={};this.attrs={};}
  appendChild(c){this.children.push(c);return c;}
  append(...c){c.forEach(x=>this.appendChild(x));}
  setAttribute(k,v){this.attrs[k]=String(v);}
  addEventListener(){}
  set textContent(t){this.children=[new Text(t)];}
  get childElementCount(){return this.children.filter(child=>child instanceof Element).length;}
  get textContent(){return this.children.map(c=>c.textContent).join('');}
  html(){
    const a=[];if(this.className)a.push(`class="${esc(this.className)}"`);
    for(const k of ['href','target','rel','title','start'])if(this[k]!==undefined&&this[k]!=='')a.push(`${k}="${esc(this[k])}"`);
    for(const [k,v] of Object.entries(this.dataset))a.push(`data-${k}="${esc(v)}"`);
    return `<${this.tag}${a.length?' '+a.join(' '):''}>`+this.children.map(c=>c.html()).join('')+`</${this.tag}>`;
  }
}
globalThis.document={createElement:t=>new Element(t),createElementNS:(_,t)=>new Element(t),createTextNode:t=>new Text(t)};
require(process.argv[1]);
const md=globalThis.OrreryConversationMarkdown;
const show=text=>md.renderDocument(text,new Element('div')).children.map(c=>c.html()).join('\n');
"""


def run(body, *args):
    if shutil.which('node') is None:
        pytest.skip('node is not installed')
    result = subprocess.run(['node', '-e', DOM + body, str(MARKDOWN), *args], capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stderr
    return result.stdout


def html(text):
    return json.loads(run('console.log(JSON.stringify(show(process.argv[2])));', text))


def test_obsidian_callouts_reuse_styles_and_keep_nested_content():
    text = '\n'.join([
        '> [!WARNING]+ **Attention**', '> A safety note.', '>', '> > [!tip]- Inner tip', '> > More detail.',
        '', '> [!summary] Overview', '> Summary text.', '', '> Reference quotation.',
    ])
    result = json.loads(run("""
        const doc=md.renderDocument(process.argv[2],new Element('div'),{obsidian:true});
        const flags=[];
        function walk(node){
          if(node.dataset?.callout)flags.push([node.tag,node.dataset.callout,node.dataset.tone,node.open??null]);
          for(const child of node.children||[])walk(child);
        }
        walk(doc);
        console.log(JSON.stringify({flags,html:doc.html()}));
    """, text))
    assert result['flags'] == [
        ['details', 'warning', 'warning', True], ['details', 'tip', 'tip', False], ['div', 'abstract', 'info', None],
    ]
    assert '<strong>Attention</strong>' in result['html']
    assert '<p>More detail.</p>' in result['html']
    assert '<blockquote><p>Reference quotation.</p></blockquote>' in result['html']


def test_obsidian_comments_and_highlights_leave_literal_code_visible():
    text = '\n'.join([
        '---', 'note: %% YAML value %%', '---', '',
        'Visible %% hidden-in-line %% and ==marked **text**== with `%% literal inline %%`.',
        '', '%%', 'hidden-on-separate-line', '%%', '',
        '```text', '%% literal fence %%', '```', '',
        '    %% literal indent %%', '',
        r'Escaped \%% literal marker and \== regular text.', '', 'Unpaired %% marker.', 'Keep this text.',
    ])
    result = json.loads(run("""
        const doc=md.renderDocument(process.argv[2],new Element('div'),{obsidian:true});
        console.log(JSON.stringify(doc.html()));
    """, text))
    assert 'hidden-in-line' not in result and 'hidden-on-separate-line' not in result
    assert '<mark class="markdown-highlight">marked <strong>text</strong></mark>' in result
    for literal in ('%% YAML value %%', '%% literal inline %%', '%% literal fence %%',
                    '%% literal indent %%', '%% literal marker', '== regular text', 'Unpaired %% marker.', 'Keep this text.'):
        assert literal in result
    assert 'hidden-in-line' in html(text) and 'markdown-highlight' not in html(text)


def test_local_document_embeds_capture_dimensions_and_pdf_page():
    source = '\n'.join([
        '![[file.png|300]]', '![[figure.jpg|300x200]]', '![Alt](<../chart one.png>)',
        '![[a clip.mov]]', '![[paper.pdf#page=5&rect=1,2,3,4|Paper, p. 5]]', '![](paper.pdf)', '![[another note]]',
        '![remote](https://example.invalid/image.png)', '`![[quoted.png]]`', '\\![[escaped.png]]',
        '```md', '![[fenced.png]]', '```',
    ])
    entries = json.loads(run("""
        const embeds=[];
        md.renderDocument(process.argv[2],new Element('div'),{media:embed=>{
          embeds.push(embed);return new Element('span');
        }});
        console.log(JSON.stringify(embeds));
    """, source))
    assert [(x['target'], x['kind'], x['width'], x['height'], x['page']) for x in entries] == [
        ('file.png', 'image', 300, None, None),
        ('figure.jpg', 'image', 300, 200, None),
        ('../chart one.png', 'image', None, None, None),
        ('a clip.mov', 'video', None, None, None),
        ('paper.pdf', 'pdf', None, None, '5'),
        ('paper.pdf', 'pdf', None, None, None),
        ('another note', None, None, None, None),
    ]
    assert entries[4]['alt'] == 'Paper, p. 5'
    assert [x['wiki'] for x in entries] == [True, True, False, True, True, False, True]


def test_blocks_are_drawn():
    out = html('# Title\n\nA paragraph\nnext line.\n\n## Section ##\n\n- one\n- two\n  - nested\n\n3. three\n4. four\n\n'
               '> quoted **bold**\n\n---\n\n```py\nx = 1 < 2\n```\n\n    indented code\n\n- [ ] todo\n- [x] done\n')
    assert out.split('\n')[:3] == ['<h1 class="markdown-heading">Title</h1>', '<p>A paragraph', 'next line.</p>']
    assert '<h2 class="markdown-heading">Section</h2>' in out
    assert '<ul><li>one</li>\n<li>two' not in out                    # one element per block
    assert '<ul><li>one</li><li>two<ul><li>nested</li></ul></li></ul>' in out
    assert '<ol start="3"><li>three</li><li>four</li></ol>' in out
    assert '<blockquote><p>quoted <strong>bold</strong></p></blockquote>' in out
    assert '<hr></hr>' in out
    assert '<pre class="markdown-code" data-language="py"><code>x = 1 &lt; 2</code></pre>' in out
    assert '<pre class="markdown-code"><code>indented code</code></pre>' in out
    assert ('<ul><li class="markdown-task" data-checked="false"><span class="markdown-task-box">☐ </span>todo</li>'
            '<li class="markdown-task" data-checked="true"><span class="markdown-task-box">☑ </span>done</li></ul>') in out


def test_inline_marks_are_drawn():
    out = html('Use `a <b>` and **strong** and *em* and _em2_ and ~~gone~~ and snake_case_name and \\*literal\\*.')
    assert out == ('<p>Use <code>a &lt;b&gt;</code> and <strong>strong</strong> and <em>em</em> and <em>em2</em>'
                   ' and <del>gone</del> and snake_case_name and *literal*.</p>')


def test_a_table_is_drawn_with_inline_marks_in_cells():
    out = html('| Name | Value |\n|:-----|------:|\n| `a` | **1** |\n| b |\n')
    assert '<th>Name</th><th>Value</th>' in out
    assert '<td><code>a</code></td><td><strong>1</strong></td>' in out
    assert '<td>b</td><td></td>' in out                              # a short row is padded
    assert 'title="Copy Markdown"><svg>' in out


def test_front_matter_stays_text():
    out = html('---\ntitle: Note\ntags: [a]\n---\n# Body\n')
    assert out.split('\n')[0] == '<pre class="markdown-code markdown-front-matter"><code>---'
    assert '<h1 class="markdown-heading">Body</h1>' in out


def test_obsidian_properties_render_flat_values_lists_and_wikilinks():
    source = """---
up: "[[Guide#Start|Read this]]"
date: 2026-09-10
count: 4.5
reviewed: true
tags:
  - optics
  - image/test
aliases: ["one, two", 'reader''s note', 7] # comment
example: '<img src="https://example.test/never">'
---
# Body"""
    output = run("""
        const doc=md.renderDocument(process.argv[2],new Element('div'),{obsidian:true,wikiLink:link=>{
          const node=new Element('a');
          node.dataset.target=link.target;node.dataset.heading=link.heading;node.textContent=link.label;
          return node;
        }});
        console.log(doc.html());
    """, source)
    assert '<section class="markdown-properties">' in output
    assert '<a data-target="Guide" data-heading="Start">Read this</a>' in output
    assert '<dt>date</dt><dd><span>2026-09-10</span>' in output
    assert '<dt>count</dt><dd><span>4.5</span>' in output
    assert '<dt>reviewed</dt><dd><span>true</span>' in output
    assert '<span class="markdown-property-tag">optics</span>' in output
    assert '<span class="markdown-property-tag">image/test</span>' in output
    assert '>one, two</span>' in output and ">reader's note</span>" in output
    assert '<img ' not in output and '&lt;img ' in output
    assert '<h1 class="markdown-heading">Body</h1>' in output
    assert 'markdown-front-matter' not in output


@pytest.mark.parametrize('unsupported', [
    'value: "unclosed', 'value: [a, [b, c]]', 'value: [a, b', 'value: |\n  line',
    'value:\n  nested: map', 'value: &anchor text', 'value: a\nvalue: b', 'value: a: b',
])
def test_unsupported_obsidian_properties_keep_the_entire_source(unsupported):
    front_matter = f'---\nvalid: other\n{unsupported}\n---'
    output = run("""
        const doc=md.renderDocument(process.argv[2],new Element('div'),{obsidian:true});
        console.log(doc.children[0].className);
        console.log(doc.children[0].textContent);
    """, front_matter + '\n# Body')
    assert output.rstrip() == f'markdown-code markdown-front-matter\n{front_matter}'


@pytest.mark.parametrize('source', [
    '<script>alert(1)</script>',
    '<img src=x onerror=alert(1)>',
    '<a href="javascript:alert(1)">x</a>',
    '<svg onload=alert(1)></svg>',
    '<iframe src="https://example.com"></iframe>',
])
def test_raw_html_is_text(source):
    out = html(source + '\n\nafter')
    expected = source.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')
    if 'https://example.com' in expected:
        expected = expected.replace('https://example.com', '<a href="https://example.com/" target="_blank" rel="noopener noreferrer" title="https://example.com/">https://example.com</a>')
    assert out == '<p>' + expected + '</p>\n<p>after</p>'


@pytest.mark.parametrize('target', [
    'javascript:alert%281%29', 'JaVaScRiPt:void0', 'data:text/html,x', 'vbscript:x', 'file:///etc/passwd',
    'other.md', '../secret.md', '#anchor', '//example.com/x',
])
def test_an_unsafe_or_relative_link_is_not_a_link(target):
    out = html(f'[label]({target})')
    assert '<a' not in out
    assert out == f'<p><span class="markdown-link-text" title="{target}">label</span></p>'


def test_link_destinations_with_balanced_and_escaped_parentheses():
    out=html(r'[Wiki](https://example.com/Article_(a(b))) [Escaped](https://example.com/Article_\(a\) "Title")')
    assert 'href="https://example.com/Article_(a(b))"' in out and '>Wiki</a>' in out
    assert 'href="https://example.com/Article_(a)"' in out and '>Escaped</a>' in out
    assert '>Broken</a>' not in html('[Broken](https://example.com/Article_(a)')
    assert '<a ' not in html('[label](javascript:alert(1))')


def test_safe_links_open_in_a_new_tab_without_referrer():
    out = html('[site](https://example.com/a?b=1) <https://example.org> [mail](mailto:a@example.com)')
    assert '<a href="https://example.com/a?b=1" target="_blank" rel="noopener noreferrer" title="https://example.com/a?b=1">site</a>' in out
    assert '<a href="https://example.org/" target="_blank" rel="noopener noreferrer" title="https://example.org/">https://example.org</a>' in out
    assert '<a href="mailto:a@example.com"' in out


@pytest.mark.parametrize('target', [
    'https://example.com/x.png?cache=42',
    'https://example.com/drawing.SVG',
    'http://example.com/resize?format=jpg',
    'https://example.com/image',
    'https://i.ytimg.com/vi/fixture/hqdefault.jpg',
    'https://www.youtube.com/s/desktop/logo.png',
])
def test_markdown_projection_keeps_remote_images_as_inert_links(target):
    result = json.loads(run("""
        const [message,documentHost]=['render','renderDocument'].map(method=>{
          const host=new Element('div');md[method]('![chart]('+process.argv[2]+')',host);return host;
        });
        const link=documentHost.children[0].children[0];
        console.log(JSON.stringify({
          message:message.html(),
          document:documentHost.html(),
          link:link.href,
          remoteImageAlt:link.dataset.markdownRemoteImage
        }));
    """, target))
    assert '<img' not in result['message'] and '<img' not in result['document']
    assert result['link'] == target
    assert result['remoteImageAlt'] == 'chart'


def test_youtube_video_pages_stay_links():
    for target in ('https://www.youtube.com/watch?v=1', 'https://m.youtube.com/shorts/1', 'http://youtu.be/1'):
        out = html(f'![chart]({target})')
        assert f'href="{target}"' in out and 'data-markdownRemoteImage' not in out
    assert html('![](local.png)') == '<p><span class="markdown-image" title="local.png">[image]</span></p>'


@pytest.mark.parametrize('target', ['/fixture/plot.png', '~/fixture/Plot (draft).JPEG', '/fixture/plot.gif', '/fixture/plot.webp'])
def test_local_raster_images_start_as_preview_links(target):
    out = html(f'![<b>chart</b>](<{target}>)')
    assert ('href="#" title="Preview '+target+'" data-localPath="'+target+'" '
            'data-markdownImage="&lt;b&gt;chart&lt;/b&gt;"') in out
    assert '&lt;b&gt;chart&lt;/b&gt; · ' + target in out
    assert '<img' not in out and '<b>' not in out


@pytest.mark.parametrize('target', ['//example.com/x.png', 'file:///fixture/x.png', 'data:image/png,x', '/fixture/x.svg'])
def test_unsupported_image_targets_cannot_request_a_preview(target):
    out = html(f'![chart]({target})')
    mark = f' data-demoPathValue="{target}"' if target.startswith('/fixture/') else ''
    assert out == f'<p><span class="markdown-image" title="{target}"{mark}>[image: chart]</span></p>'


def test_deep_nesting_and_unclosed_marks_stay_bounded():
    out = html('>' * 50 + ' deep\n\n' + '**' * 5000 + '\n\n' + '`' * 3001 + '\n\n' + '*a' * 20000)
    assert out.count('<blockquote>') == 8                             # then text
    assert '&gt;' in out


def test_a_large_file_renders_quickly():
    body = r"""
const parts=[];
for(let i=0;i<1400;i++)parts.push('## Section '+i+'\n\nSome *text* with `code` and a [link](https://example.com/'+i+').\n\n- a\n- b\n\n| x | y |\n|---|---|\n| 1 | 2 |\n');
const text=parts.join('\n').slice(0,131072);
const t=process.hrtime.bigint();show(text);const ms=Number(process.hrtime.bigint()-t)/1e6;
const worst=('*a _b `c [d '.repeat(12000)).slice(0,131072);
const t2=process.hrtime.bigint();show(worst);const ms2=Number(process.hrtime.bigint()-t2)/1e6;
console.log(JSON.stringify({bytes:text.length,ms,worst:ms2}));
"""
    result = json.loads(run(body))
    assert result['bytes'] > 100000
    assert result['ms'] < 1000 and result['worst'] < 1000, result


def test_the_conversation_table_rendering_is_unchanged():
    out = json.loads(run("const h=new Element('div');md.render('a <b>\\n| x | y |\\n|---|---|\\n| **1** | 2 |\\n',h);"
                         "console.log(JSON.stringify(h.children.map(c=>c.html()).join('')));"))
    assert out.startswith('<span>a &lt;b&gt;\n</span><div class="conversation-table">')
    assert '<td>**1**</td>' in out                                    # cells stay text in the conversation


# In the cockpit: a .md file preview, its Source switch, and other text files.
import sys  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_conversation_review_regressions import cockpit  # noqa: E402,F401

SAMPLE = ('# Generated note\n\n| Step | State |\n|---|---|\n| build | **ok** |\n\n'
          '<img src=https://example.test/never onerror="window.pwned=1">\n\n'
          '[bad](javascript:void0) [good](https://example.com/)\n')


def open_preview(js, wait, label, text=SAMPLE):
    js("""window.previewRequests=[];OrreryConversationSource.Source.prototype.reference=async(ref,options)=>{
      previewRequests.push(ref);return {ok:true,kind:'text',text:""" + json.dumps(text) + """};};
      OrreryConversationSource.Source.prototype.read=async()=>({mode:'cursor',events:[{id:'artifacts',kind:'tool',role:'assistant',text:'functions.exec',
        references:[{id:'A'.repeat(32),label:""" + json.dumps(label) + """,kind:'file'}]}],before:'file:0',after:'file:1',has_older:false});
      conversationView.close();conversationView.open();""")
    wait("document.querySelector('.conversation-file')!==null")
    js("document.querySelector('.conversation-file').click()")
    wait("document.querySelector('.conversation-preview-content').textContent.includes('Generated note')")


def test_a_markdown_preview_is_a_document_with_a_source_switch(cockpit):  # noqa: F811
    js, wait, client, requests, enable = cockpit
    enable(mode='cursor', count=2)
    open_preview(js, wait, 'NOTES.md')
    body = "document.querySelector('.conversation-preview-content')"
    assert js(body + ".querySelector('h1').textContent") == 'Generated note'
    assert js(body + ".querySelector('td strong').textContent") == 'ok'
    assert js(body + ".querySelectorAll('img,script,iframe,[onerror]').length") == 0
    assert js(body + ".textContent.includes('<img src=https://example.test/never')")
    assert js("window.pwned===undefined")
    assert js(body + ".querySelectorAll('a').length") == 2
    assert js(body + ".querySelector('a').rel") == 'noopener noreferrer'
    assert js(body + ".querySelector('a').target") == '_blank'
    table_copy = "document.querySelector('.conversation-table-copy')"
    assert js(table_copy + ".textContent") == ''
    assert js(table_copy + ".title") == js(table_copy + ".getAttribute('aria-label')") == 'Copy Markdown'
    assert js(table_copy + ".querySelector('svg').getAttribute('aria-hidden')") == 'true'
    js("window.tableCopied=null;Object.defineProperty(navigator,'clipboard',"
       "{value:{writeText:async text=>tableCopied=text},configurable:true});" + table_copy + ".click()")
    wait("document.querySelector('.conversation-table [role=status]').textContent==='Markdown copied'")
    assert js("tableCopied") == '| Step | State |\n|---|---|\n| build | **ok** |\n'
    assert js(table_copy + ".textContent") == ''
    source = "document.querySelector('.conversation-preview-source')"
    assert js(source + ".getAttribute('aria-pressed')") == 'false'
    js(source + ".click()")
    assert js(body + ".querySelector('.conversation-preview-text').textContent.startsWith('# Generated note')")
    assert js(body + ".querySelector('h1')") is None
    assert js(source + ".getAttribute('aria-pressed')") == 'true'
    # The reader keeps the choice for the next .md it opens, then switches back.
    js("document.querySelector('.conversation-file').click()")
    wait("document.querySelector('.conversation-preview-source')!==null&&previewRequests.length===2")
    wait(body + ".querySelector('.conversation-preview-text')!==null")
    js(source + ".click()")
    assert js(body + ".querySelector('h1').textContent") == 'Generated note'


@pytest.mark.parametrize(('theme', 'label'), [('dark', 'notes.md'), ('light', 'notes.markdown')])
def test_markdown_fills_its_pane_and_keeps_inner_scroll(cockpit, theme, label):
    js, wait, client, _, enable = cockpit
    enable(mode='cursor', count=2)
    js("OrreryColorTheme.setPreference(" + json.dumps(theme) + ")")
    table = '\n'.join('| ' + ' | '.join(row) + ' |' for row in [
        ['Column ' + str(i) for i in range(16)], ['---'] * 16, ['Measurement'] * 16,
    ])
    contents = '# Generated note\n\n' + table + '\n\n- A list item\n\n```sh\npython run.py\n```\n\n'
    contents += ('## Follow up\n\nKeep the preview open while reading.\n\n') * 40
    open_preview(js, wait, label, contents)
    result = js("""(() => {
        const preview = document.querySelector('.conversation-preview');
        const pane = preview.parentElement;
        const box = preview.querySelector('.conversation-preview-content');
        const scroll = preview.querySelector('.conversation-table-scroll');
        const bounds = node => ['left','right','top','bottom'].map(key => node.getBoundingClientRect()[key]);
        const reference = document.createElement('p');
        reference.className = 'conversation-text';
        const code = reference.appendChild(document.createElement('code'));
        box.appendChild(reference);
        const family = node => getComputedStyle(node).fontFamily;
        const proseFont = family(reference), codeFont = family(code);
        reference.remove();
        scroll.scrollLeft = scroll.scrollWidth;
        box.scrollTop = box.scrollHeight;
        return {
            full: bounds(pane).every((value, index) => value === bounds(preview)[index]),
            threadHidden: getComputedStyle(pane.querySelector('.conversation-thread')).visibility === 'hidden',
            vertical: box.scrollTop > 0,
            horizontal: scroll.scrollLeft > 0 && box.scrollWidth === box.clientWidth,
            blocks: !!box.querySelector('li') && box.querySelector('pre code').textContent === 'python run.py',
            fonts: [...box.querySelectorAll('p, h1, h2, li, th, td')].every(node => family(node) === proseFont)
                && family(box.querySelector('pre code')) === codeFont && codeFont !== proseFont,
        };
    })()""")
    assert all(result.values()), result
    js("document.querySelector('.conversation-table-copy').focus()")
    client.call('Input.dispatchKeyEvent', type='keyDown', key='Escape', code='Escape', windowsVirtualKeyCode=27)
    client.call('Input.dispatchKeyEvent', type='keyUp', key='Escape', code='Escape', windowsVirtualKeyCode=27)
    wait("document.querySelector('.conversation-preview').hidden")
    assert js("document.activeElement.matches('.conversation-scroll')")
    assert js("getComputedStyle(document.querySelector('.conversation-thread')).visibility") == 'visible'


def test_markdown_callout_folds_and_source_shows_comments(cockpit):
    js, wait, _, _, enable = cockpit
    enable(mode='cursor', count=2)
    text = ('# Generated note\n\n> [!tip]- Folded tip\n> ==Highlighted text==.\n> [[#Destination]]\n\n'
            '> [!warning]+ Warning\n> Visible warning.\n\n## Destination\n\n%% Private comment %%')
    open_preview(js, wait, 'notes.md', text)
    state = js("""(() => {
        const tip=document.querySelector('details[data-callout=tip]');
        const warning=document.querySelector('details[data-callout=warning]');
        return [tip.open,warning.open,getComputedStyle(tip).backgroundColor!==getComputedStyle(warning).backgroundColor];
    })()""")
    assert state == [False, True, True]
    assert not js("document.querySelector('.conversation-preview-markdown').textContent.includes('Private comment')")
    js("document.querySelector('details[data-callout=tip] summary').click()")
    assert js("document.querySelector('details[data-callout=tip]').open&&document.querySelector('mark').getBoundingClientRect().height>0")
    js("document.querySelector('.markdown-wikilink[href]').click()")
    wait("Boolean(document.querySelector('.conversation-preview-back'))")
    js("document.querySelector('.conversation-preview-back').click()")
    wait("!document.querySelector('.conversation-preview-back')&&document.querySelector('details[data-callout=tip]')?.open")
    js("document.querySelector('.conversation-preview-source').click()")
    assert js("document.querySelector('.conversation-preview-text').textContent.includes('%% Private comment %%')")


@pytest.mark.parametrize('label', ['notes.txt', 'page.html', 'README.md.txt'])
def test_other_text_files_stay_plain_text(cockpit, label):  # noqa: F811
    js, wait, client, requests, enable = cockpit
    enable(mode='cursor', count=2)
    open_preview(js, wait, label)
    assert js("document.querySelector('.conversation-preview-text').textContent.startsWith('# Generated note')")
    assert js("document.querySelector('.conversation-preview-source')") is None
    assert js("document.querySelectorAll('.conversation-preview-content h1,.conversation-preview-content img').length") == 0


# Review r1: one long line must not make a block or inline pattern backtrack
# over itself (a 128 KiB '#' line with spaces took 35.6 s and froze the tab).
LONG_LINES = {
    'heading-spaces': "'# a'+' '.repeat(N)+'b'",
    'heading-after-paragraph': "'para\\n# a'+' '.repeat(N)+'b'",
    'heading-tabs': "'# a'+'\\t'.repeat(N)+'b'",
    'fence-backtick': "'```'+' '.repeat(N)+'`'",
    'fence-tilde': "'~~~'+' '.repeat(N)+'`'",
    'rule-spaces': "'- - -'+' '.repeat(N)+'x'",
    'item-spaces': "'-'+' '.repeat(N)+'x'",
    'quote-spaces': "'>'+' '.repeat(N)+'x'",
    'table-pipes': "'|'.repeat(N)+'\\n|---|\\n'",
    'brackets': "'['.repeat(N)",
    'image-brackets': "'!['.repeat(N/2)",
    'link-unclosed': "'[a]('.repeat(N/4)",
    'stars': "'**'+'a '.repeat(N/2)",
    'backticks': "'`a'.repeat(N/2)",
    'autolink': "'<https://'.repeat(N/9)",
}


@pytest.mark.parametrize('name', list(LONG_LINES))
def test_one_long_line_renders_in_linear_time(name):
    result = json.loads(run(
        'const N=131060;const text=(' + LONG_LINES[name] + ');'
        'const s=process.hrtime.bigint();show(text);'
        'console.log(JSON.stringify({chars:text.length,ms:Number(process.hrtime.bigint()-s)/1e6}));'))
    assert result['chars'] > 60000
    assert result['ms'] < 1000, (name, result)


def test_a_badge_is_a_link_labelled_with_its_image():
    out = html('[![CI](https://img.example/status) passing](https://example.com/repo) after')
    assert out == ('<p><a href="https://example.com/repo" target="_blank" rel="noopener noreferrer" title="https://example.com/repo">'
                   '<span class="markdown-image" title="https://img.example/status" data-markdownRemoteImage="CI" '
                   'data-markdownRemoteSrc="https://img.example/status">[image: CI]</span> passing</a> after</p>')


def test_a_link_inside_a_link_label_stays_text():
    out = html('[a <https://x.example> [b](https://z.example)](https://y.example)')
    # A label ends at its first `]`; its URLs stay text, never nested links.
    assert out == ('<p><a href="https://z.example/" target="_blank" rel="noopener noreferrer" title="https://z.example/">'
                   'a &lt;https://x.example&gt; [b</a>](<a href="https://y.example/" target="_blank" rel="noopener noreferrer" title="https://y.example/">https://y.example</a>)</p>')


def test_links_after_many_unmatched_brackets_still_work():
    out = html('[' * 3000 + ' [x](https://a.example) ](nope) [y](https://b.example)')
    assert out.count('<a ') == 2
    assert 'href="https://a.example/"' in out and 'href="https://b.example/"' in out


def test_a_heading_with_closing_hashes_and_a_hashtag():
    assert html('## Title ##') == '<h2 class="markdown-heading">Title</h2>'
    assert html('# C#') == '<h1 class="markdown-heading">C#</h1>'
    assert html('#tag') == '<p>#tag</p>'
    assert html('#') == '<h1 class="markdown-heading"></h1>'
    assert html('```js title="x"\ncode\n```') == '<pre class="markdown-code" data-language="js"><code>code</code></pre>'
    assert html('``` `not a fence`') == '<p>``` <code>not a fence</code></p>'


def test_a_table_with_short_delimiter_cells_is_drawn():
    # GFM: one or more hyphens per delimiter cell; |:--|--:| is common in hand-written tables.
    out = html('| Month | Sales |\n|:--|-:|\n| Jan | 12 |\n')
    assert '<th>Month</th><th>Sales</th>' in out and '<td>Jan</td><td>12</td>' in out
    assert html('| a | b |\n|:|:|\n') == '<p>| a | b |\n|:|:|</p>'          # no hyphen, no table
