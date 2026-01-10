# ClipLink Technical Architecture & MVP Implementation Plan

**Version:** 1.0
**Status:** Proposal
**Author:** Claude (Architecture Assistant)
**Date:** 2026-01-10

---

## Executive Summary

This document proposes a minimal, fast-to-ship architecture for ClipLink v1. The design prioritizes:
- **Speed to MVP**: Ship in 2-4 weeks of focused development
- **Windows + OBS integration**: First-class support, no compromises
- **Minimal surface area**: Fewer moving parts = fewer bugs

---

## 1. Architecture Overview

```
┌─────────────────────────────────────────────────────────────────┐
│                         WINDOWS DESKTOP                          │
│  ┌─────────────────┐     ┌─────────────────────────────────┐    │
│  │       OBS       │────▶│         ClipLink App            │    │
│  │  (Replay Buffer)│     │  ┌─────────┐  ┌──────────────┐  │    │
│  │                 │◀────│  │WebSocket│  │ File Watcher │  │    │
│  └─────────────────┘     │  │  Client │  │              │  │    │
│                          │  └─────────┘  └──────────────┘  │    │
│                          │        │              │          │    │
│                          │        ▼              ▼          │    │
│                          │  ┌──────────────────────────┐   │    │
│                          │  │     Encode + Upload      │   │    │
│                          │  │      (FFmpeg + S3)       │   │    │
│                          │  └──────────────────────────┘   │    │
│                          └─────────────────────────────────┘    │
└─────────────────────────────────────────────────────────────────┘
                                      │
                                      │ HTTPS (Upload)
                                      ▼
┌─────────────────────────────────────────────────────────────────┐
│                           BACKEND                                │
│  ┌──────────────────┐    ┌─────────────────┐                    │
│  │   Cloudflare R2  │◀───│  Upload Worker  │                    │
│  │  (S3-compatible) │    │  (Presigned URL)│                    │
│  └────────┬─────────┘    └─────────────────┘                    │
│           │                                                      │
│           ▼                                                      │
│  ┌──────────────────┐    ┌─────────────────┐                    │
│  │  Cloudflare CDN  │───▶│   Web Player    │                    │
│  │                  │    │ (Static HTML5)  │                    │
│  └──────────────────┘    └─────────────────┘                    │
└─────────────────────────────────────────────────────────────────┘
```

---

## 2. Technology Decisions

### 2.1 Desktop App: **Tauri** (not Electron)

| Factor | Tauri | Electron |
|--------|-------|----------|
| Binary size | ~8MB | ~150MB+ |
| RAM usage | 30-50MB | 150-300MB |
| Startup time | <1s | 2-4s |
| Windows native | Excellent | Good |
| Rust ecosystem | FFmpeg bindings | Node.js |

**Decision: Tauri**

**Rationale:**
- Gamers already have Chrome/Edge (WebView2 is pre-installed on Win10/11)
- Smaller footprint means faster install and less "bloat" perception
- Rust's `tokio` gives us fast async I/O for file watching + uploads
- FFmpeg bindings in Rust are mature

**Shortcut taken:** Requires WebView2 runtime (pre-installed on Windows 10 1803+ and Windows 11). We will NOT bundle WebView2 - users on older Windows must install it manually.

### 2.2 OBS Integration: **obs-websocket**

OBS 28+ bundles obs-websocket v5. We connect via WebSocket on `localhost:4455`.

**Key commands:**
- `GetReplayBufferStatus` - Check if replay buffer is active
- `SaveReplayBuffer` - Trigger save
- `GetLastReplayBufferReplay` - Get saved file path (OBS 30+)

**Assumption:** User has OBS 28+ installed with WebSocket enabled. We will provide a one-time setup guide.

**Shortcut taken:** For OBS <30, we cannot get the file path directly. We'll use file system watching as fallback (monitor OBS recording directory for new files).

### 2.3 Video Processing: **Bundled FFmpeg**

We bundle a static FFmpeg build (~50MB) to avoid "install FFmpeg" friction.

**Encoding preset:**
```bash
ffmpeg -i input.mkv \
  -c:v libx264 -preset veryfast -crf 28 \
  -vf "scale=-2:720" \
  -c:a aac -b:a 128k \
  -movflags +faststart \
  output.mp4
```

**Targets:**
- 720p output
- ~1.5-2MB per 15 seconds
- <5 second encode time for 30s clip on mid-range CPU

**Assumption:** OBS outputs to MKV or MP4. We'll handle both.

### 2.4 Backend: **Cloudflare Workers + R2**

| Component | Choice | Why |
|-----------|--------|-----|
| Object Storage | Cloudflare R2 | Free egress, S3-compatible |
| CDN | Cloudflare (built-in) | Zero config |
| Upload API | Cloudflare Worker | Serverless, presigned URLs |
| Player Hosting | Cloudflare Pages | Free, fast |

