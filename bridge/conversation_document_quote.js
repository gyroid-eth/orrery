/* Pure document quote formatting for the cockpit and Phone Reader. */
(function(root){
  'use strict';

  const replyMarker=' | Reply: ';
  const quoteField=text=>JSON.stringify(text).replace(/[|\p{Cc}\p{Cs}\u2028\u2029\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]/gu,
    character=>'\\u'+character.charCodeAt(0).toString(16).padStart(4,'0'));

  function formatQuote({agent,path,heading,text,shortened=false},reply){
    if(!text.trim())return null;
    const encoder=new TextEncoder(),size=value=>encoder.encode(value).length;
    const title='Reference: '+agent+' · document | File: '+quoteField(path)+
      (heading?' | Heading: '+quoteField(heading):'')+' | Quote: ';
    const limit=4096-size(reply);
    const complete=title+quoteField(text)+(shortened?' (shortened)':'')+replyMarker;
    if(size(complete)<=limit)return {prefix:complete,text,shortened};
    const characters=[...text];
    let left=1,right=Math.min(characters.length,4096),result=null;
    while(left<=right){
      const length=Math.floor((left+right)/2);
      const clipped=characters.slice(0,length).join('');
      const candidate=title+quoteField(clipped)+' (shortened)'+replyMarker;
      if(size(candidate)>limit)right=length-1;
      else{result={prefix:candidate,text:clipped,shortened:true};left=length+1;}
    }
    return result;
  }

  root.OrreryDocumentQuote=Object.freeze({formatQuote});
})(typeof window==='undefined'?globalThis:window);
