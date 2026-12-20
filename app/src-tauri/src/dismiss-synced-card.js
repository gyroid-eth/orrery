// Bundled with the native client so an older backend can still serve the view.
(id => {
  const ui = window.OrreryStickers;
  ui.dismissCard(id, false);
  return !ui.getSnapshot().orderedIds.includes(id) &&
    !document.querySelector(`.sticker-card[data-id="${CSS.escape(id)}"]`);
})
