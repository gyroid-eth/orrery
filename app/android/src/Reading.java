package orrery.app;

import android.app.*;
import android.content.Intent;
import android.graphics.*;
import android.graphics.drawable.Icon;
import android.media.MediaMetadata;
import android.media.session.MediaSession;
import android.media.session.PlaybackState;
import android.os.Bundle;
import android.util.Base64;
import org.json.JSONObject;
import static android.media.session.PlaybackState.*;
import static android.media.MediaMetadata.*;

/** System transport controls. WebView owns the audio, its focus and the sentence boundaries. */
final class Reading extends MediaSession.Callback {
    private final Talk service;
    private final MediaSession session;
    private static final int BACK = android.R.drawable.ic_media_rew, FORWARD = android.R.drawable.ic_media_ff;
    private static final long KEYS = ACTION_PLAY | ACTION_PAUSE | ACTION_PLAY_PAUSE | ACTION_STOP
            | ACTION_REWIND | ACTION_FAST_FORWARD | ACTION_SKIP_TO_PREVIOUS | ACTION_SKIP_TO_NEXT;

    Reading(Talk service) {
        this.service = service;
        session = new MediaSession(service, "Reading");
        session.setCallback(this);
    }

    void release() { session.release(); }
    void command(String action) {
        if (Main.page != null && session.isActive()) Main.page.control(action);
    }
    @Override public void onPlay() { command("play"); }
    @Override public void onPause() { command("pause"); }
    @Override public void onStop() { command("stop"); }
    @Override public void onSkipToNext() { command("nexttrack"); }
    @Override public void onSkipToPrevious() { command("previoustrack"); }
    @Override public void onRewind() { command("seekbackward"); }
    @Override public void onFastForward() { command("seekforward"); }
    private long duration;
    @Override public void onSeekTo(long ms) {
        if (duration > 0 && session.isActive() && Main.page != null)
            Main.page.seek((double) ms / duration);
    }
    @Override public void onCustomAction(String action, Bundle extras) {
        if ("seekbackward".equals(action)) onRewind();
        if ("seekforward".equals(action)) onFastForward();
    }

    private Notification.Action button(int icon, String label, String action) {
        Intent intent = new Intent(service, Talk.class).setAction("media." + action);
        return new Notification.Action.Builder(Icon.createWithResource(service, icon), label,
                PendingIntent.getService(service, 5, intent, PendingIntent.FLAG_IMMUTABLE)).build();
    }

    private String previous = "";
    private Bitmap cover;

    // System UI can show the square or crop its central strip for a wide card.
    private Bitmap orbit(Bitmap face) {
        final int navy = 0xff101929, gold = 0xfff2b65a;
        Bitmap art = Bitmap.createBitmap(448, 448, Bitmap.Config.ARGB_8888);
        Canvas canvas = new Canvas(art);
        canvas.translate(288, 224);
        Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
        p.setShader(new RadialGradient(0, 0, 270, 0xff344a6d, navy, Shader.TileMode.CLAMP));
        canvas.drawPaint(p);
        p.setShader(null);
        canvas.save();
        canvas.rotate(-28);
        p.setColor(gold);
        p.setStyle(Paint.Style.STROKE);
        p.setStrokeWidth(2);
        p.setAlpha(130);
        canvas.drawOval(-198, -54, 198, 54, p);
        canvas.rotate(83);
        canvas.drawOval(-177, -66, 177, 66, p);
        canvas.restore();
        p.setStyle(Paint.Style.FILL);
        p.setAlpha(255);
        canvas.drawCircle(-175, 93, 7, p);
        canvas.drawCircle(0, 0, 100, p);
        p.setColor(navy);
        canvas.drawCircle(0, 0, 98, p);
        Path disc = new Path();
        disc.addCircle(0, 0, 96, Path.Direction.CW);
        canvas.clipPath(disc);
        int[] pixels = new int[64 * 64];
        face.getPixels(pixels, 0, 64, 0, 0, 64, 64);
        for (int i = 0; i < pixels.length; i++)
            pixels[i] = Color.blue(pixels[i]) < 128 ? navy : 0xfff4e5c9;
        p.setFilterBitmap(false);
        canvas.drawBitmap(Bitmap.createBitmap(pixels, 64, 64, Bitmap.Config.ARGB_8888),
                null, new Rect(-96, -96, 96, 96), p);
        // Leave the right edge bright, shade the area behind long white titles.
        p.setShader(new LinearGradient(-25, 0, 65, 0, 0x99101929, 0x00101929, Shader.TileMode.CLAMP));
        canvas.drawPaint(p);
        return art;
    }

