/* Multi-machine remote agents roster module hook.
 *
 * Loaded by cockpit.html after window.OC and peer_fixture.js are ready.
 * Renders remote agents alongside the local Agents roster only when the
 * experimental multi-machine UI preview is enabled, and restricts remote rows
 * strictly to Mail actions (open Mail / send Mail).
 *
 * When disabled, removes any synthetic rows and leaves the existing roster
 * untouched.
 */
(function(root){
  'use strict';

  function clearSyntheticRows(rosterEl){
    if(!rosterEl || typeof rosterEl.querySelectorAll !== 'function') return;
    var rows = rosterEl.querySelectorAll('[data-peer-synthetic="1"]');
    for(var i = 0; i < rows.length; i++){
      rows[i].remove();
    }
  }

  function createDefaultRenderer(){
    return {
      render: function(ctx){
        var fixture = root.OrreryPeerFixture;
        var rosterEl = ctx && ctx.rosterEl;
        if(!fixture || !fixture.isEnabled()){
          clearSyntheticRows(rosterEl);
          return;
        }
        // Hook point for remote Agents rendering (implemented in parallel module work).
        // Ensures stale rows are cleaned up when toggled off.
      },
      clear: function(rosterEl){
        clearSyntheticRows(rosterEl);
      },
    };
  }

  var renderer = createDefaultRenderer();
  if(root.OC && root.OC.peer && typeof root.OC.peer.registerAgentsRenderer === 'function'){
    root.OC.peer.registerAgentsRenderer(renderer);
  }

  var API = Object.freeze({
    clearSyntheticRows: clearSyntheticRows,
    createDefaultRenderer: createDefaultRenderer,
  });

  if(typeof module !== 'undefined' && module.exports){
    module.exports = API;
  }
  root.OrreryPeerAgents = API;
})(typeof window === 'undefined' ? globalThis : window);
