/* The QR code of the phone's address, for the ORRERY app: Settings → Phone.
 *
 * One size is enough: version 5-L, byte mode, mask 0, up to 106 bytes. Nothing
 * leaves the page. A longer text gives null, and the address stays readable.
 */
(function(root){
  'use strict';
  var N=37,DATA=108,CHECK=26;
  function matrix(text){
    var bytes=Array.from(new TextEncoder().encode(text)),n=bytes.length;
    if(!n||n>DATA-2)return null;
    /* 4 bits of mode, 8 of length, the bytes, 4 of zeros; then the two fillers */
    var words=[0x40|n>>4];
    for(var i=0;i<n;i++)words.push((i?bytes[i-1]&15:n&15)<<4|bytes[i]>>4);
    words.push((bytes[n-1]&15)<<4);
    for(var fill=0;words.length<DATA;fill++)words.push(fill%2?0x11:0xEC);
    /* Reed-Solomon over GF(256) */
    var exp=[1],log=[];
    for(i=0;i<255;i++){log[exp[i]]=i;exp[i+1]=exp[i]<<1^(exp[i]>127?0x11d:0);}
    function mul(a,b){return a&&b?exp[(log[a]+log[b])%255]:0;}
    var generator=[1];
    for(i=0;i<CHECK;i++){
      var next=generator.concat(0);
      for(var j=0;j<generator.length;j++)next[j+1]^=mul(generator[j],exp[i]);
      generator=next;
    }
    var rest=words.concat(Array(CHECK).fill(0));
    for(i=0;i<DATA;i++){var lead=rest[i];for(j=0;j<=CHECK;j++)rest[i+j]^=mul(generator[j],lead);}
    var all=words.concat(rest.slice(DATA));
    /* the fixed parts */
    var m=Array.from({length:N},function(){return Array(N).fill(null);});
    [[0,0],[0,N-7],[N-7,0]].forEach(function(at){
      for(var a=-1;a<8;a++)for(var b=-1;b<8;b++){
        if(!(m[at[0]+a]&&m[at[0]+a][at[1]+b]!==undefined))continue;
        var ring=Math.max(Math.abs(a-3),Math.abs(b-3));m[at[0]+a][at[1]+b]=ring!==2&&ring!==4;
      }
    });
    for(var a=-2;a<3;a++)for(var b=-2;b<3;b++)m[N-7+a][N-7+b]=Math.max(Math.abs(a),Math.abs(b))!==1;
    for(i=8;i<N-8;i++)m[6][i]=m[i][6]=i%2===0;
    for(i=0;i<15;i++){
      var bit=!!(0x77C4>>i&1);  /* level L, mask 0 */
      m[i<6?i:i<8?i+1:N-15+i][8]=bit;m[8][i<8?N-1-i:i===8?7:14-i]=bit;
    }
    m[N-8][8]=true;
    /* the words, in pairs of columns from the right, up and down in turn */
    var k=0,up=true;
    for(var x=N-1;x>0;x-=2){
      if(x===6)x--;
      for(var step=0;step<N;step++)for(var c=x;c>x-2;c--){
        var y=up?N-1-step:step;if(m[y][c]!==null)continue;
        m[y][c]=!!((all[k>>3]||0)>>(7-k%8)&1)!==((y+c)%2===0);k++;
      }
      up=!up;
    }
    return m;
  }
  /* An image address, black on white with the empty edge that readers need. */
  function image(text){
    var m=matrix(text);if(!m)return null;
    var path='';m.forEach(function(row,y){row.forEach(function(on,x){if(on)path+='M'+(x+4)+' '+(y+4)+'h1v1h-1z';});});
    var size=N+8;
    return 'data:image/svg+xml,'+encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 '+size+' '+size+'" shape-rendering="crispEdges"><path fill="#fff" d="M0 0h'+size+'v'+size+'H0z"/><path d="'+path+'"/></svg>');
  }
  root.OrreryPhoneQr=Object.freeze({matrix:matrix,image:image});
})(typeof window==='undefined'?globalThis:window);