    private Bitmap decode(String data, int size) {
        if (data.isEmpty() || data.length() > 32768) return null;
        try {
            byte[] bytes = Base64.decode(data, Base64.DEFAULT);
            BitmapFactory.Options bounds = new BitmapFactory.Options();
            bounds.inJustDecodeBounds = true;
            BitmapFactory.decodeByteArray(bytes, 0, bytes.length, bounds);
            if (bounds.outWidth == size && bounds.outHeight == size)
                return BitmapFactory.decodeByteArray(bytes, 0, bytes.length);
        } catch (IllegalArgumentException ignored) { }
        return null;
    }

    private Bitmap artwork(String art, String badge, boolean local) {
        Bitmap face = decode(art, 64);
        if (face == null) return null;
        Bitmap result = orbit(face), logo = decode(badge, 36);
        if (logo == null && !local) return result;
        Canvas c = new Canvas(result);
        c.translate(222, 162);
        Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
        Path seat = new Path();
        if (local) {
            seat.moveTo(32, 0);
            for (int i = 1; i < 6; i++)
                seat.lineTo(32 * (float)Math.cos(i*Math.PI/3), 32 * (float)Math.sin(i*Math.PI/3));
            seat.close();
        } else seat.addCircle(0, 0, 30, Path.Direction.CW);
        p.setColor(0xff101929);
        c.drawPath(seat, p);
        p.setStyle(Paint.Style.STROKE);
        p.setStrokeWidth(2);
        p.setColor(0xffefbb6a);
        c.drawPath(seat, p);
        if (logo != null) c.drawBitmap(logo, -18, -18, null);
        return result;
    }

    void move(JSONObject state) {
        boolean paused = state.optBoolean("paused");
        JSONObject motion = state.optJSONObject("motion");
        boolean bar = duration > 0 && motion != null;
        int mode = paused ? STATE_PAUSED : bar && motion.optBoolean("waiting") ? STATE_BUFFERING : STATE_PLAYING;
        session.setPlaybackState(new PlaybackState.Builder().setActions(bar ? KEYS | ACTION_SEEK_TO : KEYS)
                .addCustomAction("seekbackward", "Back 10 seconds", BACK)
                .addCustomAction("seekforward", "Forward 10 seconds", FORWARD)
                .setState(mode, bar ? motion.optLong("ms") : PLAYBACK_POSITION_UNKNOWN,
                        mode != STATE_PLAYING ? 0 : bar ? (float)motion.optDouble("speed", 1) : 1).build());
    }

    Notification card(JSONObject state, Notification hidden) {
        boolean paused = state.optBoolean("paused");
        String title = state.optString("title", "ORRERY"), artist = state.optString("artist");
        String art = state.optString("art"), badge = state.optString("badge");
        boolean local = state.optBoolean("local");
        String key = art + ":" + badge + ":" + local;
        if (!previous.equals(key)) {
            cover = artwork(art, badge, local);
            previous = key;
        }
        session.setSessionActivity(hidden.contentIntent);
        duration = state.optLong("duration");
        MediaMetadata.Builder metadata = new MediaMetadata.Builder().putString(METADATA_KEY_TITLE, title)
                .putString(METADATA_KEY_ARTIST, artist).putBitmap(METADATA_KEY_ALBUM_ART, cover);
        if (duration > 0) metadata.putLong(METADATA_KEY_DURATION, duration);
        session.setMetadata(metadata.build());
        move(state);
        session.setActive(true);
        // Android 13+ takes its buttons from PlaybackState. Earlier releases use these actions.
        return new Notification.Builder(service, "reading").setSmallIcon(R.drawable.mark)
                .setContentIntent(hidden.contentIntent).setDeleteIntent(hidden.deleteIntent)
                .setVisibility(Notification.VISIBILITY_PRIVATE).setPublicVersion(hidden)
                .setContentTitle(title).setContentText(artist).setLargeIcon(cover).setOngoing(!paused)
                .setOnlyAlertOnce(true).setShowWhen(false)
                .setStyle(new Notification.MediaStyle().setMediaSession(session.getSessionToken())
                        .setShowActionsInCompactView(1, 2, 3))
                .addAction(button(android.R.drawable.ic_media_previous, "Previous sentence", "previoustrack"))
                .addAction(button(BACK, "Back 10 seconds", "seekbackward"))
                .addAction(paused ? button(android.R.drawable.ic_media_play, "Play", "play")
                                  : button(android.R.drawable.ic_media_pause, "Pause", "pause"))
                .addAction(button(FORWARD, "Forward 10 seconds", "seekforward"))
                .addAction(button(android.R.drawable.ic_media_next, "Next sentence", "nexttrack"))
                .build();
    }
}
