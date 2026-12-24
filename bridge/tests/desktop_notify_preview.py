"""Render both real agent-card layouts with simulated desktop permissions."""
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import re
from urllib.parse import parse_qs, urlsplit

BRIDGE = Path(__file__).resolve().parents[1]


def preview_html(*, light=False, blocked=False):
    source = (BRIDGE / 'cockpit.html').read_text()
    css = source.split('<style>', 1)[1].split('</style>', 1)[0]
    root = re.search(r':root\s*\{[^}]*\}', css)[0]
    card_css = '.agent-detail{' + css.split('  .agent-detail{', 1)[1].split('  /* ── terminal', 1)[0]
    renderer = ('const switchableAgent=()=>null;const AGENT_DETAIL_HARNESSES=' + source.split('const AGENT_DETAIL_HARNESSES=', 1)[1]
                .split('function positionAgentDetail(', 1)[0])
    escape = re.search(r'^function esc\(s\).*', source, re.MULTILINE)[0]
    core = (BRIDGE / 'theme_core.js').read_text()
    theme = (BRIDGE / 'theme_light.css').read_text()
    permission = '"denied"' if blocked else '"granted"'
    document = '''<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Desktop notification preview</title>
<style>''' + root + card_css + theme + '''
*{box-sizing:border-box}
body{margin:0;padding:24px;background:var(--bg);color:var(--ink);font:13px var(--mono)}
nav{margin-bottom:20px;display:flex;flex-wrap:wrap;gap:14px}
a{color:var(--amber)}
main{display:flex;align-items:flex-start;gap:22px;flex-wrap:wrap}
main>.agent-detail{position:relative}
#mailRail{width:min(250px,100%);position:relative}
</style>
<nav><a href="/">Dark</a><a href="/?theme=light">Light</a>
<a href="/?blocked=1">Permission denied</a></nav>
<main><div class="agent-detail" id="fixture" data-agent="FixtureAgent"></div>
<section id="mailRail"><div class="agent-detail" data-mini-dock id="dock"></div></section></main>
<script>''' + core + '\n' + escape + '\n' + renderer + '''
const permissionApi=68,loadPermissionApi=async()=>permissionApi;
updateDesktopNotifyGeneration('a'.repeat(32));
const previewPermission=''' + permission + ''';
const detailAnchor=document.querySelector('#fixture'),dock=document.querySelector('#dock');
const agent={name:'FixtureAgent',harness_kind:'codex',model_id:'fixture-model',effort:'high',
  running:true,category:'agent',annot:{role:'Review'},ctx_used:29,ctx_window_tokens:128000,
  decode_tps:120,decode_avg_tps:95,decode_source:'request',cwd:'/workspace/review'};
const state={ok:true,reply:false,finished:true};
window.__TAURI__={window:{getCurrentWindow:()=>({label:'main'})},notification:{
  isPermissionGranted:async()=>previewPermission==='granted',
  requestPermission:async()=>previewPermission,
  sendNotification:()=>{},
}};
window.fetch=async(url,options)=>{
  if(!url.startsWith('/api/desktop-notify'))throw Error('Unexpected preview request');
  if(options.method==='POST')Object.assign(state,JSON.parse(options.body));
  return {ok:true,json:async()=>({...state})};
};
function showAgentDetail(){
  const detail=agentDetailModel(agent,null,[],permissionApi);
  detailAnchor.innerHTML=agentDetailHTML(detail);
  dock.innerHTML=agentDetailHTML(detail,true);
}
document.querySelector('main').addEventListener('click',event=>{
  const key=event.target.closest('[data-desktop-notify]')?.dataset.desktopNotify;
  if(key)void saveDesktopNotify(agent.name,key);
});
''' + ('''
document.documentElement.dataset.colorTheme='light';
for(const [key,value] of Object.entries(OrreryThemeCore.deriveWarmPaperLightTheme().cssVariables))
  document.documentElement.style.setProperty(key,value);
''' if light else '') + '''
showAgentDetail();
void loadDesktopNotify(agent.name).then(()=>{
  if(previewPermission==='denied')return saveDesktopNotify(agent.name,'reply');
});
</script></html>'''
    return document.encode('utf-8')


class PreviewHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        url = urlsplit(self.path)
        if url.path != '/':
            self.send_error(404)
            return
        options = parse_qs(url.query)
        body = preview_html(light=options.get('theme') == ['light'], blocked=options.get('blocked') == ['1'])
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == '__main__':
    with HTTPServer(('127.0.0.1', 0), PreviewHandler) as server:
        print(f'Open http://127.0.0.1:{server.server_port}/', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
