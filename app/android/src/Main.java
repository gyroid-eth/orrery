package orrery.app;

import android.Manifest;
import android.app.*;
import android.content.*;
import android.content.pm.*;
import android.graphics.*;
import android.graphics.drawable.Icon;
import android.net.*;
import android.os.*;
import android.provider.MediaStore;
import android.view.*;
import android.webkit.*;
import android.widget.*;
import java.util.List;
import org.json.*;

/** Shows the phone page unchanged. The page keeps the voice, the recipient and the reconnects. */
public class Main extends Activity {
    static Main page;

    /** The places in the page that a notification can open. */
    static final String PLACES = "#stickers|#notify=[A-Za-z][A-Za-z0-9_-]{0,95}(@[A-Za-z0-9][A-Za-z0-9_.-]{0,63})?";
    // Only the page can verify the Mail identity. Never turn a remembered name into a notification.
    private static final String BIND_VIEW =
            "(previous=>window.OrreryMobileTerminal?.bindView?.(v=>window.prompt('orrery:view',v),previous))";
    private static final int MICROPHONE = 1, PICK = 2, NOTIFY = 4, PHOTO = 5;
    static final int CAMERA = 3;

    private static final String CONVERSE = "(()=>{const m=document.querySelector('.voice-mic button'),"
            + "c=document.querySelector('.voice-modes [title=Converse]');"
            + "if(!m||m.title==='Start voice'||c?.getAttribute('aria-pressed')!=='true')return 0;"
            + "return m.title==='Continue voice'?2:1})()";
    /** 0: idle. 1/2: Converse. 3/4: reading/paused. Transfer the cover only on changes. */
    private static final String STATE = CONVERSE + "||(()=>{"
            + "const r=globalThis.OrreryReading;if(r?.state){const same=r.sent===r.state;"
            + "if(same&&r.tick===r.motion)return r.state.paused?4:3;"
            + "r.tick=r.motion;r.sent=r.state;return same?{motion:r.motion,paused:r.state.paused}:"
            + "{...r.state,motion:r.motion}}return document.querySelector('.read-bar[data-reading]')?3:0})()";
    private static final String END = "window.OrreryMobileTerminal?.stopVoice()";
    private static final String END_READING =
            "globalThis.OrreryReading?OrreryReading.actions.stop():document.querySelector('.read-bar[data-reading] [title=\"Stop reading\"]')?.click()";
    // WebView pauses the detached audio element on focus loss. The shared
    // player itself observes only timeupdate and ended. Ignore source changes,
    // natural completion and pauses already made by the page.
    private static final String READING_FOCUS = "(()=>{const p=HTMLAudioElement.prototype,play=p.play,pause=p.pause;"
            + "if(play.orreryReading)return;"
            + "function lost(){if(!this.paused||this.ended||!this.src.startsWith('blob:'))return;"
            + "if(globalThis.OrreryReading)return OrreryReading.actions.pause();"
            + END_READING + ";if(!this.hasAttribute('src'))this.load()}"
            // The page pauses while waiting for the next sentence after a seek.
            + "p.pause=function(){this.removeEventListener('pause',lost);return pause.call(this)};"
            + "p.play=function(){if(this.src.startsWith('blob:')&&(globalThis.OrreryReading||document.querySelector('.read-bar')))"
            + "this.addEventListener('pause',lost);"
            + "return play.call(this)};p.play.orreryReading=true})()";

    /** Session storage is a file on Android, and the page keeps the open agent's name in it. */
    private static final String NO_NAMES = "(()=>{const set=Storage.prototype.setItem;"
            + "Storage.prototype.setItem=function(...a){if(this!==window.sessionStorage)set.apply(this,a)}})()";

    /** The colors at the page's top and bottom edges. A dialog's backdrop has none of its own. */
    private static final String EDGES = "[1,innerHeight-2].map(y=>{let e=document.elementFromPoint(innerWidth/2,y);"
            + "const r=e?.getBoundingClientRect();if(e?.matches('dialog')&&(y<r.top||y>r.bottom))return '';"
            + "for(;e;e=e.parentElement){const c=getComputedStyle(e).backgroundColor,"
            + "[r,g,b,a=1]=(c.match(/[\\d.]+/g)||[0,0,0,0]).map(Number),k=c.startsWith('color(')?255:1;"
            + "if(a>.5)return [r,g,b].map(v=>Math.round(v*k)).join(' ')}return ''}).join()";

    /** Keeps the bytes behind the page's own "Save" links, because a WebView cannot download them. */
    private static final String SAVES = "(()=>{const make=URL.createObjectURL,drop=URL.revokeObjectURL,blobs=new Map(),"
            + "click=HTMLAnchorElement.prototype.click;"
            + "URL.createObjectURL=b=>{const u=make.call(URL,b);blobs.set(u,b);return u};"
            + "URL.revokeObjectURL=u=>{blobs.delete(u);drop.call(URL,u)};"
            + "HTMLAnchorElement.prototype.click=function(){const b=this.download&&blobs.get(this.href);"
            + "if(b){const f=window.__file={name:this.download,data:''},r=new FileReader();"
            + "r.onload=()=>f.data=r.result;r.readAsDataURL(b)}click.call(this)}})()";