**Cost estimate (MVP scale):**
- R2: $0.015/GB/month storage, $0 egress
- Workers: 100k requests/day free tier
- **Monthly cost for 1000 clips/month: ~$0.50**

**Shortcut taken:** No database. Clip metadata (expiration, etc.) embedded in filename: `{uuid}_{expires_timestamp}.mp4`

### 2.5 Web Player: **Vanilla HTML5**

No React, no framework. Single HTML file with inline CSS/JS.

```html
<!DOCTYPE html>
<html>
<head>
  <meta property="og:type" content="video.other">
  <meta property="og:video" content="https://clips.example.com/{id}.mp4">
  <meta property="og:video:type" content="video/mp4">
  <meta property="og:image" content="https://clips.example.com/{id}_thumb.jpg">
</head>
<body>
  <video controls autoplay playsinline>
    <source src="{url}" type="video/mp4">
  </video>
</body>
</html>
```

**Assumption:** We generate a thumbnail during encode (FFmpeg can extract a frame). This enables Discord/iMessage rich previews.

---

## 3. Data Flow (Happy Path)

```
1. User presses hotkey (e.g., Ctrl+Shift+S)
         │
         ▼
2. ClipLink sends "SaveReplayBuffer" to OBS WebSocket
         │
         ▼
3. OBS saves replay buffer to configured directory
         │
         ▼
4. ClipLink detects new file (via GetLastReplayBufferReplay or file watcher)
         │
         ▼
5. FFmpeg encodes to 720p MP4 (in temp directory)
         │
         ▼
6. ClipLink requests presigned upload URL from Worker
         │
         ▼
7. ClipLink uploads MP4 directly to R2 (PUT request)
         │
         ▼
8. ClipLink copies shareable link to clipboard
         │
         ▼
9. System tray notification: "Link copied! ✓"
```

**Target time budget:**
- Steps 1-4: ~1 second
- Step 5: ~3-5 seconds (encoding)
- Steps 6-8: ~2-4 seconds (upload ~20MB on 50Mbps)
- **Total: <10 seconds** ✓

---

## 4. Key Assumptions (EXPLICIT)

| # | Assumption | Risk if Wrong | Mitigation |
|---|------------|---------------|------------|
| 1 | User has OBS 28+ | No WebSocket API | Show clear error, link to OBS download |
| 2 | User has WebView2 | App won't start | Detect and prompt installer download |
| 3 | OBS replay buffer is enabled | Nothing to save | Check status on app start, show warning |
| 4 | User has 50+ Mbps upload | Slow experience | Show upload progress, allow cancel |
| 5 | Clips are <40MB after encode | Upload timeout | Aggressive compression, 30s max clip |
| 6 | Users tolerate 7-day expiration | Feature requests | v2: Add longer retention options |

---

## 5. Shortcuts Taken (EXPLICIT)

| # | Shortcut | Trade-off | Fix in v2 |
|---|----------|-----------|-----------|
| 1 | No database | Can't track clips, no dashboard | Add SQLite/Turso for clip history |
| 2 | No user accounts | Can't manage clips | Add optional accounts for power users |
| 3 | Expiration in filename | Awkward URLs | Move to database + short IDs |
| 4 | No retry queue | Failed uploads are lost | Add local SQLite queue |
| 5 | Bundle FFmpeg | +50MB app size | Lazy download on first use |
| 6 | No clip trimming | Always full buffer | Add quick trim UI |
| 7 | Hardcoded 720p | No quality options | Add settings |
| 8 | No analytics | Blind to usage patterns | Add privacy-respecting telemetry |

---

## 6. MVP File Structure

```
cliplink/
├── src-tauri/
│   ├── src/
│   │   ├── main.rs           # Entry point, system tray
│   │   ├── hotkey.rs         # Global hotkey registration
│   │   ├── obs.rs            # OBS WebSocket client
│   │   ├── encoder.rs        # FFmpeg wrapper
│   │   ├── uploader.rs       # R2 upload logic
│   │   └── clipboard.rs      # Clipboard management
│   ├── ffmpeg/               # Bundled FFmpeg binaries
│   ├── Cargo.toml
│   └── tauri.conf.json
├── src/                      # Frontend (Tauri WebView)
│   ├── index.html            # Settings UI
│   ├── styles.css
│   └── main.js
├── worker/                   # Cloudflare Worker
│   ├── src/
│   │   └── index.ts          # Presigned URL generation
│   └── wrangler.toml
├── player/                   # Cloudflare Pages
│   └── index.html            # Video player template
└── docs/
    └── ARCHITECTURE.md       # This file
```

---

## 7. Implementation Plan

### Phase 1: Foundation (Days 1-3)

