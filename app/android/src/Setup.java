package orrery.app;

import android.Manifest;
import android.content.*;
import android.content.pm.PackageManager;
import android.net.*;
import android.webkit.*;
import java.io.IOException;
import java.util.Map;
import org.json.*;

/** The first screen, drawn by assets/setup.html. It says what is missing between this phone and the computer. */
class Setup extends WebView {
    private static final String HOME = "https://setup.invalid/", TAILSCALE = "com.tailscale.ipn";
    private static final Map<String, String> TYPES = Map.of("html", "text/html", "js", "text/javascript", "woff2", "font/woff2");
    private final Main app;
    private JSONObject state = new JSONObject();
    private final java.util.concurrent.ExecutorService checks = java.util.concurrent.Executors.newFixedThreadPool(3);
    private final java.util.List<String> choices = new java.util.ArrayList<>();
    private final java.util.Map<String,String> replies = new java.util.HashMap<>();
    boolean reachable;  // Tailscale was on when this was last drawn.
    private boolean ready;
    private PermissionRequest camera;

    Setup(Main app) {
        super(app);
        this.app = app;
        getSettings().setJavaScriptEnabled(true);
        getSettings().setAllowFileAccess(false);
        getSettings().setAllowContentAccess(false);
        getSettings().setMediaPlaybackRequiresUserGesture(false);
        setBackgroundColor(0); // Let the current page show through the menu scrim.
        setWebViewClient(new WebViewClient() {
            @Override public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                String name = String.valueOf(request.getUrl().getLastPathSegment());
                try {
                    if (request.getUrl().toString().equals(HOME + name)) return new WebResourceResponse(
                            TYPES.get(name.substring(name.lastIndexOf('.') + 1)), "utf-8", app.getAssets().open(name));
                } catch (IOException ignored) { }
                return new WebResourceResponse("text/plain", "utf-8", 404, "None", Map.of(), null);  // Nothing here is on the network.
            }
            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) { return true; }
        });
        setWebChromeClient(new WebChromeClient() {
            @Override public boolean onConsoleMessage(ConsoleMessage message) { return true; }
            @Override public void onPermissionRequest(PermissionRequest request) {
                if (request.getResources().length != 1 || !PermissionRequest.RESOURCE_VIDEO_CAPTURE.equals(request.getResources()[0])) { request.deny(); return; }
                camera = request;
                if (app.checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) camera();
                else app.requestPermissions(new String[] {Manifest.permission.CAMERA}, Main.CAMERA);
            }
        });
        addJavascriptInterface(new Object() {
            @JavascriptInterface public String act(String what, String value) {
                if (what.equals("code") && Main.address(value, true) == null) return "";
                app.main.post(() -> { if (isAttachedToWindow()) did(what, value); });
                return "ok";
            }
        }, "app");
        loadUrl(HOME + "setup.html");
    }

    /** The person answered the question for the camera. */
    void camera() {
        if (camera == null) return;
        if (app.checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) camera.grant(camera.getResources());
        else camera.deny();
        camera = null;
    }

    private void did(String what, String value) {
        switch (what) {
            case "choose", "check", "forget" -> {
                int i;
                try { i = Integer.parseInt(value); } catch (NumberFormatException ignored) { return; }
                if (i < 0 || i >= choices.size() || !app.computers().contains(choices.get(i))) return;
                String target = choices.get(i);
                if (what.equals("choose")) app.connect(target);
                else if (what.equals("check")) check(target);
                else {
                    app.forgetComputer(target);
                    draw();
                }
            }
            case "ready" -> { ready = true; draw(); }
            case "tailscale" -> tailscale();
            case "about" -> app.outside(Uri.parse("https://tailscale.com/kb/1151/what-is-tailscale"));
            case "guide" -> app.outside(Uri.parse("https://github.com/gyroid-eth/orrery/blob/master/docs/en/android.md"));
            case "address", "code" -> {
                String address = Main.address(value, what.equals("code"));
                if (address == null) note("That isn’t an address. It looks like my-computer.example.ts.net.");
                else app.connect(address);
            }
            case "again" -> app.open(null);
            default -> app.answered(what);
        }
    }

    private void tailscale() {
        Intent open = app.getPackageManager().getLaunchIntentForPackage(TAILSCALE);
        if (open != null) app.startActivity(open);
        else app.outside(Uri.parse("https://play.google.com/store/apps/details?id=" + TAILSCALE));
    }

    /** Tailscale is a VPN to Android. Another VPN looks the same, and then the computer is not found. */
    static String tailscale(Context c) {
        ConnectivityManager net = c.getSystemService(ConnectivityManager.class);
        for (Network n : net.getAllNetworks()) {
            NetworkCapabilities can = net.getNetworkCapabilities(n);
            if (can != null && can.hasTransport(NetworkCapabilities.TRANSPORT_VPN)) return "on";
        }
        return c.getPackageManager().getLaunchIntentForPackage(TAILSCALE) == null ? "missing" : "off";
    }

    String step() { return state.optString("step"); }
    String why() { return state.optString("why"); }

    void show(String step, String name, String why, String origin) {
        current = origin;
        try { state = new JSONObject().put("step", step).put("name", app.masked() ? "Computer" : name).put("why", why).put("note", ""); } catch (JSONException ignored) { }
        draw();
    }

    private JSONObject anchor;
    void anchor(JSONObject position) {
        try {
            anchor = new JSONObject().put("right", Computers.fraction(position.opt("right")))
                    .put("top", Computers.fraction(position.opt("top")))
                    .put("theme", Computers.theme(position.opt("theme")));
        } catch (JSONException ignored) { anchor = null; }
    }

    private String current;
    private void check(String target) {
        if (replies.putIfAbsent(target, "Checking…") != null) return;
        // DNS and queued connections can outlast the socket timeouts.
        app.main.postDelayed(() -> {
            if (isAttachedToWindow() && replies.replace(target, "Checking…", "No reply"))
                evaluateJavascript("setup.status(" + choices.indexOf(target) + ",'No reply')", null);
        }, 4000);
        checks.execute(() -> {
            java.net.HttpURLConnection con = null;
            int code = 0;
            try {
                con = (java.net.HttpURLConnection) new java.net.URL(target + "/view/demo").openConnection();
                con.setInstanceFollowRedirects(false);
                con.setUseCaches(false);
                con.setRequestMethod("HEAD");
                con.setConnectTimeout(2000);
                con.setReadTimeout(2000);
                code = con.getResponseCode();
            } catch (IOException ignored) {
            } finally { if (con != null) con.disconnect(); }
            String status = code == 200 ? "Ready" : code == 403 ? "Check account" : "No reply";
            app.main.post(() -> {
                if (!isAttachedToWindow()) return;
                replies.put(target, status);
                evaluateJavascript("setup.status(" + choices.indexOf(target) + ",'" + status + "')", null);
            });
        });
    }

    @Override public void destroy() { checks.shutdownNow(); super.destroy(); }

    void note(String text) {
        try { state.put("note", text); } catch (JSONException ignored) { }
        draw();
    }

    void draw() {
        String now = tailscale(app);
        reachable = now.equals("on");
        try {
            JSONArray hosts = new JSONArray();
            java.util.List<String> saved = app.computers();
            boolean menu = step().matches("list|switching|offline");
            state.put("anchor", anchor);
            for (String address : saved) {
                if (!menu && address.equals(current)) continue;
                if (!choices.contains(address)) choices.add(address);
                int index = choices.indexOf(address);
                if (menu && address.equals(current)) state.put("target", index);
                hosts.put(new JSONObject().put("id", index).put("status", replies.get(address))
                        .put("current", menu && address.equals(saved.get(0)))
                        .put("address", app.masked() ? "Computer " + (index+1) : Uri.parse(address).getAuthority())
                        .put("removable", !address.equals(saved.get(0))));
            }
            state.put("hosts", hosts).put("tailscale", now);
        } catch (JSONException ignored) { }
        if (ready) evaluateJavascript("setup.show(" + state + ")", null);
    }

    /** "Back" first leaves the camera or the field. */
    void back(Runnable otherwise) {
        evaluateJavascript("window.setup?.back()", done -> { if (!"true".equals(done)) otherwise.run(); });
    }
}
