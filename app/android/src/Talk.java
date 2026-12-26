package orrery.app;

import android.app.*;
import android.content.*;
import android.content.pm.ServiceInfo;
import android.media.*;
import android.os.*;
import org.json.JSONObject;

/** One audible activity at a time. The notification can stop it. */
public class Talk extends Service {
    static final String STOP = "stop";
    static final String READ = "read";
    private static final String STOP_READING = "stop-reading";
    private boolean reading, listening;
    private Reading controls;
    private long pausedUntil;

    // Checked by the existing page watch. Include time asleep without waking the phone.
    boolean paused() { return pausedUntil != 0; }
    boolean expired() { return paused() && SystemClock.elapsedRealtime() >= pausedUntil; }

    private void interrupted() {
        if (controls == null) stopSelf();
        else controls.onPause();
    }
    private final BroadcastReceiver noisy = new BroadcastReceiver() {
        @Override public void onReceive(Context context, Intent intent) {
            if (AudioManager.ACTION_AUDIO_BECOMING_NOISY.equals(intent.getAction())) interrupted();
        }
    };
    private AudioManager audio;
    private AudioFocusRequest focus;
    private PowerManager.WakeLock wake;
    /** The web engine moves a conversation to wired earphones by itself. It hears of Bluetooth ones only with
     *  a permission that this app does not ask for, and its older versions do not tell the page that any are gone. */
    private final AudioDeviceCallback plugs = new AudioDeviceCallback() {
        @Override public void onAudioDevicesAdded(AudioDeviceInfo[] added) {
            if (reading) return;
            AudioDeviceInfo now = audio.getCommunicationDevice();
            // Only while the engine holds the microphone: it chooses when it opens it, and takes the choice back when it closes it.
            if (audio.getMode() == AudioManager.MODE_IN_COMMUNICATION && (now == null
                    || now.getType() == AudioDeviceInfo.TYPE_BUILTIN_SPEAKER || now.getType() == AudioDeviceInfo.TYPE_BUILTIN_EARPIECE))
                for (AudioDeviceInfo device : audio.getAvailableCommunicationDevices())
                    if (device.getType() == AudioDeviceInfo.TYPE_BLUETOOTH_SCO || device.getType() == AudioDeviceInfo.TYPE_BLE_HEADSET) {
                        audio.setCommunicationDevice(device);
                        break;
                    }
            tell();
        }
        @Override public void onAudioDevicesRemoved(AudioDeviceInfo[] removed) {
            if (!reading) { tell(); return; }
            for (AudioDeviceInfo device : removed) if (device.isSink()) { interrupted(); return; }
        }
    };

    /** Whether earphones are there now. Outside call mode the sound also goes to those without a microphone. */
    private void tell() {
        boolean ears = false;
        for (AudioDeviceInfo device : audio.getMode() == AudioManager.MODE_IN_COMMUNICATION
                ? audio.getAvailableCommunicationDevices() : java.util.List.of(audio.getDevices(AudioManager.GET_DEVICES_OUTPUTS)))
            switch (device.getType()) {
                case AudioDeviceInfo.TYPE_WIRED_HEADSET, AudioDeviceInfo.TYPE_WIRED_HEADPHONES, AudioDeviceInfo.TYPE_USB_HEADSET, AudioDeviceInfo.TYPE_USB_DEVICE,
                     AudioDeviceInfo.TYPE_BLUETOOTH_SCO, AudioDeviceInfo.TYPE_BLUETOOTH_A2DP, AudioDeviceInfo.TYPE_BLE_HEADSET, AudioDeviceInfo.TYPE_BLE_SPEAKER,
                     AudioDeviceInfo.TYPE_HEARING_AID -> ears = true;
                default -> { }
            }
        if (Main.page != null) Main.page.plugged(ears);
    }

    @Override public int onStartCommand(Intent intent, int flags, int id) {
        String action = intent == null ? null : intent.getAction();
        if (action != null && action.startsWith("media.")) {
            if (controls != null) controls.command(action.substring(6));
            else if (audio == null) stopSelf();
            return START_NOT_STICKY;
        }
        if (STOP.equals(action) || STOP_READING.equals(action)) {
            if (audio == null || reading == STOP_READING.equals(action)) stopSelf();
            return START_NOT_STICKY;
        }
        if (intent == null || Main.page == null) {
            stopSelf();
            return START_NOT_STICKY;
        }
        if (audio != null && reading != READ.equals(action)) return START_NOT_STICKY;
        reading = READ.equals(action);
        try {
            // Also runs when the person swipes the notification away: it comes back.
            if (reading) startForeground(1, readingCard(), ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PLAYBACK);
            else startForeground(1, card(), ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE);
        } catch (RuntimeException e) {
            stopSelf();
            return START_NOT_STICKY;
        }
        if (audio == null && !begin()) {
            stopSelf();
            return START_NOT_STICKY;
        }
        if (reading) {
            Main.page.reading(this);
            if (Main.page.media != null) refresh(Main.page.media);
        }
        else Main.page.talking(true);
        return START_NOT_STICKY;
    }

