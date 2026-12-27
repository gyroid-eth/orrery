const assert=require('node:assert/strict');
require('../conversation_document_quote.js');
const api=globalThis.OrreryDocumentQuote;
for(const [ext,label] of [['pdf','PDF'],['PPTX','PowerPoint preview'],['docx','Word preview']]){
  for(const kind of ['area','text']){
    const heading='PDF '+kind+' · page 2 · TeX location unverified';
    const note={agent:'Fixture',path:'example.'+ext,heading,text:'excerpt',comment:'edit'};
    const bundle=api.formatDesktopNoteBundle({agent:note.agent,quotes:[note]});
    for(const body of [api.formatPins({notes:[note]}).body,bundle.inline,bundle.text,api.formatQuote(note,'edit').prefix]){
      assert.ok(body.includes(JSON.stringify(label+' '+kind+' · page 2')),body);
    }
    assert.equal(note.heading,heading);
  }
}