    /**
     * A conversation goes on behind the picker, and each spoken turn makes the page draw its input
     * bar anew. Files for the old bar go to the new one, only while the same agent is open.
     */
    private static final String PICKS = "document.addEventListener('click',e=>{const i=e.target,"
            + "who=()=>window.OrreryMobileTerminal?.current();if(i.type!=='file'||i.__kept)return;i.__kept=1;"
            + "let name=who();i.addEventListener('click',()=>name=who());"
            + "i.addEventListener('change',c=>{if(i.isConnected&&!i.disabled)return;c.stopImmediatePropagation();"
            + "const d=new DataTransfer(),end=Date.now()+20000;for(const f of i.files)d.items.add(f);"
            + "(function give(){if(!name||who()!==name||Date.now()>end)return;const n=document.getElementById(i.id);"
            + "if(!n||n.disabled)return setTimeout(give,200);"
            + "n.files=d.files;n.dispatchEvent(new Event('change',{bubbles:true}))})()},true)},true)";

    /** While a conversation runs, the page is not told that the window went away. */
    private static class Page extends WebView {
        private boolean keep;
        private int window = GONE;
        Page(Context context) { super(context); }
        @Override protected void onWindowVisibilityChanged(int visibility) {
            window = visibility;
            super.onWindowVisibilityChanged(keep ? VISIBLE : visibility);
        }
        void keep(boolean on) {
            keep = on;
            super.onWindowVisibilityChanged(on ? VISIBLE : window);
        }
    }

    final Handler main = new Handler(Looper.getMainLooper());
    private final Runnable again = this::watch, look = this::edges, slow = this::slow, late = () -> fail("silent");
    private Page web;
    private String origin;  // The computer now. It is kept, and trusted, once a person has gone on from "Connected to".
    private Setup setup;  // In front of the page while it is there.
    private FrameLayout stage;
    private boolean fresh, loaded;
    private boolean reopen;
    private String savedView = "";  // Memory only. No message text, files or draft.
    private String notified;  // The page's request for notifications that waits for an answer.
    private Intent choice;
    private boolean visible, asked, talking, reading, pageLeft;
    private long answered;
    private View top, bottom;
    private String edgeColors;
    private long quick;
    private ValueCallback<Uri[]> picking;
    private Uri shot;
    private View full;
    private WebChromeClient.CustomViewCallback fullEnd;
    private PermissionRequest waiting;

