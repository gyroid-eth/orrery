package orrery.app;

import android.app.*;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.media.*;
import android.os.*;

/** Runs only while a conversation runs. Its notification is the way to stop it. */
public class Talk extends Service {
    static final String STOP = "stop";
    private AudioManager audio;
    private AudioFocusRequest focus;
    private PowerManager.WakeLock wake;
    /** The web engine moves a conversation to wired earphones by itself. It hears of Bluetooth ones only with
     *  a permission that this app does not ask for, and its older versions do not tell the page that any are gone. */
    private final AudioDeviceCallback plugs = new AudioDeviceCallback() {
        @Override public void onAudioDevicesAdded(AudioDeviceInfo[] added) {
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
        @Override public void onAudioDevicesRemoved(AudioDeviceInfo[] removed) { tell(); }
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
        if (intent == null || STOP.equals(intent.getAction()) || Main.page == null) {
            stopSelf();
            return START_NOT_STICKY;
        }
        try {
            // Also runs when the person swipes the notification away: it comes back.
            startForeground(1, card(), ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE);
        } catch (RuntimeException e) {
            stopSelf();
            return START_NOT_STICKY;
        }
        if (focus == null && !begin()) {
            stopSelf();
            return START_NOT_STICKY;
        }
        Main.page.talking(true);
        return START_NOT_STICKY;
    }

    private boolean begin() {
        audio = getSystemService(AudioManager.class);
        focus = new AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT)
                .setAudioAttributes(new AudioAttributes.Builder()
                        .setUsage(AudioAttributes.USAGE_MEDIA)
                        .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
                // A call or another app that plays sound ends the conversation.
                .setOnAudioFocusChangeListener(change -> {
                    if (change == AudioManager.AUDIOFOCUS_LOSS
                            || change == AudioManager.AUDIOFOCUS_LOSS_TRANSIENT) stopSelf();
                }).build();
        if (audio.requestAudioFocus(focus) != AudioManager.AUDIOFOCUS_REQUEST_GRANTED) return false;
        wake = getSystemService(PowerManager.class)
                .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "orrery:talk");
        wake.acquire();
        audio.registerAudioDeviceCallback(plugs, null);
        return true;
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
        if (Main.page != null) Main.page.talking(false);
        if (audio != null) audio.unregisterAudioDeviceCallback(plugs);
        if (focus != null) audio.abandonAudioFocusRequest(focus);
        if (wake != null) wake.release();
    }

    @Override public IBinder onBind(Intent intent) { return null; }
}
