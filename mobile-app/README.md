# BURHAN (Flutter)

Mobile app for BURHAN: scan or upload a legal document, see risks and plain-language explanations in English or Urdu, ask questions by text or voice.

## Run

```
flutter pub get
flutter run --dart-define=BURHAN_API_URL=http://10.0.2.2:8000
```

The Android project is already in the repository. Do not run `flutter create`.

## Platform setup

**Android** (already applied) `android/app/src/main/AndroidManifest.xml` already declares:

```xml
<uses-permission android:name="android.permission.INTERNET"/>
<uses-permission android:name="android.permission.CAMERA"/>
<uses-permission android:name="android.permission.RECORD_AUDIO"/>
<queries>
  <intent><action android:name="android.speech.RecognitionService"/></intent>
  <intent><action android:name="android.intent.action.TTS_SERVICE"/></intent>
</queries>
```

`minSdk` is 24.

**iOS** (not set up yet; needed before building for iPhone) `ios/Runner/Info.plist`:

```xml
<key>NSCameraUsageDescription</key><string>Scan your documents</string>
<key>NSPhotoLibraryUsageDescription</key><string>Choose photos of documents</string>
<key>NSMicrophoneUsageDescription</key><string>Ask questions by voice</string>
<key>NSSpeechRecognitionUsageDescription</key><string>Turn your voice into text</string>
```

Set the iOS platform to 13.0 in `ios/Podfile`.

## Backend integration

The app talks to the BURHAN API through `ApiRepository` (`lib/data/api_repository.dart`), which implements `BurhanRepository` (`lib/data/repository.dart`). There is no mock data.

Server address (default `http://10.0.2.2:8000`, the Android emulator's route to your computer):

```
flutter run --dart-define=BURHAN_API_URL=http://10.0.2.2:8000
flutter run --dart-define=BURHAN_API_URL=http://192.168.1.20:8000   # a real phone on the same Wi-Fi
```

Users sign up or log in; the app stores the bearer token and sends it as `Authorization: Bearer ...`, and the server only shows a user their own documents. Each install also sends an anonymous `X-Device-Id`, used as a session label and to attach pre-login documents to the account.

Full setup and troubleshooting: `../SETUP.md`.

## Structure

```
lib/
  main.dart, app.dart, theme.dart, models.dart, state.dart
  data/repository.dart
  services/   importer (scan/file/photos), speaker (read aloud)
  widgets/    common, folder_stack
  screens/    splash, onboarding, shell, home, documents, doc_actions,
              scanner, check_pages, doc_type, analyzing, results,
              clause_detail, original_viewer, urdu_clause, ask, voice,
              quiz, settings
```

Fonts (Inter, Tinos, Noto Nastaliq Urdu) load through `google_fonts` on first use and need internet. To work offline, bundle the font files and declare them in `pubspec.yaml`.