    @Override protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        page = this;
        frame();
        getSystemService(ShortcutManager.class).setDynamicShortcuts(List.of(new ShortcutInfo.Builder(this, "other")
                .setShortLabel("Another computer").setLongLabel("Connect to another computer")
                .setIcon(Icon.createWithResource(this, R.mipmap.icon)).setIntent(new Intent("other", null, this, Main.class)).build()));
        origin = kept();
        Intent intent = getIntent();
        boolean old = saved != null || (intent.getFlags() & Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY) != 0;
        if (origin == null || !old && "other".equals(intent.getAction())) setup("start", "");
        else open(old ? null : Push.place(this, intent));
    }

    @Override protected void onNewIntent(Intent intent) {
        String place = Push.place(this, intent);
        if ("other".equals(intent.getAction())) setup("start", "");
        else if (place != null && place.matches(PLACES) && kept() != null) {
            if (web == null || !loaded || !trusted()) { fresh = false; origin = kept(); open(place); return; }
            uncover();
            web.evaluateJavascript("location.hash=" + JSONObject.quote(place), null);  // Without a load: a conversation goes on.
        }
    }

    private String kept() { return getPreferences(MODE_PRIVATE).getString("origin", null); }

    List<String> computers() {
        return Computers.list(kept(), getPreferences(MODE_PRIVATE).getString("computers", ""));
    }

    void forgetComputer(String address) {
        List<String> saved = computers();
        if (!address.equals(kept()) && saved.remove(address))
            getPreferences(MODE_PRIVATE).edit().putString("computers", String.join("\n", saved)).apply();
    }

    boolean masked() { return getPreferences(MODE_PRIVATE).getBoolean("demo", false); }

    private void bindComputers() {
        if (web != null && trusted()) web.evaluateJavascript("window.OrreryComputers?.bind();0", null);
    }

    /** A code or an address alone gives a page nothing: no microphone, notifications or files. */
    private boolean trusted() { return origin != null && origin.equals(kept()); }

    private void trust() {
        fresh = false;
        if (trusted()) return;
        Push.unsubscribe(this);  // It was for the computer before.
        NotificationManager manager = getSystemService(NotificationManager.class);
        for (var item : manager.getActiveNotifications())
            if ("agents".equals(item.getNotification().getChannelId())) manager.cancel(item.getTag(), item.getId());
        getPreferences(MODE_PRIVATE).edit().putString("computers", String.join("\n", computers()))
                .putString("origin", origin).apply();
        bindComputers();
    }

    @Override protected void onStart() {
        super.onStart();
        visible = true;
        if (reopen && setup == null) open(null, true);
        quick = SystemClock.elapsedRealtime() + 3000;
        // The page did not see that it was away, so it would show the old list until its next poll.
        if ((talking || reading) && web != null) web.evaluateJavascript("window.OrreryMobileAgents?.refresh();0", null);
        watch();
        edges();
        getSystemService(ConnectivityManager.class).registerNetworkCallback(new NetworkRequest.Builder()
                .removeCapability(NetworkCapabilities.NET_CAPABILITY_NOT_VPN)
                .addTransportType(NetworkCapabilities.TRANSPORT_VPN).build(), link);
        network();
        if (loaded) daily();
    }

    @Override protected void onStop() {
        visible = false;
        getSystemService(ConnectivityManager.class).unregisterNetworkCallback(link);
        forget();
        super.onStop();
    }

    /** Portraits are the only cached answers, and their addresses hold agent names. */
    private void forget() { if (web != null && !talking && !reading && !visible) web.clearCache(true); }

    @Override protected void onDestroy() {
        main.removeCallbacksAndMessages(null);
        if (page == this) page = null;
        stopService(new Intent(this, Talk.class));
        if (web != null) web.destroy();
        if (setup != null) setup.destroy();
        super.onDestroy();
    }

    @Override public void onBackPressed() {
        if (full != null) fullEnd.onCustomViewHidden();
        else if (setup != null) setup.back(() -> {
            if (setup == null) return;
            if (web != null && loaded && trusted()) uncover();
            else if (setup.step().matches("connecting|connected|switching|offline")) answered("cancel");
            else if (setup.step().equals("start") && kept() != null) { fresh = false; origin = kept(); open(null); }
            else moveTaskToBack(true);
        });
        else if (web != null && web.canGoBack()) web.goBack(); else moveTaskToBack(true);
    }

    // --- the first screen ---

    /** "https://my-computer.example.ts.net:9443", or null. A code has all of it. A person may leave out the ends. */
    static String address(String text, boolean code) {
        text = text.trim();
        if (!code && !text.contains("://")) text = "https://" + text;
        Uri uri = Uri.parse(text);
        String host = uri.getHost(), path = uri.getPath();
        if (!"https".equals(uri.getScheme()) || host == null || !host.matches("[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?") || !host.contains(".")
                || uri.getUserInfo() != null || code && (uri.getPort() < 1 || path != null && path.length() > 1)) return null;
        int port = uri.getPort() < 1 ? 9443 : uri.getPort();
        return "https://" + host.toLowerCase(java.util.Locale.ROOT) + (port == 443 ? "" : ":" + port);  // As the page itself says it.
    }

    private void setup(String step, String why) {
        if (setup == null) {
            stage.addView(setup = new Setup(this), new FrameLayout.LayoutParams(-1, -1));
            if (web != null) web.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS);
            setup.requestFocus();
        }
        String host = origin == null ? null : Uri.parse(origin).getHost();
        // All of a new address, for the person to look at. Later its first word is enough.
        setup.show(step, host == null ? "" : trusted() || why.length() > 0 ? host.split("\\.")[0] : host, why, origin);
        edges();
    }

    /** The page is in front again. */
    private void uncover() {
        if (setup == null) return;
        Setup done = setup;
        setup = null;
        stage.removeView(done);
        done.destroy();
        if (web != null) {
            web.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_AUTO);
            web.requestFocus();
        }
        edges();
    }

    private Runnable switchCheck;

    void connect(String address) {
        if (web == null || !loaded || !trusted()) { change(address); return; }
        if (address.equals(kept())) { uncover(); return; }
        Page prior = web;
        Setup chooser = setup;
        if (switchCheck != null) main.removeCallbacks(switchCheck);
        Runnable confirm = switchCheck = () -> {
            switchCheck = null;
            if (web != prior || setup != chooser || isDestroyed()) return;
            new AlertDialog.Builder(this).setTitle("Switch computer?")
                    .setMessage("Pending messages may already have been sent. Delivery is unconfirmed and they won’t be resent automatically. Drafts and attachments will be lost. Calls, recording and reading will stop.")
                    .setNegativeButton("Stay here", (d, w) -> uncover())
                    .setPositiveButton("Switch", (d, w) -> { if (web == prior && setup == chooser) change(address); }).show();
        };
        // A suspended page must not strand the user on an unreachable computer.
        main.postDelayed(confirm, 1500);
        web.evaluateJavascript("window.OrreryComputers?.state()", state -> {
            if (switchCheck != confirm) return;
            main.removeCallbacks(confirm);
            switchCheck = null;
            if (prior != web || setup != chooser) return;
            if ("\"clear\"".equals(state) && !talking && !reading && !asked) { change(address); return; }
            confirm.run();
        });
    }

    private void change(String address) {
        origin = address;
        fresh = true;
        setup(computers().contains(address) ? "switching" : "connecting", "");
        open(null);
    }

    void answered(String what) {
        switch (what) {
            case "back" -> onBackPressed();
            case "add" -> setup("start", "");
            case "done" -> { trust(); uncover(); daily(); }
            case "notify" -> {
                trust();
                if (!Push.possible(this)) setup.note("Notifications need Google Play services, which this phone doesn’t have.");
                else requestPermissions(new String[] {Manifest.permission.POST_NOTIFICATIONS}, NOTIFY);
            }
            case "cancel" -> {
                if (setup.step().matches("switching|offline")) {
                    if (!trusted()) change(kept());
                    else if (setup.step().equals("switching")) fail("cancelled");
                    else moveTaskToBack(true);
                    return;
                }
                close();
                boolean back = fresh && kept() != null;
                fresh = false;
                if (back) { origin = kept(); open(null); } else setup("start", "");
            }
            default -> { }
        }
    }

    private boolean notes() { return getSystemService(NotificationManager.class).areNotificationsEnabled(); }

    /** The answer to "Turn on notifications", or to the page's own bell. */
    private void allowed() {
        String id = notified;
        notified = null;
        if (id != null) { reply(id, notes() ? "granted" : "denied", null); return; }
        if (setup == null || web == null) return;
        if (!notes()) { setup.note("Notifications are off for ORRERY in this phone’s settings."); return; }
        setup.note("Turning on notifications…");
        web.evaluateJavascript("window.__orreryPush?.enable();0", null);
    }

    private void enabled(String result) {
        if (setup != null) setup.note(switch (result) {
            case "on" -> "Notifications are on. The bell in a conversation changes them.";
            case "preparing" -> "Your computer is getting notifications ready. This takes a moment…";
            case "unavailable" -> "Notifications aren’t ready on your computer. Check its internet connection, then turn Phone access off and on in Cockpit.";
            case "empty" -> "No agent is running yet. Later, tap the bell in a conversation.";
            default -> "That didn’t work. Later, tap the bell in a conversation.";
        });
    }

    /** Requests of assets/push.js. */
    private String asked(String what, String value) {
        try {
            JSONObject ask = value.startsWith("{") ? new JSONObject(value) : new JSONObject();
            String id = ask.optString("id");
            switch (what) {
                case "computers" -> main.post(() -> {
                    if (loaded && trusted() && setup == null) {
                        setup("list", "");
                        setup.anchor(ask);
                    }
                });
                case "maskComputers" -> getPreferences(MODE_PRIVATE).edit().putBoolean("demo", value.equals("on")).apply();
                case "view" -> savedView = value.length() <= 512 ? value : "";
                case "permission" -> { return notes() ? "granted" : "default"; }
                case "subscription" -> { String now = Push.subscription(this); return now == null ? "" : now; }
                case "unsubscribe" -> Push.unsubscribe(this);
                case "enabled" -> enabled(value);
                case "ask" -> { notified = id; requestPermissions(new String[] {Manifest.permission.POST_NOTIFICATIONS}, NOTIFY); }
                case "subscribe" -> {
                    Page owner = web;
                    Push.subscribe(this, ask.optString("value"), (now, error) -> { if (web == owner) reply(id, now, error); });
                }
                default -> { }
            }
        } catch (JSONException ignored) { }
        return "";
    }

    private void reply(String id, String value, String error) {
        if (web != null) web.evaluateJavascript("window.__orreryPush?.done(" + JSONObject.quote(id) + ","
                + (value == null ? "null" : JSONObject.quote(value)) + "," + (value != null ? "null" : JSONObject.quote(String.valueOf(error))) + ")", null);
    }

    private final ConnectivityManager.NetworkCallback link = new ConnectivityManager.NetworkCallback() {
        @Override public void onAvailable(Network network) { main.postDelayed(Main.this::network, 700); }  // Its names come a moment later.
        @Override public void onLost(Network network) { main.postDelayed(Main.this::network, 700); }
    };

    /** Tailscale was turned on or off. A computer that was out of reach only for that is tried again. */
    private void network() {
        if (setup == null) return;
        boolean was = setup.reachable;
        setup.draw();
        if (!was && setup.reachable && Computers.retry(setup.step(), setup.why())) {
            if (setup.step().equals("offline")) change(origin);
            else open(null);
        }
    }

    /** Once a day, and never during a conversation: is the address for notifications good, and is there a new version? */
    private void daily() {
        if (talking || setup != null) return;
        Push.check(this, () -> Toast.makeText(this, "Notifications stopped. Turn them on again with the bell.", Toast.LENGTH_LONG).show());
        News.look(this, version -> {
            if (!visible || talking || setup != null) return false;
            new AlertDialog.Builder(this).setTitle("ORRERY " + version + " is out")
                    .setMessage("Download it, then open the file to update. Your settings stay.")
                    .setPositiveButton("Download", (dialog, button) -> outside(Uri.parse(News.APK)))
                    .setNegativeButton("Not now", null).show();
            return true;
        });
    }

    // --- the conversation ---

    private long watchClock() {
        // Pausing a reading lets the phone sleep. Sleep is not a hung renderer.
        return reading ? SystemClock.uptimeMillis() : SystemClock.elapsedRealtime();
    }

    private void watch() {
        main.removeCallbacks(again);
        if (speaker != null && speaker.expired()) {
            pageLeft = true;
            stopService(new Intent(this, Talk.class));
        } else if (web != null) {
            Page current = web;
            web.evaluateJavascript(STATE, value -> { if (web == current) state(value); });
            // A page that no longer answers may still hold the microphone.
            if ((talking || speaker != null && !speaker.paused()) && watchClock() - answered > 15000) drop();
        }
        if (visible || talking || reading) main.postDelayed(again, 500);
    }

    JSONObject media;
    private Talk speaker;

    void control(String action) {
        control(action, "globalThis.OrreryReading?.actions[" + JSONObject.quote(action) + "]?.()");
    }

    void seek(double fraction) {
        control("seek", "globalThis.OrreryReading?.seek?.(" + fraction + ")");
    }

    private void control(String action, String script) {
        if (web == null || !trusted() || speaker == null) return;
        if (speaker.expired()) { watch(); return; }
        Page current = web;
        Talk service = speaker;
        Runnable stalled = () -> {
            if (web != current || speaker != service || !service.paused()) return;
            if (!visible) Toast.makeText(this, "Open ORRERY to return to the conversation.", Toast.LENGTH_LONG).show();
            drop(true);
        };
        if ("play".equals(action) && service.paused()) main.postDelayed(stalled, 3000);
        current.evaluateJavascript(script, value -> {
            main.removeCallbacks(stalled);
            if (web == current && speaker == service) watch();
        });
    }

    private void state(String value) {
        answered = watchClock();
        if (trusted() && value != null && value.startsWith("{")) {
            try {
                JSONObject update = new JSONObject(value);
                if (update.has("motion") && !update.has("title")) {
                    if (media != null) media.put("motion", update.get("motion"));
                    if (speaker != null) speaker.move(update);
                    return;
                }
                media = update;
            } catch (JSONException bad) { return; }
            if (speaker != null) speaker.refresh(media);
            value = media.optBoolean("paused") ? "4" : "3";
        }
        boolean on = trusted() && ("1".equals(value) || visible && "2".equals(value));
        boolean read = trusted() && ("3".equals(value) || "4".equals(value));
        if (!read) media = null;
        if (reading) {
            if (!read) {
                pageLeft = true;
                stopService(new Intent(this, Talk.class));
            }
            return;
        }
        if (read && !talking) {
            if (visible && !asked && !"4".equals(value)) {
                asked = true;
                try { startForegroundService(new Intent(this, Talk.class).setAction(Talk.READ)); }
                catch (RuntimeException denied) { web.evaluateJavascript(END_READING, null); }
            }
            return;
        }
        if (on && !talking && !asked && visible) {
            // The page waits for the answer about the microphone. A service that starts before it ends at once, and the conversation with it.
            if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) return;
            // Without a notification there is no way to stop it, so it does not continue.
            if (!getSystemService(NotificationManager.class).areNotificationsEnabled()) return;
            asked = true;
            startForegroundService(new Intent(this, Talk.class));
        } else if (!on) {
            asked = false;
            pageLeft = talking;
            if (talking) stopService(new Intent(this, Talk.class));
        }
    }

    void reading(Talk service) {
        speaker = service;
        boolean on = service != null;
        reading = on;
        boolean left = pageLeft;
        pageLeft = false;
        if (web == null) return;
        if (!on && !left && trusted()) web.evaluateJavascript(END_READING, null);
        web.keep(on);
        if (on) {
            answered = watchClock();
            watch();
        } else {
            asked = false;
            forget();
        }
    }

    /** The service started or ended. */
    void talking(boolean on) {
        if (talking == on && on) return;
        talking = on;
        boolean left = pageLeft;
        pageLeft = false;
        if (web == null) return;
        if (on) {
            answered = watchClock();
            web.keep(true);
            watch();
            return;
        }
        Page ended = web;
        ended.evaluateJavascript("delete navigator.mediaDevices?.enumerateDevices", null);
        if (!left) ended.evaluateJavascript(END, null);
        ended.keep(false);
        forget();
        if (left) return;  // The page itself left Converse. It may go on with Dictation while it is visible.
        // The microphone must be free even if the page did not listen.
        main.postDelayed(() -> {
            if (web == ended) ended.evaluateJavascript(CONVERSE, value -> {
                if (web == ended && !"0".equals(value)) drop();
            });
        }, 2000);
    }

    /** Earphones came or went. The page stops when the last ones are gone, and asks the engine what is there: older ones
     *  leave some out, so during a conversation the app answers. A second notice changes nothing. */
    void plugged(boolean ears) {
        if (web != null && talking && trusted()) web.evaluateJavascript("(m=>{if(!m)return;m.enumerateDevices=async()=>[{label:'"
                + (ears ? "Bluetooth headset" : "Speakerphone") + "'}];m.dispatchEvent(new Event('devicechange'))})(navigator.mediaDevices)", null);
    }

    /** Ends the page itself, and with it the microphone. */
    private void drop() {
        drop(false);
    }

    private void drop(boolean retry) {
        getSystemService(android.media.AudioManager.class).clearCommunicationDevice();  // The engine does it when it closes the microphone itself.
        if (!retry) { fail("crash"); return; }
        if (visible) open(null, true);
        else { close(); reopen = true; }
    }

    // --- the edges ---

    /** The bars take the colors that the page shows next to them. */
    private void frame() {
        Window window = getWindow();
        window.setDecorFitsSystemWindows(false);
        window.setStatusBarColor(Color.TRANSPARENT);
        window.setNavigationBarColor(Color.TRANSPARENT);
        window.setNavigationBarContrastEnforced(false);
        window.getAttributes().layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_ALWAYS;
        LinearLayout frame = new LinearLayout(this);
        frame.setOrientation(LinearLayout.VERTICAL);
        frame.addView(top = new View(this), new LinearLayout.LayoutParams(-1, 0));
        frame.addView(stage = new FrameLayout(this), new LinearLayout.LayoutParams(-1, 0, 1));
        frame.addView(bottom = new View(this), new LinearLayout.LayoutParams(-1, 0));
        frame.setOnApplyWindowInsetsListener((v, all) -> {
            Insets bars = all.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout());
            Insets keys = all.getInsets(WindowInsets.Type.ime());
            frame.setPadding(bars.left, 0, bars.right, 0);
            top.getLayoutParams().height = bars.top;
            bottom.getLayoutParams().height = Math.max(bars.bottom, keys.bottom);
            frame.requestLayout();
            return WindowInsets.CONSUMED;  // The page must not make the same room again.
        });
        setContentView(frame);
        paint("11 13 17,11 13 17");
    }

    /** The colors change after a touch. Look closely then, and rarely otherwise. */
    @Override public void onUserInteraction() {
        quick = SystemClock.elapsedRealtime() + 3000;
        main.removeCallbacks(look);
        main.post(look);
    }

    private void edges() {
        main.removeCallbacks(look);
        if (!visible) return;
        main.postDelayed(look, 5000);
        WebView front = setup != null ? setup : web;
        if (front != null) front.evaluateJavascript(EDGES, colors -> {
            if (front != (setup != null ? setup : web)) return;
            if (!colors.equals(edgeColors)) front.postVisualStateCallback(0, new WebView.VisualStateCallback() {
                @Override public void onComplete(long id) { paint(colors); }  // Together with the page's own change.
            });
            edgeColors = colors;
            main.removeCallbacks(look);  // A slow page is asked again only after it answered.
            if (visible) main.postDelayed(look, SystemClock.elapsedRealtime() < quick ? 150 : 3000);
        });
    }

    private void paint(String colors) {
        String[] edge = colors.replace("\"", "").split(",", -1);
        if (top == null || edge.length != 2) return;
        View[] bars = {top, bottom};
        int[] dark = {WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS, WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS};
        for (int i = 0; i < 2; i++) {
            String[] c = edge[i].split(" ");
            if (c.length != 3) continue;
            int color = Color.rgb(Integer.parseInt(c[0]), Integer.parseInt(c[1]), Integer.parseInt(c[2]));
            bars[i].setBackgroundColor(color);
            if (i == 0) ((View) top.getParent()).setBackgroundColor(color);
            getWindow().getInsetsController().setSystemBarsAppearance(Color.luminance(color) > .4 ? dark[i] : 0, dark[i]);
        }
    }

    // --- the page ---

    /** Loads the page. The first screen comes in front of it for a new computer, or when it takes long. */
    void open(String place) {
        open(place, false);
    }

    private void open(String place, boolean retry) {
        reopen = false;
        if (!retry) savedView = "";
        long manualUntil = retry ? SystemClock.elapsedRealtime() + 60000 : -1;
        close();
        loaded = false;
        web = new Page(this);
        web.setBackgroundColor(0xff0b0d11);  // Until the page paints. White would flash.
        WebSettings settings = web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setMediaPlaybackRequiresUserGesture(false);
        settings.setSupportMultipleWindows(true);
        settings.setBuiltInZoomControls(true);  // Pinch, as in the browser.
        settings.setDisplayZoomControls(false);
        web.setWebViewClient(new WebViewClient() {
            private String previous = savedView;
            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                if (ours(request.getUrl())) return false;
                if (request.isForMainFrame() && request.hasGesture()) outside(request.getUrl());
                return true;
            }
            @Override public void onPageStarted(WebView view, String url, Bitmap icon) {
                if (view == web) savedView = "";
                push(view);
            }
            @Override public void onPageCommitVisible(WebView view, String url) { if (view == web) came(); }
            @Override public void onPageFinished(WebView view, String url) {
                push(view);
                view.evaluateJavascript(NO_NAMES, null);
                if (view == web && trusted() && ours(Uri.parse(url))) {
                    bindComputers();
                    view.evaluateJavascript(BIND_VIEW + "(" + JSONObject.quote(previous) + ")", null);
                    previous = "";
                }
                view.evaluateJavascript(SAVES, null);
                view.evaluateJavascript(READING_FOCUS, null);
                view.evaluateJavascript(PICKS, null);
                quick = SystemClock.elapsedRealtime() + 3000;
            }
            @Override public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                if (!request.isForMainFrame()) return;
                if (view == web) fail(switch (error.getErrorCode()) {
                    case ERROR_HOST_LOOKUP -> "name";
                    case ERROR_FAILED_SSL_HANDSHAKE -> "secure";
                    default -> "silent";
                });
            }
            @Override public void onReceivedHttpError(WebView view, WebResourceRequest request, WebResourceResponse response) {
                if (!request.isForMainFrame() || view != web) return;
                // Tailscale itself answers 502 when nothing runs behind it. The relay answers 403 to another account.
                fail(response.getStatusCode() == 502 ? "access" : response.getStatusCode() == 403 ? "owner" : "other");
            }
            @Override public void onReceivedSslError(WebView view, SslErrorHandler handler, android.net.http.SslError error) {
                handler.cancel();
                if (view == web) fail("secure");
            }
            @Override public boolean onRenderProcessGone(WebView view, RenderProcessGoneDetail detail) {
                // Break a crash loop, but allow a later loss to recover again.
                if (view == web) drop(SystemClock.elapsedRealtime() > manualUntil && loaded && trusted() && setup == null);
                return true;
            }
        });
        web.setWebChromeClient(new WebChromeClient() {
            // The page's words must not reach the device log.
            @Override public boolean onConsoleMessage(ConsoleMessage message) { return true; }
            @Override public void onPermissionRequest(PermissionRequest request) { microphone(request); }
            @Override public boolean onJsPrompt(WebView view, String url, String message, String value, JsPromptResult result) {
                if (!message.startsWith("orrery:")) return false;
                if (view == web && trusted() && ours(Uri.parse(url))) result.confirm(asked(message.substring(7), value)); else result.cancel();
                return true;
            }
            @Override public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> result, FileChooserParams wanted) {
                pick(result, wanted);
                return true;
            }
            // A link that asks for a new tab opens in the browser, so the conversation stays here.
            @Override public boolean onCreateWindow(WebView view, boolean dialog, boolean gesture, Message reply) {
                if (!gesture) return false;
                WebView tab = new WebView(Main.this);
                tab.setWebViewClient(new WebViewClient() {
                    @Override public boolean shouldOverrideUrlLoading(WebView blank, WebResourceRequest request) {
                        outside(request.getUrl());
                        main.post(blank::destroy);
                        return true;
                    }
                });
                ((WebView.WebViewTransport) reply.obj).setWebView(tab);
                reply.sendToTarget();
                return true;
            }
            @Override public void onShowCustomView(View view, CustomViewCallback end) {
                full = view;
                fullEnd = end;
                addContentView(view, new ViewGroup.LayoutParams(-1, -1));
                getWindow().getInsetsController().hide(WindowInsets.Type.systemBars());
            }
            @Override public void onHideCustomView() {
                if (full == null) return;
                ((ViewGroup) full.getParent()).removeView(full);
                full = null;
                getWindow().getInsetsController().show(WindowInsets.Type.systemBars());
            }
        });
        web.setDownloadListener((url, agent, disposition, type, length) -> { if (trusted() && url.startsWith("blob:")) save(50); });
        stage.addView(web, 0, new FrameLayout.LayoutParams(-1, -1));
        if (setup != null) web.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS);
        web.clearCache(true);
        web.loadUrl(origin + "/" + (place != null && place.matches(PLACES) ? place : ""));
        main.postDelayed(slow, 1500);
        main.postDelayed(late, 25000);
        watch();
    }

    private void slow() {
        if (loaded) return;
        if (setup == null || !setup.step().equals("switching")) setup("connecting", "");
        if (!setup.reachable) main.postDelayed(late, 3000);  // Without Tailscale there is nothing to wait for.
    }

    /** The computer answered. Is it ORRERY? The relay adds a version to the address of the script. */
    private void came() {
        main.removeCallbacks(slow);
        main.removeCallbacks(late);
        Page mine = web;
        web.evaluateJavascript("!!document.querySelector('script[src=\"/mobile.js\"],script[src^=\"/mobile.js?\"]')", yes -> {
            if (mine != web || loaded) return;
            if (!"true".equals(yes)) { fail("other"); return; }
            loaded = true;
            if (fresh && computers().contains(origin)) trust();
            if (fresh) setup("connected", ""); else { uncover(); daily(); }
        });
    }

    /** Ends the page, and with it the microphone. */
    private void close() {
        main.removeCallbacks(slow);
        main.removeCallbacks(late);
        // Talk.onDestroy may arrive after the replacement page has opened.
        pageLeft = talking || reading || asked;
        notified = null;
        media = null;
        speaker = null;
        stopService(new Intent(this, Talk.class));
        if (web == null) return;
        Page old = web;
        web = null;
        loaded = false;
        stage.removeView(old);
        main.post(old::destroy);
    }

    private void fail(String why) {
        close();
        setup(setup != null && setup.step().equals("switching") ? "offline" : "failed", why);
    }

    private void push(WebView view) {
        if (view != web || !Push.possible(this)) return;
        try (java.io.InputStream file = getAssets().open("push.js")) {
            view.evaluateJavascript(new String(file.readAllBytes(), "UTF-8"), null);
        } catch (java.io.IOException ignored) { }
    }

    private boolean ours(Uri uri) {
        return origin.equals(uri.getScheme() + "://" + uri.getAuthority());
    }

    void outside(Uri uri) {
        if (uri.getScheme() == null || "file content data javascript about intent".contains(uri.getScheme())) return;
        try { startActivity(new Intent(Intent.ACTION_VIEW, uri).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)); }
        catch (ActivityNotFoundException | SecurityException ignored) { }
    }

    /** The system's own picker. The app reads what was chosen there and nothing else. */
    private void pick(ValueCallback<Uri[]> result, WebChromeClient.FileChooserParams wanted) {
        picked(null);
        picking = result;
        java.util.Set<String> types = new java.util.TreeSet<>();
        for (String accept : wanted.getAcceptTypes()) for (String part : accept.split(",")) {
            String type = part.trim().startsWith(".") ? MimeTypeMap.getSingleton().getMimeTypeFromExtension(part.trim().substring(1)) : part.trim();
            if (type != null && !type.isEmpty()) types.add(type);
        }
        boolean images = !types.isEmpty() && types.stream().allMatch(type -> type.startsWith("image/"));
        Intent open = new Intent(Intent.ACTION_GET_CONTENT).addCategory(Intent.CATEGORY_OPENABLE).setType(images ? "image/*" : "*/*")
                .putExtra(Intent.EXTRA_ALLOW_MULTIPLE, wanted.getMode() == WebChromeClient.FileChooserParams.MODE_OPEN_MULTIPLE);
        if (!types.isEmpty()) open.putExtra(Intent.EXTRA_MIME_TYPES, types.toArray(new String[0]));
        choice = open;
        // An app that can scan a code must also be allowed to use the camera before it may open the camera app.
        if (images) choose(false);
        else if (checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) choose(true);
        else requestPermissions(new String[] {Manifest.permission.CAMERA}, PHOTO);
    }

    private void choose(boolean camera) {
        Intent open = choice;
        choice = null;
        if (open == null) return;
        try { startActivityForResult(camera ? withCamera(open) : open, PICK); } catch (ActivityNotFoundException e) { picked(null); }
    }

    /** Like Chrome, a choice of any file also offers the camera. The phone's camera app writes to the one place given here. */
    private Intent withCamera(Intent open) {
        ContentValues row = new ContentValues();
        row.put(MediaStore.Images.Media.DISPLAY_NAME, "ORRERY-" + System.currentTimeMillis() + ".jpg");
        row.put(MediaStore.Images.Media.MIME_TYPE, "image/jpeg");
        try { shot = getContentResolver().insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, row); } catch (RuntimeException ignored) { }
        if (shot == null) return open;
        Intent camera = new Intent(MediaStore.ACTION_IMAGE_CAPTURE).putExtra(MediaStore.EXTRA_OUTPUT, shot)
                .addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_READ_URI_PERMISSION);
        camera.setClipData(ClipData.newRawUri("", shot));
        return Intent.createChooser(open, null).putExtra(Intent.EXTRA_INITIAL_INTENTS, new Intent[] {camera});
    }

    /** The photo just taken, or null. A place that stayed empty is removed again. */
    private Uri taken() {
        Uri place = shot;
        shot = null;
        if (place == null) return null;
        try (ParcelFileDescriptor file = getContentResolver().openFileDescriptor(place, "r")) {
            if (file.getStatSize() > 0) return place;
        } catch (Exception ignored) { }
        try { getContentResolver().delete(place, null, null); } catch (RuntimeException ignored) { }
        return null;
    }

    /** The page waits for an answer even when nothing was chosen, and opens no other picker until then. */
    private void picked(Uri[] files) {
        if (picking != null) picking.onReceiveValue(files);
        picking = null;
    }

    @Override protected void onActivityResult(int code, int result, Intent data) {
        java.util.LinkedHashSet<Uri> files = new java.util.LinkedHashSet<>();
        if (code != PICK) return;
        Uri photo = taken();
        if (result == RESULT_OK && photo != null) files.add(photo);
        if (result == RESULT_OK && data != null) {
            if (data.getData() != null) files.add(data.getData());
            for (int i = 0; data.getClipData() != null && i < data.getClipData().getItemCount(); i++)
                files.add(data.getClipData().getItemAt(i).getUri());
            files.removeIf(file -> file == null || !"content".equals(file.getScheme()));  // Never a path into this app.
        }
        picked(files.isEmpty() ? null : files.toArray(new Uri[0]));
    }

    /** The page's "Save": the bytes that it already shows go to the phone's Downloads. */
    private void save(int tries) {
        if (web != null) web.evaluateJavascript("(()=>{const f=window.__file;if(!f?.data)return '';window.__file=null;"
                + "return f.name.replace(/\\n/g,' ')+'\\n'+f.data.slice(f.data.indexOf(',')+1)})()", value -> {
            if (value.length() < 5) {
                if (tries > 0) main.postDelayed(() -> save(tries - 1), 100);
                return;
            }
            String done = "It couldn’t be saved.";
            try {
                String[] file = new org.json.JSONArray("[" + value + "]").getString(0).split("\n", 2);
                String type = MimeTypeMap.getSingleton().getMimeTypeFromExtension(file[0].substring(file[0].lastIndexOf('.') + 1).toLowerCase());
                ContentValues row = new ContentValues();
                row.put(MediaStore.Downloads.DISPLAY_NAME, file[0]);
                row.put(MediaStore.Downloads.MIME_TYPE, type == null ? "application/octet-stream" : type);
                Uri place = getContentResolver().insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, row);
                try (java.io.OutputStream out = getContentResolver().openOutputStream(place)) {
                    out.write(android.util.Base64.decode(file[1], android.util.Base64.DEFAULT));
                }
                done = "Saved to Downloads.";
            } catch (Exception ignored) { }
            Toast.makeText(this, done, Toast.LENGTH_SHORT).show();
        });
    }

    private void microphone(PermissionRequest request) {
        String[] wanted = request.getResources();
        if (!trusted() || !ours(request.getOrigin()) || wanted.length != 1
                || !PermissionRequest.RESOURCE_AUDIO_CAPTURE.equals(wanted[0]) || !visible && !talking) {
            request.deny();
        } else if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) {
            request.grant(wanted);
        } else {
            waiting = request;
            requestPermissions(new String[] {Manifest.permission.RECORD_AUDIO,
                    Manifest.permission.POST_NOTIFICATIONS}, MICROPHONE);
        }
    }

    @Override public void onRequestPermissionsResult(int code, String[] names, int[] results) {
        switch (code) {
            case CAMERA -> { if (setup != null) setup.camera(); return; }
            case NOTIFY -> { allowed(); return; }
            case PHOTO -> { choose(checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED); return; }
        }
        if (waiting == null) return;
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED)
            waiting.grant(waiting.getResources());
        else waiting.deny();
        waiting = null;
    }
}
