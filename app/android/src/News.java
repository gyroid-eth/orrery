package orrery.app;

import android.app.Activity;
import android.content.*;
import android.content.pm.PackageManager;
import android.os.*;
import java.io.IOException;
import java.net.*;
import java.util.function.Predicate;
import java.util.regex.*;

/** Is there a newer APK on GitHub? Asks once a day, and says nothing about the phone, the computer or the person. */
final class News {
    /** Always the APK of the newest release. */
    static final String APK = "https://github.com/gyroid-eth/orrery/releases/latest/download/ORRERY-Android.apk";
    private static final Pattern PLACE = Pattern.compile("/releases/download/([0-9]{4}(\\.[0-9]{1,3}){2,3})/");

    /** @param tell shows the version, and is true if it could. Each version is shown once. */
    static void look(Activity app, Predicate<String> tell) {
        SharedPreferences kept = app.getSharedPreferences("news", Context.MODE_PRIVATE);
        String mine;
        try { mine = app.getPackageManager().getPackageInfo(app.getPackageName(), 0).versionName; }
        catch (PackageManager.NameNotFoundException e) { return; }
        long now = System.currentTimeMillis();
        if (!mine.matches("[0-9.]+") || Math.abs(now - kept.getLong("at", 0)) < 86400000) return;
        kept.edit().putLong("at", now).apply();
        Handler main = new Handler(Looper.getMainLooper());
        new Thread(() -> {
            try {
                String place = next(APK);  // Names the newest release, even one without an APK.
                Matcher found = PLACE.matcher(place == null ? "" : place);
                if (!found.find() || !newer(found.group(1), mine) || next(place) == null) return;
                main.post(() -> {
                    if (!found.group(1).equals(kept.getString("told", "")) && tell.test(found.group(1)))
                        kept.edit().putString("told", found.group(1)).apply();
                });
            } catch (IOException | RuntimeException ignored) { }  // Tomorrow again.
        }).start();
    }

    /** Where the address leads, or null if there is nothing. */
    private static String next(String address) throws IOException {
        HttpURLConnection ask = (HttpURLConnection) new URL(address).openConnection();
        ask.setInstanceFollowRedirects(false);
        ask.setRequestMethod("HEAD");
        ask.setRequestProperty("User-Agent", "ORRERY");  // Android would name the phone.
        ask.setConnectTimeout(10000);
        ask.setReadTimeout(10000);
        try { return ask.getResponseCode() / 100 == 3 ? ask.getHeaderField("Location") : null; } finally { ask.disconnect(); }
    }

    static boolean newer(String that, String mine) {
        String[] a = that.split("\\."), b = mine.split("\\.");
        for (int i = 0; i < Math.max(a.length, b.length); i++) {
            int x = i < a.length ? Integer.parseInt(a[i]) : 0, y = i < b.length ? Integer.parseInt(b[i]) : 0;
            if (x != y) return x > y;
        }
        return false;
    }
}