    private boolean conversationFocus() {
        focus = new AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT)
                .setAudioAttributes(new AudioAttributes.Builder()
                        .setUsage(AudioAttributes.USAGE_MEDIA)
                        .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
                // A call or another app that plays sound ends the conversation.
                .setOnAudioFocusChangeListener(change -> {
                    if (change == AudioManager.AUDIOFOCUS_LOSS
                            || change == AudioManager.AUDIOFOCUS_LOSS_TRANSIENT) stopSelf();
                }).build();
        return audio.requestAudioFocus(focus) == AudioManager.AUDIOFOCUS_REQUEST_GRANTED;
    }

    private boolean begin() {
        audio = getSystemService(AudioManager.class);
        // WebView already requests focus for each audio source. A second
        // request here would interrupt it, or be interrupted by the next clip.
        if (!reading && !conversationFocus()) return false;
        wake = getSystemService(PowerManager.class)
                .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "orrery:talk");
        wake.acquire();
        audio.registerAudioDeviceCallback(plugs, null);
        if (reading) {
            registerReceiver(noisy, new IntentFilter(AudioManager.ACTION_AUDIO_BECOMING_NOISY));
            listening = true;
        }
        return true;
    }

    void move(JSONObject state) {
        if (controls != null) controls.move(state);
    }

    void refresh(JSONObject state) {
        if (controls == null) controls = new Reading(this);
        boolean paused = state.optBoolean("paused");
        if (paused && wake.isHeld()) {
            wake.release();
            pausedUntil = SystemClock.elapsedRealtime() + 30 * 60_000L;
        } else if (!paused && !wake.isHeld()) {
            pausedUntil = 0;
            wake.acquire();
        }
        getSystemService(NotificationManager.class).notify(1, controls.card(state, readingCard()));
    }

    private Notification readingCard() {
        NotificationChannel channel = new NotificationChannel("reading", "Reading", NotificationManager.IMPORTANCE_LOW);
        getSystemService(NotificationManager.class).createNotificationChannel(channel);
        PendingIntent stop = PendingIntent.getService(this, 4,
                new Intent(this, Talk.class).setAction(STOP_READING), PendingIntent.FLAG_IMMUTABLE);
        return new Notification.Builder(this, "reading")
                .setSmallIcon(R.drawable.mark)
                .setContentTitle("ORRERY")
                .setOngoing(true)
                .setVisibility(Notification.VISIBILITY_PRIVATE)
                .setForegroundServiceBehavior(Notification.FOREGROUND_SERVICE_IMMEDIATE)
                .setContentIntent(PendingIntent.getActivity(this, 2,
                        new Intent(this, Main.class), PendingIntent.FLAG_IMMUTABLE))
                .setDeleteIntent(stop)
                .addAction(new Notification.Action.Builder(null, "Stop", stop).build())
                .build();
    }

    private Notification card() {
        NotificationChannel channel = new NotificationChannel("call", "Conversations", NotificationManager.IMPORTANCE_DEFAULT);
        channel.setSound(null, null);
        getSystemService(NotificationManager.class).createNotificationChannel(channel);
        PendingIntent stop = PendingIntent.getService(this, 1,
                new Intent(this, Talk.class).setAction(STOP), PendingIntent.FLAG_IMMUTABLE);
        return new Notification.Builder(this, "call")
                .setSmallIcon(R.drawable.mark)
                .setContentText("Microphone in use")
                .setOngoing(true)
                .setVisibility(Notification.VISIBILITY_PUBLIC)
                .setForegroundServiceBehavior(Notification.FOREGROUND_SERVICE_IMMEDIATE)
                .setContentIntent(PendingIntent.getActivity(this, 2,
                        new Intent(this, Main.class), PendingIntent.FLAG_IMMUTABLE))
                .setDeleteIntent(PendingIntent.getService(this, 3,
                        new Intent(this, Talk.class), PendingIntent.FLAG_IMMUTABLE))
                // The call style keeps its end button visible without opening the notification.
                .setStyle(Notification.CallStyle.forOngoingCall(
                        new Person.Builder().setName("In a conversation")
                                .setIcon(android.graphics.drawable.Icon.createWithResource(this, R.mipmap.icon)).setImportant(true).build(), stop))
                .build();
    }

    @Override public void onDestroy() {
        if (controls != null) controls.release();
        if (Main.page != null) {
            if (reading) Main.page.reading(null);
            else Main.page.talking(false);
        }
        if (listening) unregisterReceiver(noisy);
        if (audio != null) audio.unregisterAudioDeviceCallback(plugs);
        if (focus != null) audio.abandonAudioFocusRequest(focus);
        if (wake != null && wake.isHeld()) wake.release();
    }

    @Override public IBinder onBind(Intent intent) { return null; }
}
