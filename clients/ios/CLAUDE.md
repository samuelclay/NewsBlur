# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Build Commands

Open in Xcode:
```bash
open NewsBlur.xcodeproj
```

Build from command line (**always use "NewsBlur" scheme**, not "NewsBlur Alpha"):
```bash
xcodebuild -project NewsBlur.xcodeproj -scheme "NewsBlur" -sdk iphonesimulator -destination 'platform=iOS Simulator,name=iPhone 16e' build
```

Run tests:
```bash
xcodebuild -project NewsBlur.xcodeproj -scheme "NewsBlur" -sdk iphonesimulator -destination 'platform=iOS Simulator,name=iPhone 16e' test
```

### Writing unit tests that stay green on CI

GitHub's macOS runners have 3 slow cores. The main thread and low-priority queues stall for seconds, and WebKit has taken 18 seconds there (52 locally) just to launch a WebContent process. Rules for `NewsBlurTests`:
- Wait on the real condition, never a fixed sleep. Waits on work the test does not schedule itself (real `WKWebView` navigation, fonts or layout, production background queues, UIKit transitions) use `SimulatorTestTiming.realWorkTimeout`, not a few seconds.
- A semaphore that holds a worker for the test must only be released by the test (`wait(timeout: .now() + SimulatorTestTiming.realWorkTimeout)`). A gate that releases itself after 2 seconds lets the held work run early when the main thread stalls.
- Production real-time deadlines race fixture code. `StoryLoadPage` gives the one-second font fallback in `StoryDetailObjCViewController.m` a 60 second deadline; tests of that fallback set `fontPreparationDeadline = 1`.
- Use real WebKit only when the test is about WebKit. For incidental geometry, give a `WKWebView` subclass its own scroll view (see `FirstPageArticleWebView` and `RecordedStoryLoadWebView`).
- Count work done off main with a thread-aware, locked counter; a plain counter races the worker.
- A short inverted expectation (nothing should happen) can stay short: a stall can hide a late event but never fails a correct test.

## App Store Releases

- **Always release automatically after Apple approves the submission.** Select "Automatically release this version" in App Store Connect. This is Sam's standing preference; do not ask again unless he explicitly requests a manual hold for a particular release.
- A request to release authorizes uploading the build and submitting it for App Review. Continue through submission and verify the App Review record says "Waiting for Review" or "In Review". An uploaded or processed build alone is not a submitted release.
- Before bumping versions, check the live App Store version, App Store Connect build numbers, and changes since the previous release. For a patch release, increment the patch version and build number consistently across the app and extensions in `NewsBlur.xcodeproj/project.pbxproj`.
- Write release notes from the actual included iOS changes. Commit the version bump and release instructions on `main` when requested, then push the release commit and an `iOS_<version>` tag for the exact source used to build.
- Use a public, App Store-supported Xcode toolchain. Check `xcodebuild -version`; if the selected toolchain is a beta, use `DEVELOPER_DIR` for the installed public Xcode without changing the global selection. The current public installation is `~/Applications/Xcode-27.0.app`; verify that path/version before reuse.
- Use the `NewsBlur` scheme, Release configuration, and `generic/platform=iOS` destination to archive. Validate the archive's version/build and signing, upload it, wait for processing, attach the matching build to the new iOS version, and submit it with automatic release after approval selected.
- Report source commit/tag, version/build, and the verified App Store submission state separately. Do not describe a build awaiting Apple review as already available to users.

## Architecture Overview

### Language Mix
The app uses **Objective-C** as the primary language with **Swift** for newer components. Swift-ObjC bridging is done through `Other Sources/BridgingHeader.h`.

**IMPORTANT: All new files must be written in Swift, not Objective-C.** When creating new classes:
- Use Swift with `@objc` and `@objcMembers` annotations if the class needs to be called from ObjC code
- Swift classes are automatically available to ObjC via the generated `NewsBlur-Swift.h` header
- Only modify existing ObjC files; never create new `.h`/`.m` files

### Key Classes