| Task | Description | Output |
|------|-------------|--------|
| 1.1 | Scaffold Tauri project | Working hello world app |
| 1.2 | Implement system tray | Icon + right-click menu |
| 1.3 | Add global hotkey (Ctrl+Shift+S) | Hotkey triggers Rust callback |
| 1.4 | OBS WebSocket client | Can connect and send commands |

**Milestone:** Pressing hotkey triggers OBS SaveReplayBuffer

### Phase 2: Capture Pipeline (Days 4-6)

| Task | Description | Output |
|------|-------------|--------|
| 2.1 | File watcher for OBS output dir | Detect new video files |
| 2.2 | FFmpeg encoding wrapper | Convert to 720p MP4 |
| 2.3 | Thumbnail extraction | Single frame JPEG |
| 2.4 | Progress reporting | Events to frontend |

**Milestone:** Hotkey → saves → encodes locally → success notification

### Phase 3: Backend (Days 7-9)

| Task | Description | Output |
|------|-------------|--------|
| 3.1 | Cloudflare R2 bucket setup | Storage ready |
| 3.2 | Worker for presigned URLs | POST /upload → presigned URL |
| 3.3 | Upload logic in Rust | Stream upload with progress |
| 3.4 | Player page (static HTML) | Video playback works |

**Milestone:** Uploaded clips playable via direct link

### Phase 4: Polish & Ship (Days 10-14)

| Task | Description | Output |
|------|-------------|--------|
| 4.1 | Clipboard integration | Link copied automatically |
| 4.2 | Tray notifications | Visual feedback for all states |
| 4.3 | Settings UI | Hotkey config, OBS connection |
| 4.4 | Error handling | Graceful failures with messages |
| 4.5 | Installer (MSI/NSIS) | One-click install |
| 4.6 | OBS setup guide | In-app or linked documentation |

**Milestone:** Shippable MVP

---

## 8. API Contracts

### 8.1 Upload Worker API

**Request presigned URL:**
```http
POST /api/upload
Content-Type: application/json

{
  "filename": "abc123.mp4",
  "contentType": "video/mp4",
  "size": 15000000,
  "expiresIn": 604800
}
```

**Response:**
```json
{
  "uploadUrl": "https://r2.example.com/clips/abc123_1704931200.mp4?X-Amz-...",
  "playUrl": "https://clips.example.com/abc123_1704931200",
  "expiresAt": "2026-01-17T12:00:00Z"
}
```

### 8.2 OBS WebSocket Messages

**Check replay buffer status:**
```json
{
  "op": 6,
  "d": {
    "requestType": "GetReplayBufferStatus",
    "requestId": "1"
  }
}
```

**Trigger save:**
```json
{
  "op": 6,
  "d": {
    "requestType": "SaveReplayBuffer",
    "requestId": "2"
  }
}
```

---

## 9. Risk Mitigation

| Risk | Probability | Impact | Mitigation |
|------|-------------|--------|------------|
| OBS WebSocket unreliable | Low | High | Extensive testing, retry logic |
| FFmpeg encoding too slow | Medium | Medium | Use `veryfast` preset, skip re-encode if already H.264 |
| R2 upload failures | Low | Medium | Retry with exponential backoff |
| Discord preview broken | Medium | Low | Test OG tags extensively |
| User config confusion | High | Medium | First-run wizard, clear docs |
| Cost overruns | Low | Medium | Rate limiting, file size caps |

---

## 10. Success Criteria (MVP)

| Metric | Target | How to Measure |
|--------|--------|----------------|
| Hotkey → link copied | <10 seconds | Manual timing |
| Upload success rate | >95% | Error logs |
| Player load time | <2 seconds | Lighthouse |
| App crash rate | <1% | Crash reporting |
| Install → first clip | <5 minutes | User testing |

---

## 11. Out of Scope (v1)

These are explicitly NOT in v1:
- ❌ Native capture (no OBS)
- ❌ Video trimming/editing
- ❌ User accounts
- ❌ Clip history/dashboard
- ❌ macOS/Linux support
- ❌ Mobile app
- ❌ Analytics beyond crash reporting
- ❌ Custom expiration per clip
- ❌ Team/organization features

---

## 12. Open Questions for Stakeholder

1. **Domain:** What domain will clips be hosted on? (e.g., `clips.example.com`)
2. **Branding:** Final product name? Logo/icon assets?
3. **Expiration period:** 7 days default - is this correct?
4. **Max clip length:** Should we cap at 30 seconds? 60 seconds?
5. **Distribution:** Direct download from website, or Windows Store?
6. **Telemetry:** Any analytics, even anonymous crash reports?

---

## 13. Next Steps

1. [ ] Review and approve this architecture
2. [ ] Resolve open questions above
3. [ ] Set up Cloudflare account (R2 + Workers + Pages)
4. [ ] Create private GitHub repo for development
5. [ ] Begin Phase 1 implementation

---

*This document is a living artifact. Update as decisions are made.*
