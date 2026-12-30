# Handoff: TradeVol Discord capture (2026-10-31)

## Goal
I own the Discord server **TradeVol** but not its bots. My earlier work was lost. I'm screenshotting the server's channels so I can turn them into text and reverse engineer what I built before.

## Status
- **Capturing is done.** 8 channels are saved.
- **Code changes are not committed yet.** All 20 tests pass.
- **Next step:** turn the screenshots into text with OCR or Claude vision, then rebuild the old work.

## Where everything is
**Moved 2026-11-17:** the 8 TradeVol sessions now live in `C:\Users\Alvee\Desktop\strizzi\tradevol\` (see its `HANDOFF.md`), and the kk-levels session is in `C:\Users\Alvee\Desktop\strizzi\kk-levels\`. New sessions still save into this program's own `captures\` folder (gitignored); move them into the matching `strizzi\` subfolder afterwards. The folder names in the table below are unchanged.

Each channel folder contains:
- `frames\`: the raw screenshots in order (`000000.png`, ...). This is the full archive.
- `tiles\`: screenshots stitched into long images for easier reading.
- `frames.jsonl`, `tiles.jsonl`, `session.json`: metadata (scroll positions, flags, window title, region).

| Folder | Frames | Notes |
|---|---|---|
| `2026-10-31_bot-guide-011357` | 3 | clean |
| `2026-10-31_earnings-011605` | 21 | 10 false gaps from Discord's image preview; tiles are choppy, frames are fine |
| `2026-10-31_options-chain-011642` | 18 | clean |
| `2026-10-31_options-flow-011712` | 38 | clean |
| `2026-10-31_news-headlines-011854` | 4 | clean |
| `2026-10-31_book-of-daneel-011915` | 56 | 2 gaps from the image viewer; nothing missed |
| `2026-10-31_book-of-demerzel-012209` | 61 | 6 gaps; a few from fast scrolling might be missing lines |
| `2026-10-31_trading-floor-012409` | 48 | 22 false gaps from the fixed "New messages" bar and "Jump to present" pill; tiles are fragmented, frames are fine |

To rebuild a channel's tiles with the improved matcher, run this from the project folder:
```
.venv\Scripts\python -m screenviewer stitch captures\<folder>
```

## How capture works (`watch` mode)
```
.venv\Scripts\python -m screenviewer watch --window "TradeVol - Discord" --region 393,95,2136,1212
```
1. Open a channel, press **G9** on the mouse (or Ctrl+Alt+S, or F13) to start, scroll by hand, then press it again to stop.
2. Each session is stitched automatically. Its folder is named after the channel, plus the time.
3. **Ctrl+Alt+Q** quits.
4. Beeps:
   - high beep: started
   - two falling beeps: stopped
   - low beep: possible gap (scroll back a little to cover it)

Usage notes:
- Discord is on the left monitor (LEN P24q-20, x=-2560). The region above covers only the message pane.
- Use `--window "TradeVol - Discord"`. `--window Discord` alone also matches the Claude terminal.
- Capture pauses on its own when Discord isn't the window in front.

## Code changes (uncommitted)
Package: `screenviewer/` (Python, `.venv`). Tests: `tests/test_pipeline.py` (20 pass).

**`screenviewer/watch.py` (new): `Watcher`**
- Polls the view and saves a frame when the content has moved at least half the view while scrolling, or at least 5% once scrolling pauses.
- Keeps an anchor frame, so popups like the image preview aren't counted as gaps once the view returns.
- Records a gap only if scrolling continues from an unmatched frame.

**`cli.py`**
- New `watch` command, with `--hotkey` (default F13) plus a fixed backup key, Ctrl+Alt+S.
- Folder names come from the channel name.
- Each session is stitched on stop.
- stdout/stderr use `errors="replace"`, which fixes a crash on emoji in window titles.

**`win32.py`**
- `parse_hotkey()` accepts specs like "F13", "ctrl+alt+s", or a bare letter.
- `Hotkeys` works with any key spec.
- Added `window_title()`.

**`overlap.py`**
- Matching is about 10× faster (about 5 ms instead of about 60 ms). It uses a `cv2.matchTemplate` shortlist, then a full check.
- Pinned rows that don't move (banners) are ignored.
- **Known limit:** the floating "Jump to present" pill can still break matching. For future captures, trim the region by about 40 px at the top and 70 px at the bottom.

**Tests added:** hand scrolling in both directions, too-fast scrolling flagged, `parse_hotkey`, image-preview popup not counted as a gap, pinned banner.

## Hardware setup (done)
- **Mouse:** Logitech G602 via G HUB.
  - G9 is now a "Screenshot Session" macro that sends Ctrl+Alt+S, assigned in the Desktop profile.
  - Onboard memory mode is turned **off**. The onboard profile had G9 set to Alt+Tab.
  - G HUB settings file: `%LOCALAPPDATA%\LGHUB\settings.db`.
  - Backup: `%LOCALAPPDATA%\LGHUB\backup-before-claude-20261031-010230`.
- **Keyboard:** Keychron V6 Max. Keys can be remapped to F13 at launcher.keychron.com if wanted.

## Next steps
1. Back up `captures\`.
2. Commit the code changes (optional).
3. Turn the screenshots into text, channel by channel, using OCR or Claude vision. `frames\` is the source of truth. Use `tiles\` where it's clean.
4. Check #book-of-demerzel's fast-scroll gaps for missing lines. Re-capture if needed.
5. Alternative for exact text: create my own read-only Discord bot to export full message history.
