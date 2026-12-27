package orrery.app;

import android.app.*;
import android.content.*;
import android.os.*;
import android.util.Base64;
import java.security.*;
import java.security.interfaces.*;
import java.security.spec.*;
import java.util.*;
import java.util.function.BiConsumer;
import org.json.*;

/**
 * Web Push without a browser. Google Play services gives this app an address for one computer's key, as it does
 * for Chrome, and passes on what arrives there. Google sees when, and how much, but not the words.
 * The computer needs no change: to it, this is one more browser.
 */
public class Push extends BroadcastReceiver {
    private static final String REGISTER = "com.google.android.c2dm.intent.REGISTER", GMS = "com.google.android.gms";
    private static final int CODE = Base64.URL_SAFE | Base64.NO_WRAP | Base64.NO_PADDING;
    /** Play services says these when it is not ready yet or has no network. */
    private static final Set<String> LATER = Set.of("SERVICE_NOT_AVAILABLE", "AUTHENTICATION_FAILED", "TIMEOUT", "INTERNAL_SERVER_ERROR");
    private static final Handler main = new Handler(Looper.getMainLooper());
    private static boolean busy;

    private static SharedPreferences kept(Context c) { return c.getSharedPreferences("push", Context.MODE_PRIVATE); }

    static boolean possible(Context c) {
        return c.getPackageManager().resolveService(new Intent(REGISTER).setPackage(GMS), 0) != null;
    }

    /** What a browser's PushSubscription.toJSON() gives, or null. */
    static String subscription(Context c) {
        SharedPreferences kept = kept(c);
        String address = kept.getString("address", null);
        if (address == null) return null;
        try {
            return new JSONObject().put("endpoint", "https://fcm.googleapis.com/fcm/send/" + address).put("expirationTime", JSONObject.NULL)
                    .put("keys", new JSONObject().put("p256dh", kept.getString("public", "")).put("auth", kept.getString("auth", ""))).toString();
        } catch (JSONException e) { return null; }
    }

    /** @param server the computer's public key @param done gets the subscription, or null and an error, within three minutes */
    static void subscribe(Context c, String server, BiConsumer<String, String> done) {
        String now = subscription(c);
        if (now != null && server.equals(kept(c).getString("server", ""))) { done.accept(now, null); return; }
        try {
            KeyPair pair = Seal.pair();
            byte[] auth = new byte[16];
            new SecureRandom().nextBytes(auth);
            kept(c).edit().clear().putString("server", server).putString("name", "wp:" + UUID.randomUUID())
                    .putString("private", Base64.encodeToString(pair.getPrivate().getEncoded(), CODE))
                    .putString("public", Base64.encodeToString(Seal.point((ECPublicKey) pair.getPublic()), CODE))
                    .putString("auth", Base64.encodeToString(auth, CODE)).apply();
        } catch (GeneralSecurityException e) { done.accept(null, "KEYS"); return; }
        ask(c, false, 0, (address, error) -> {
            if (address != null) kept(c).edit().putString("address", address).putLong("checked", System.currentTimeMillis()).apply();
            done.accept(subscription(c), error);
        });
    }

    /** The computer drops an address that no longer exists by itself. */
    static void unsubscribe(Context c) {
        if (subscription(c) != null) ask(c, true, 0, (address, error) -> { });
        kept(c).edit().clear().apply();
    }

    static String place(Context c, Intent intent) {
        return Computers.matches(kept(c).getString("name", null), intent.getStringExtra("registration"))
                ? intent.getStringExtra("place") : null;
    }

    /** Once a day: is the address still the same? If not, nothing would arrive, and nobody would notice. */
    static void check(Context c, Runnable stopped) {
        long now = System.currentTimeMillis();
        if (subscription(c) == null || busy || Math.abs(now - kept(c).getLong("checked", 0)) < 86400000) return;
        String before = kept(c).getString("address", "");
        ask(c, false, 3, (address, error) -> {
            if (address == null && LATER.contains(error)) return;
            if (before.equals(address)) { kept(c).edit().putLong("checked", now).apply(); return; }
            kept(c).edit().clear().apply();
            stopped.run();
        });
    }

