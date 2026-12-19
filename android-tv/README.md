# M3U TV for Android

M3U TV is a touch client for M3U Web Picker. Its schedule grid displays the same channel lineup and programme data as the Roku receiver, including channel logos and sports badges. Use the channel categories or search to narrow the grid by channel or programme.

## Connect a tablet

Install the APK on Android 6.0 or newer. Open **M3U TV**, enter the LAN address of your running Picker server, and tap **Connect**. The standard address has the form `http://192.168.1.10:9999`. Use your server's actual IP or host name and port. The tablet and Picker must be able to reach each other. The app saves the address on the tablet.

Swipe up or down to browse channels. Swipe across the schedule or tap **Earlier** or **Later** to change the time. Tap **Now** to return to the current time. Tap a programme for its details. **Start over** is available when Picker supplies a restart link for the current programme.

Tap a channel logo or name to watch live in full-screen landscape. Tap the video to show the playback controls. Tap **Guide** or use Android's Back action to return to the schedule. The screen stays awake while the app is visible. An active stream is released when you return to the guide or leave the app.

## Build

Use JDK 17, Gradle 8.13, Android SDK Platform 36 with extension level 19, and Android SDK Build-Tools 35.0.0. Run this command from this directory in Git Bash.

```bash
gradle :app:assembleDebug :app:testDebugUnitTest :app:lintDebug
```

The APK is at `app/build/outputs/apk/debug/app-debug.apk`. Keep the debug signing key if you plan to install a later development build as an update.