- **NewsBlurAppDelegate** (`Classes/NewsBlurAppDelegate.h/m`): Central singleton managing app state, navigation, feeds data, offline storage, and network operations. Access via `NewsBlurAppDelegate.shared`.

- **StoriesCollection** (`Classes/StoriesCollection.h/m`): Manages the current collection of stories being displayed (feed, folder, river view). Handles story state (read/unread/saved) and navigation.

- **ThemeManager** (`Classes/ThemeManager.h/m`): Handles app theming (Light/Sepia/Medium/Dark). Uses macros like `UIColorFromRGB()` and `UIColorFromLightDarkRGB()`.

### Theme Colors

The app supports 4 themes: Light, Warm (Sepia), Medium (Gray), and Dark (Black). Use `UIColorFromLightSepiaMediumDarkRGB()` macro to specify colors for all themes.

| Purpose | Light | Warm/Sepia | Medium | Dark |
|---------|-------|------------|--------|------|
| Navigation bar | `0xE3E6E0` | `0xF3E2CB` | `0x333333` | `0x222222` |
| View background (gray) | `0xd7dadf` | `0xE8DED0` | `0x333333` | `0x111111` |
| Content background (white) | `0xFFFFFF` | `0xFAF5ED` | `0x333333` | `0x111111` |
| Section header background | `0xf4f4f4` | `0xF3E2CB` | `0x333333` | `0x222222` |
| Section header text | `0x8F918B` | `0x8B7B6B` | `0x8F918B` | `0x8F918B` |
| Grid/card background | `0xECEEEA` | `0xF3E2CB` | `0x333333` | `0x222222` |
| Separator | `0xE9E8E4` | `0xD4C8B8` | `0x333333` | `0x222222` |

**Important:** When adding colors to modals/popovers, always use `UIColorFromLightSepiaMediumDarkRGB()` instead of `UIColorFromRGB()` to ensure correct colors in Warm theme. The generic `UIColorFromRGB()` applies a matrix transformation that can produce unintended yellow tints for gray colors.

### View Controller Hierarchy

The app uses a **three-column UISplitViewController** layout:
1. **FeedsViewController** (Swift): Feed list sidebar
2. **FeedDetailViewController** (Swift): Story list
3. **DetailViewController** (Swift): Story content

Many view controllers have both ObjC and Swift versions:
- `FeedsObjCViewController.m` / `FeedsViewController.swift`
- `FeedDetailObjCViewController.m` / `FeedDetailViewController.swift`
- `StoryPagesObjCViewController.m` / `StoryPagesViewController.swift`
- `StoryDetailObjCViewController.m` / `StoryDetailViewController.swift`

### SwiftUI Components
Newer UI components use SwiftUI:
- `FeedDetailCardView.swift`, `FeedDetailGridView.swift` - Story cards
- `TrainerView.swift`, `TrainerCapsule.swift` - Intelligence trainer
- `Story.swift`, `Feed.swift` - Data models

### App Extensions

- **Share Extension**: For sharing URLs to NewsBlur (`Share Extension/`)
- **Widget Extension**: Home screen widget (`Widget Extension/`)
- **Story Notification Service Extension**: Push notification handling (`Story Notification Service Extension/`)

### Networking

Uses **AFNetworking** for HTTP requests. API calls go through `NewsBlurAppDelegate`:
```objc
[appDelegate GET:@"/reader/feeds" parameters:nil success:^(...) {...} failure:^(...) {...}];
[appDelegate POST:@"/reader/mark_story_as_read" parameters:params success:^(...) {...} failure:^(...) {...}];
```

### Offline Storage

Uses **FMDB** (SQLite wrapper) for local database:
- `database` property on NewsBlurAppDelegate
- Offline sync via `Classes/offline/` (OfflineFetchStories, OfflineFetchText, OfflineFetchImages)

Uses **PINCache** for image caching (`cachedFavicons`, `cachedStoryImages`).

### Story Display

Story content is rendered in WKWebView with:
- `static/storyDetailView.js` - Story interaction JavaScript
- `static/storyDetailView.css` - Base styles
- `static/storyDetailView{Light,Sepia,Medium,Dark}.css` - Theme variants

## Targets & Schemes

