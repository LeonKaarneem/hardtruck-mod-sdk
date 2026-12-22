# Hard Truck: 18 Wheels of Steel - Modern 0.3.7

A quality-of-life mod for **18 Wheels of Steel: Hard Truck v1.2** (SCS Software, 2002). The supported player package is `HardTruckModern-0.3.7.zip`: it installs manifest-owned data and registered binary components with backups and uninstall support, without requiring Python. **No original game executable or DLL is shipped.** The included frozen `htmod.exe` normalizes recognized installed binaries and builds the selected current variants locally; only the user's actual incoming files are backed up.

> **Start a new profile after installing definition changes.** Existing saves are version-checked against those definitions and will not load. Setup preserves save files but cannot migrate them; back up `game/usr/save/` first.

## Install on Windows

1. Extract `HardTruckModern-0.3.7.zip` completely.
2. Close the game and run `Setup.bat` in the extracted folder.
3. Choose **Install all**, or **Choose components** for a custom install.
4. Setup checks Steam libraries, common Program Files/GOG locations, and previous installations. Confirm a detected folder, choose from the numbered list, or enter the folder containing `prism3d.exe` manually.
5. Start a **new profile** if you installed handling, economy, or driver definitions.

Keep the extracted `installer` folder so Setup can retain backups and uninstall later. To restore the pre-install state, run `Setup.bat` and choose **Uninstall**. Files changed after installation are reported and skipped rather than overwritten. Saves and unrelated files are preserved.

Setup accepts canonical v1.2 and official Estonian v1.2 binaries; current binary variants and upgrades from previously released modpack variants still work. Its frozen patcher normalizes official Estonian inputs locally to canonical v1.2 before applying the selected mods and staging the current variant. Setup then backs up the actual incoming executable and DLLs. No original or localized game executable or DLL payloads ship. Unknown `prism3d.exe`, `game.dll`, or wrapped `sys/dx8.dll` files are refused before backup. Restore the stock DX8 DLL before setup if you use d3d8to9. Native Windows no-Python staging and PowerShell 5.1 behavior still require native Windows verification.

## Manual crash reports

Run **`CrashReport.bat`**, or Setup menu option 4 **Create crash report**, to create a report manually after a failure. Confirm the prompt; no game crash is triggered. Reports are named `HardTruckCrashReport-<timestamp>.zip` and written to your Desktop, or to the extracted package folder if the Desktop is unavailable.

A report ZIP contains only:

- sanitized `prism3d.crash`, when present;
- sanitized `prism3d.log`, limited to its last 4000 lines, when present;
- `report.json`, with the report schema and UTC creation time, SHA-256 hashes for `prism3d.exe`, `game/sys/game.dll`, and `sys/dx8.dll`, payload manifest schema, installed component IDs/statuses/exact versions where current payloads match, basic OS and GPU information, and log-presence flags;
- `README.txt`, explaining the contents and how to share the report.

Every entry is processed to replace username, computer name, home/game/package paths, and IPv4/IPv6 addresses with placeholders. Reports do **not** collect saves, profiles, backup payloads, memory dumps, registry exports, dxdiag/MSInfo output, or arbitrary documents. **Nothing is uploaded automatically.** Review the ZIP and choose yourself whether and where to share it.

## Components

| Stable ID | Effect | New profile? |
|---|---|---|
| `config` | Console and controls, 1920×1080 default, scoped larger menu text/targets, main-menu mod marker, dark Quick Setup information | No |
| `handling_defs` | Quicker steering, stronger brakes, torque recovery across the fleet | Yes |
| `economy_def` | Cargo pay +40%; damage penalty reduced to 60% | Yes |
| `driver_def` | Lower AI-driver delay chance, salary, and share demand | Yes |
| `camera` | Mouse-orbit chase camera (key 7); stock cabin camera | No |
| `physics` | Reduces shoulder/tunnel-edge dead stops, velocity snap, and trailer-mass error | No |
| `ai` | Silences the removal log spam of scripted menu/demo traffic cars | No |
| `ui_keyboard` | Tab/Shift+Tab focus navigation and Enter activation in native menus | No |
| `windows_cursor_input` | Absolute pause-menu input and captured input on resume | No |
| `frame_cap` | Absolute-deadline 60 FPS engine cap using the existing engine clock | No |
| `ui_cursor` | Controls-scaled relative software-cursor movement | No |
| `windows_cursor` | Absolute Windows screen coordinates for menu navigation | No |
| `dx8_vsync` | Native DX8 vsync for the stock renderer | No |