    /** Asks Play services in the way of Google's own library: a bound service and one message there and back. */
    private static void ask(Context context, boolean delete, int tried, BiConsumer<String, String> done) {
        Context c = context.getApplicationContext();
        String server = kept(c).getString("server", ""), name = kept(c).getString("name", "");
        Bundle ask = new Bundle(), all = new Bundle();
        for (String key : List.of("sender", "subscription", "X-subscription")) ask.putString(key, server);
        for (String key : List.of("subtype", "X-subtype")) ask.putString(key, name);
        ask.putString("scope", "GCM");
        if (delete) for (String key : List.of("delete", "X-delete")) ask.putString(key, "1");
        all.putBoolean("oneWay", false);
        all.putString("pkg", c.getPackageName());
        all.putBundle("data", ask);
        new ServiceConnection() {
            private boolean over;
            private final Messenger back = new Messenger(new Handler(Looper.getMainLooper()) {
                @Override public void handleMessage(Message reply) {
                    Bundle data = reply.getData().getBundle("data");
                    String address = data == null ? null : data.getString("registration_id");
                    end(address, address != null ? null : data == null ? "NONE" : String.valueOf(data.getString("error")));
                }
            });

            void start() {
                busy = true;
                main.postDelayed(() -> end(null, "TIMEOUT"), 20000);
                try { if (!c.bindService(new Intent(REGISTER).setPackage(GMS), this, Context.BIND_AUTO_CREATE)) end(null, "NONE"); }
                catch (SecurityException e) { end(null, "NONE"); }
            }
            @Override public void onServiceConnected(ComponentName service, IBinder binder) {
                Message message = Message.obtain(null, 1, 1, 0);
                message.setData(all);
                message.replyTo = back;
                try { new Messenger(binder).send(message); } catch (RemoteException e) { end(null, "SERVICE_NOT_AVAILABLE"); }
            }
            @Override public void onServiceDisconnected(ComponentName service) { end(null, "SERVICE_NOT_AVAILABLE"); }

            private void end(String address, String error) {
                if (over) return;
                over = true;
                busy = false;
                try { c.unbindService(this); } catch (IllegalArgumentException ignored) { }
                // A phone that has just started, or was never used, answers a minute later.
                if (!name.equals(kept(c).getString("name", null))) return;
                if (address == null && tried < 3 && LATER.contains(error)) main.postDelayed(() -> {
                    if (name.equals(kept(c).getString("name", null))) ask(c, delete, tried + 1, done);
                }, 5000L << 2 * tried);
                else done.accept(address, error);
            }
        }.start();
    }

    @Override public void onReceive(Context c, Intent intent) {
        byte[] body = intent.getByteArrayExtra("rawData");
        SharedPreferences kept = kept(c);
        if (!"com.google.android.c2dm.intent.RECEIVE".equals(intent.getAction()) || body == null || !kept.contains("address")) return;
        try {
            ECPrivateKey key = (ECPrivateKey) KeyFactory.getInstance("EC").generatePrivate(
                    new PKCS8EncodedKeySpec(Base64.decode(kept.getString("private", ""), CODE)));
            show(c, new JSONObject(Seal.open(body, key, Base64.decode(kept.getString("public", ""), CODE), Base64.decode(kept.getString("auth", ""), CODE))));
        } catch (GeneralSecurityException | JSONException | IllegalArgumentException ignored) { }  // Not from this computer.
    }

    /** The same rules as the page's push-sw.js. */
    private static void show(Context c, JSONObject value) {
        String title = value.optString("title"), body = value.optString("body"), tag = value.optString("tag"), agent = value.optString("agent"),
                machine = value.optString("machine");  // Empty for this computer's own agents.
        // Older apps use the sticker deck as a safe fallback for a remote agent.
        String place = machine.isEmpty() && "sticker".equals(value.optString("kind")) ? "#stickers" : "#notify=" + agent + (machine.isEmpty() ? "" : "@" + machine);
        if (title.length() > 320 || body.length() > 1200 || !tag.matches("[a-f0-9]{32}") || !place.matches(Main.PLACES)) return;
        NotificationManager notes = c.getSystemService(NotificationManager.class);
        notes.createNotificationChannel(new NotificationChannel("agents", "Agents", NotificationManager.IMPORTANCE_HIGH));
        notes.notify(tag, 2, new Notification.Builder(c, "agents").setSmallIcon(R.drawable.mark).setColor(0xfff2b65a)
                .setContentTitle(title).setContentText(body).setStyle(new Notification.BigTextStyle().bigText(body))
                .setAutoCancel(true).setOnlyAlertOnce(true)
                .setContentIntent(PendingIntent.getActivity(c, 0, new Intent(c, Main.class).setIdentifier(tag)
                        .putExtra("registration", kept(c).getString("name", null)).putExtra("place", place),
                        PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT)).build());
    }
}