| Scheme | Bundle ID | Purpose |
|--------|-----------|---------|
| NewsBlur | com.newsblur.NewsBlur | Production release |
| NewsBlur Alpha | com.newsblur.NB-Alpha | Development/testing |
| Widget Extension | com.newsblur.NewsBlur.widget | Home screen widget |
| Share Extension | com.newsblur.NewsBlur.Share-Extension | Share sheet |

## Code Style

- **Objective-C**: Standard Apple conventions
- **Swift**: Swift 5.0, iOS 14.0+ deployment target (17.0 for widgets)
- XIB files are used for some view controllers alongside storyboards
- Main storyboard: `Resources/MainInterface.storyboard`

## Third-Party Libraries (in Other Sources/)

- **AFNetworking**: HTTP networking
- **FMDB**: SQLite database wrapper
- **PINCache**: Disk/memory caching
- **MBProgressHUD**: Loading indicators
- **MCSwipeTableViewCell**: Swipeable table cells
- **InAppSettingsKit**: Settings UI
- **OnePasswordExtension**: 1Password integration

## iOS Simulator Testing

**IMPORTANT**: Always use the **"NewsBlur"** scheme (NOT "NewsBlur Alpha" / "NB Alpha").

**IMPORTANT**: Always use `run_ios.py` for ALL simulator interactions (screenshots, taps, builds, installs). Do NOT use Chrome DevTools MCP server, `xcrun simctl`, or `idb` directly — `run_ios.py` wraps these and handles PATH setup automatically.

### Choosing a Device

Preferred devices for testing:
- **iPhone 16e** simulator (default simulator)
- **Clay Phone** (physical device)
- **ClayPad** (physical device / iPad)

### Choosing a Simulator

1. Run `python3 run_ios.py list` to see available simulators
2. Use whichever device is already **Booted** (marked with `<-- BOOTED` in the list)
3. If no device is booted, boot an **iPhone 16e** on the latest available iOS version: `xcrun simctl boot <UDID>`

### run_ios.py - Simulator Control Script

**IMPORTANT: You must specify a simulator UDID.** First run `list` to find the booted device, then pass the UDID via `--udid`:

```bash
# Step 1: Find available simulators and their UDIDs
python3 run_ios.py list

# Step 2: Use --udid with any action
python3 run_ios.py --udid <UDID> tap:<x>,<y>              # Tap at coordinates
python3 run_ios.py --udid <UDID> sleep:<seconds>          # Wait
python3 run_ios.py --udid <UDID> swipe:<x1>,<y1>,<x2>,<y2> # Swipe
python3 run_ios.py --udid <UDID> screenshot:/tmp/shot.png  # Take screenshot
python3 run_ios.py --udid <UDID> launch                    # Launch NewsBlur
python3 run_ios.py --udid <UDID> terminate                 # Kill NewsBlur
python3 run_ios.py --udid <UDID> install                   # Install from DerivedData

# Chain multiple actions
python3 run_ios.py --udid <UDID> launch sleep:2 tap:175,600 sleep:1 screenshot:/tmp/result.png
```

### Screenshot Coordinate Mapping (iPhone 16e)

Screenshots from `run_ios.py` are 1170x2532 pixels, but tap coordinates use the simulator window size (384x824). To convert screenshot pixel coordinates to tap coordinates:

| Dimension | Screenshot | Simulator | Scale Factor |
|-----------|------------|-----------|--------------|
| Width     | 1170       | 384       | 3.047        |
| Height    | 2532       | 824       | 3.073        |

**Conversion formula:**
```
tap_x = screenshot_x / 3.047
tap_y = screenshot_y / 3.073
```

**IMPORTANT:** When viewing screenshots, Claude sees a scaled-down thumbnail (not the full 1170x2532). You must estimate coordinates in the **full resolution screenshot space**, not the displayed thumbnail. Think in terms of the 1170x2532 coordinate system:

- Estimate vertical position by counting UI elements and their approximate pixel heights in a 2532px tall screen
- Status bar: ~100px, headers: ~150px, list rows: ~120px each
- Then apply the division formula to convert to tap coordinates