With Configuration installed, the main menu shows **Hard Truck Modern 0.3.7** at lower right. The native Set Up Company screen also identifies the unofficial mod and lists the components enabled by the completed installation without moving stock controls. All five native Credits pages retain their stock content and add persistent **Hard Truck Modern** and **MOD SDK: LeonKaarneem** lines below it.

## Controls and display

Press `~` to open the console. With `config` and `ui_keyboard` installed, Tab and Shift+Tab move through native menu controls, Enter activates the focused control, and Left/Right adjusts focused sliders. `ui_keyboard` also stops the console message `bad index selected` when a screen opens an empty list, such as the notebook Drivers page or Load Game. The main menu uses larger text and targets; Options Graphics/Sound/Controls selectors use larger text, `>` keyboard-focus cues, and `[x]` selected-page cues without enlarged targets. Quick Setup has a dark information panel and a larger OK target. These changes are scoped: dense option rows and HUD text retain their stock presentation.

Fresh configurations use `m_sensitivity "0.500000"`. Upgrades and reinstalls preserve a valid existing sensitivity and use `0.500000` for missing or readable malformed values. An unreadable existing config is rejected before changes because its exact backup cannot be guaranteed. Controls changes remain pending until Apply; Cancel discards pending changes.

Controls supports `m_sensitivity` values from 0.05 through 5.00 in 0.01 steps. By implementation, camera yaw uses relative device units without display-DPI, Windows-scaling, window-size, or renderer compensation; native Windows scaling and physical high-DPI behavior remain pending verification. With `ui_cursor` installed, the same setting scales relative virtual-cursor travel before the engine's unchanged workspace conversion and hit testing. Absolute Windows pointer coordinates remain 1:1.

The default-enabled `windows_cursor` component requires `config` and `windows_cursor_input`. Lifecycle rendering selects absolute Windows screen coordinates at startup through `exec windows_cursor.cfg` in `game/usr/config.cfg`; there is no binary startup hook. ESC pause uses absolute input and resumes relative camera input without forcing capture in the main UI. Absolute coordinates are independent of `m_sensitivity`; without `windows_cursor`, relative `ui_cursor` scaling still occurs exactly once. Clean quit can remove the exec, which lifecycle or reinstall reapplies when needed rather than automatically restoring it through a binary startup hook. Wine/Xvfb verification confirms ESC Cancel and Save-open hit testing, but the nested Save dialog Cancel does not close under Wine and remains a limitation. Native Windows pointer scaling is unverified, and the simulated-4K Wine absolute-click activation limitation also occurs in the stock game.

Key 7 selects the mouse-orbit chase camera; keys 1–6 retain their stock camera roles. F6 teleports to service, F7 to gas, F8 to a weigh station, F9 toggles the debug camera, F10 toggles tickets, and F12 takes a screenshot.

