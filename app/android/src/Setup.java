package orrery.app;

import android.Manifest;
import android.content.*;
import android.content.pm.PackageManager;
import android.content.res.Configuration;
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
        boolean dark = (getResources().getConfiguration().uiMode & Configuration.UI_MODE_NIGHT_MASK) == Configuration.UI_MODE_NIGHT_YES;
        setBackgroundColor(dark ? 0xff0b0d11 : 0xfff8f6f1);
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

    void show(String step, String name, String why) {
        try { state = new JSONObject().put("step", step).put("name", name).put("why", why).put("note", ""); } catch (JSONException ignored) { }
        draw();
    }

    void note(String text) {
        try { state.put("note", text); } catch (JSONException ignored) { }
        draw();
    }

    void draw() {
        String now = tailscale(app);
        reachable = now.equals("on");
        try { state.put("tailscale", now); } catch (JSONException ignored) { }
        if (ready) evaluateJavascript("setup.show(" + state + ")", null);
    }

    /** "Back" first leaves the camera or the field. */
    void back(Runnable otherwise) {
        evaluateJavascript("window.setup?.back()", done -> { if (!"true".equals(done)) otherwise.run(); });
    }
}