**Examples:**
- Settings cog at screenshot position (1100, 2420) → tap coordinates (361, 788)
- List item 8 rows down at screenshot position (400, 1190) → tap coordinates (131, 387)

## Manual Simulator Commands (reference only — prefer run_ios.py)

- **Boot a simulator**: `xcrun simctl boot <UDID>`
- **Stream logs**: `xcrun simctl spawn booted log stream --predicate 'process == "NewsBlur"'`
- **Build for simulator**: `xcodebuild -project NewsBlur.xcodeproj -scheme "NewsBlur" -destination 'id=<UDID>' -configuration Debug build`

## Physical Device Install (Direct Wi-Fi/USB First, Tailscale OTA Fallback)

1. **Always check CoreDevice first (`xcrun devicectl list devices`)**: whenever the target physical iPhone (such as `ClayPhone Duo`) is `available (paired)` over Wi-Fi or USB, install and launch directly (`xcrun devicectl device install app --device <UDID> <App.app>` and `xcrun devicectl device process launch --device <UDID> --terminate-existing <bundleID>`) instead of serving an OTA `.ipa` download link.
2. **Fall back to Over-the-Air (OTA) `.ipa` install via Tailscale Serve** only when the physical device is unreachable via USB/CoreDevice (or OTA is explicitly requested):

1. **Find this Mac's Tailscale HTTPS hostname** without overwriting existing mounts:
   - Use `/Applications/Tailscale.app/Contents/MacOS/Tailscale serve status` (or `status --json` → `Self.DNSName` without trailing `.`) to get `https://<host>.<tailnet>.ts.net`.
   - Always mount on an app-specific subpath (e.g. `/nb-alpha`) with `--set-path` so existing proxies stay intact.
   - Always serve on port 10443 (`--https=10443`) and put `:10443` in every URL. Without it `tailscale serve` takes port 443, which stops Docker from publishing NewsBlur's haproxy and breaks `https://localhost` with `ERR_SSL_PROTOCOL_ERROR`.
2. **Archive & export a standalone `.ipa` + `manifest.plist`** into the gitignored `clients/ios/build/ota/` directory:
   - Archive with `-destination 'generic/platform=iOS' -allowProvisioningUpdates`. For `NewsBlur Alpha` (`Debug` config), pass `-configuration Debug ENABLE_DEBUG_DYLIB=NO` so Xcode emits a standalone binary without `.debug.dylib` / `__preview.dylib` shims.
   - Verify `embedded.mobileprovision` inside both the `.app` and embedded `PlugIns/*.appex` includes the target device UDID (`security cms -D -i .../embedded.mobileprovision`).
   - Export with `xcodebuild -exportArchive -exportOptionsPlist ExportOptions.plist -allowProvisioningUpdates` using `method = development`, `signingStyle = automatic`, team ID `HR7P97SD72`, and a `manifest` dict (`appURL`, 57×57 `displayImageURL`, 512×512 `fullSizeImageURL`) pointing to `https://<host>.<tailnet>.ts.net:10443/nb-alpha/...`.
3. **Serve over local threaded HTTP + `tailscale serve`**:
   - The macOS App Store Tailscale sandbox does not support serving local paths directly, so run a threaded Python HTTP server on an unused localhost port (`127.0.0.1:8788`) with explicit MIME types (`.plist` → `application/xml`, `.ipa` → `application/octet-stream`, `.png` → `image/png`, `.html` → `text/html; charset=utf-8`) and `Cache-Control: no-store`.
   - Serve an `index.html` with absolute `/nb-alpha/...` asset paths and a button linking to `itms-services://?action=download-manifest&url=https://<host>.<tailnet>.ts.net:10443/nb-alpha/manifest.plist`.
   - Expose with `/Applications/Tailscale.app/Contents/MacOS/Tailscale serve --bg --https=10443 --set-path /nb-alpha http://127.0.0.1:8788`, verify `HTTP/2 200` + `Content-Type` via `curl -sSI`, and open `https://<host>.<tailnet>.ts.net:10443/nb-alpha/` in **Safari** on the iPhone to install.