The default `frame_cap` component avoids the original high-frame-rate physics bugs with an absolute 16,667 microsecond engine-clock schedule. It does not set a constant physics delta or call a renderer API, and it busy-waits when a frame is early. Renderer vsync is optional on Windows 10/11: use [d3d8to9](https://github.com/crosire/d3d8to9) with your driver's vsync, restoring stock `sys/dx8.dll` before running Setup, or select native `dx8_vsync` without a wrapper.

Do not use both: they replace the same DLL. The launcher offers only resolutions up to 1024×768; run `prism3d.exe` directly or edit `uset r_mode "WIDTHxHEIGHTx32"` in `game/usr/config.cfg`.

Widescreen is Vert- (cropped vertically). For the original field of view, use a 4:3 resolution with GPU aspect-ratio scaling for pillarbox bars.

## Linux / Wine

Use a 64-bit Wine prefix (required for the 64-bit patcher; it still runs the 32-bit game) and install the game normally. Extract `HardTruckModern-0.3.7.zip`, then run the generated install-all script with the folder containing `prism3d.exe`:

```sh
./INSTALL.sh "/path/to/18 Wheels of Steel Hard Truck"
```

The POSIX-shell path needs `sha256sum`, standard shell utilities, and Wine with `winepath`, not Python or PowerShell. It invokes the same frozen `htmod.exe` as Windows to normalize recognized executable/game/DX8 inputs and stage the all-components variants locally, then validates data payloads and staged hashes before recording changes. Unknown binaries, symlinks, and existing non-regular destinations are refused. Originals plus `installation.tsv` go to a timestamped `installer/backups/shell-*` directory. `--yes` skips the confirmation prompt for automation. An ordinary mid-install failure rolls back earlier files in reverse order from these backups. A crash, power loss, or `kill -9` can interrupt recovery itself; in that case use the retained `installation.tsv` and `files/` backups to restore manually. This simple path has no component selection or automatic uninstaller. Start a **new profile** after installation.

For playing under Wine, prefer the OpenGL renderer in `game/usr/config.cfg`:

```text
uset r_device "gl"
```

The installed configuration sets `uset gl_sync "1"`, so the OpenGL renderer syncs every frame; the game shows it as Sync Every Frame in the graphics options. The built-in cap works with OpenGL and DX8 under Wine. Start a new profile after definition changes.

## Known limitations

- Physics fixes do not repair broken collision geometry at some bridges, weigh stations, and sector joins. Save before known trouble spots.
- The AI component only silences a log message: scripted menu/demo traffic cars are not despawned, and junction-counter gridlock and some stopped-car freezes remain.
- Definition changes require a new profile. There is no save migration path.
- Space is not generic menu activation. There is no generic screen-reader interface, reduced-motion mode, or runtime text-scale setting; the larger text is a fixed, scoped preset. Dynamically generated binding rows are not verified keyboard-navigable, and device-dependent joystick controls need real-hardware verification. Accessibility interactions were live-tested under Wine/Xvfb, not native Windows; native pointer behavior and pointer-edge activation remain unverified.
- Hor+ FOV is not available. Renderer integrity checks and the engine's software-transformed vertex path prevent a safe patch.
- If startup or a mod fails, inspect `prism3d.log` and confirm Setup selected the folder containing `prism3d.exe`.

## Authors and advanced recovery

All active additions use manifests and the static SDK registry. The retired raw-copy source-tree `INSTALL.bat`/`INSTALL.sh` helpers and standalone camera/physics/AI/DX8 patchers have been removed; Windows Setup and the generated release `INSTALL.sh` instead share the same frozen local staging engine and schema-3 manifest-owned data.

See **`sdk/README.md`** for data mods, operand patches, code hooks, dependencies/conflicts, tests, live smokes, and release packaging. Registered binary components can be inspected or reversed on a backed-up test game:

```sh
python3 tools/htmod.py check --game-dir "/path/to/game" --mod config --mod camera --mod physics --mod ai --mod ui_keyboard --mod windows_cursor_input
python3 tools/htmod.py restore --game-dir "/path/to/game" --mod config --mod camera --mod physics --mod ai --mod ui_keyboard --mod windows_cursor_input
python3 tools/htmod.py restore --game-dir "/path/to/game" --mod dx8_vsync
python3 tools/htmod.py restore --game-dir "/path/to/game" --mod ui_cursor
python3 tools/htmod.py restore --game-dir "/path/to/game" --mod frame_cap
```

Use Setup's **Uninstall** for a normal installation because it also restores manifest-owned data and backup history.

## Repository layout

```text
modpack/
  release.json          ordered components and curated game variants
  mods/<id>/mod.json    component metadata and ownership
  mods/<id>/files/      manifest-owned data sources
  mods/<id>/patch.py    registered binary implementations
sdk/                    SDK library and author guide
tests/                  unit, golden, installer, and live-smoke harnesses
tools/htmod.py          author CLI
tools/build_windows_release.py
```
