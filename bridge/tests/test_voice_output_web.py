from test_voice_follow import run


def test_output_changes():
    run("outputs", """
      const out=(deviceId,label='',groupId='')=>({kind:'audiooutput',deviceId,label,groupId});
      const ears=out('default','Headphones','a'),speaker=out('default','Speakers','b');
      const lost=window.voiceOutputLost;
      assert.equal(lost([ears],[speaker]),true);
      assert.equal(lost([speaker],[ears]),false);
      assert.equal(lost([speaker],[ears,out('usb')]),false);
      assert.equal(lost([out('usb')],[out('usb'),out('bt')]),false);
      assert.equal(lost([ears],[ears,{kind:'audioinput'},{kind:'videoinput'}]),false);
      assert.equal(lost([out(''),out('')],[out('')]),true);
      assert.equal(lost([out('default','','a')],[out('default','','b')]),true);
      assert.equal(lost([ears,out('usb')],[ears]),false);
      let devices=[out('usb')],change;
      Object.assign(navigator.mediaDevices,{
        enumerateDevices:async()=>devices,
        addEventListener:(name,fn)=>{assert.equal(name,'devicechange');change=fn}
      });
      window.watchVoiceOutput(()=>{get('voicePlay').dataset.lost='yes'},new AbortController().signal);
      await settle();
      devices=[];await change();await settle();
      assert.equal(get('voicePlay').dataset.lost,'yes');
    """)


def test_call_waits_for_resume(monkeypatch):
    import test_voice_follow as voice
    setup = """
      let devices=[{kind:'audiooutput',deviceId:'usb'}],change,suspended=false;
      Object.assign(navigator.mediaDevices,{
        enumerateDevices:async()=>devices,
        addEventListener:(name,fn)=>{change=fn}
      });
      AudioContext.prototype.suspend=async()=>{suspended=true};
      AudioContext.prototype.resume=async()=>{suspended=false};
    """
    monkeypatch.setattr(voice, 'HARNESS', voice.HARNESS.replace("require('./voice_ui.js');", setup+"require('./voice_ui.js');"))
    run("disconnect", """
      await settle();
      devices=[];await change();await settle();
      assert.equal(get('voiceStatus').textContent,'Paused');
      assert.equal(suspended,true);assert.equal(track.enabled,false);
      click('Play');await settle();
      assert.equal(suspended,false);assert.equal(track.enabled,true);
      assert.notEqual(get('voiceStatus').textContent,'Paused');
    """)


def test_mac_app_leaves_output_to_native_handler(monkeypatch):
    import test_voice_follow as voice
    setup = """
      window.__TAURI__={};navigator.platform='MacIntel';
      let watched=false;
      navigator.mediaDevices.enumerateDevices=async()=>[];
      navigator.mediaDevices.addEventListener=()=>{watched=true};
    """
    monkeypatch.setattr(voice, 'HARNESS', voice.HARNESS.replace("require('./voice_ui.js');", setup+"require('./voice_ui.js');"))
    run("mac", "assert.equal(watched,false);")
