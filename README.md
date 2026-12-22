# Hard Truck Mod SDK and Modern Modpack

**Hard Truck Mod SDK** is an unofficial modding toolkit and quality-of-life modpack for **18 Wheels of Steel: Hard Truck v1.2** by SCS Software. It provides reusable mod-development tools and modern gameplay improvements, including a 60 FPS engine cap, truck physics and handling fixes, an ETS-style chase camera, quieter traffic logging, economy improvements, keyboard-accessible menus, and privacy-conscious crash reports.

Players can install the finished Hard Truck mod without Python. Mod authors can use the SDK's manifests, PE patching, migration support, deterministic builds, and test harnesses to create their own Hard Truck mods.

You must own a legal copy of the game. The modpack does not include the game, and the original game remains the property of its respective owners.

## Windows installation

1. Extract `HardTruckModern-0.3.7.zip` completely and close the game.
2. Run `Setup.bat` in the extracted folder.
3. Choose **Install all** for the complete modpack, or **Choose components** to answer a prompt for each component.
4. Setup checks Steam libraries, common Program Files/GOG locations, and previous installations. Confirm a detected folder, select one from the numbered list, or manually enter the folder containing `prism3d.exe`.
5. Keep the extracted `installer` folder so backups, crash reports, and uninstall support remain available.

**Start a new profile after installing handling, economy, or driver definition changes, including Install all.** Existing saves are incompatible with those definitions. Setup preserves save files but cannot migrate them; back up `game/usr/save/` first.

Players do **not** need Python. Setup accepts canonical v1.2 and official Estonian v1.2 binaries; current variants and historical modpack upgrades still work. For official Estonian installations, the bundled local `htmod.exe` normalizes the executable and both DLLs to canonical v1.2 on your computer before staging the selected mods. The package contains no original or localized game executable or DLL payloads. Other editions, such as localized disc releases, are handled adaptively by the Windows Setup: when every patch location of a file matches, the selected mods are applied to that file in place, Setup warns that the edition is unverified, and Uninstall restores the exact original. The January 2003 `game.dll` build of the Polish v1.2 disc release is patched at its own addresses and, having been tested, installs without that warning. Files whose patch locations do not match, including wrapped `sys/dx8.dll` files, are refused. When a file is refused, Setup prints its SHA-256, its size, and the components whose patch locations do not match, and changes nothing; verify the game files in Steam (or reinstall v1.2) and retry, or report those values in a GitHub issue so the edition can be evaluated for support. Restore the stock DX8 DLL before setup if you use d3d8to9 or another wrapper.

The Quick Setup information panel lists the components enabled by the completed installation. Custom selections therefore produce a shorter list than Install all without changing the stock Setup controls or layout.

## Components

| Component | Effect | New profile? |
|---|---|---|
| Configuration | Console, controls, display defaults, menu presentation, and in-game mod credits | No |
| Handling definitions | Quicker steering, stronger brakes, and torque recovery | Yes |
| Economy definitions | Higher cargo pay and reduced damage penalties | Yes |
| Driver definitions | Lower AI-driver delay chance, salary, and share demand | Yes |
| Camera | Mouse-orbit chase camera with the stock cabin camera | No |
| Physics | Fewer shoulder/tunnel-edge dead stops and corrected trailer mass | No |
| AI | Silences the removal log spam of scripted menu and demo traffic | No |
| Keyboard navigation | Tab focus, Enter activation, and keyboard-adjusted sliders | No |
| Windows cursor pause input | Absolute pause-menu input and captured input on resume | No |
| 60 FPS cap | Absolute-deadline engine frame cap for high-FPS physics stability | No |
| Software cursor sensitivity | Controls-scaled relative software-cursor movement | No |
| Windows cursor | Absolute Windows screen coordinates for menu navigation | No |
| DX8 vsync | Native vsync for the stock DirectX 8 renderer | No |

## Controls and display

- `~` opens the console.
- `1` selects the stock cabin camera; `7` selects the mouse-orbit chase camera; `2`–`6` retain their stock camera roles.
- `F6` teleports to service, `F7` to gas, and `F8` to a weigh station.
- `F9` toggles the debug camera, `F10` toggles tickets, and `F12` takes a screenshot.
- Tab and Shift+Tab move through native menu controls, Enter activates the focused control, and Left/Right adjusts focused sliders.
- Fresh configurations use `m_sensitivity "0.500000"`. Upgrades and reinstalls preserve a valid existing sensitivity and use `0.500000` for missing or readable malformed values. An unreadable existing config is rejected before changes because its exact backup cannot be guaranteed. Controls changes remain pending until Apply; Cancel discards pending changes.
- Controls supports `m_sensitivity` values from 0.05 through 5.00 in 0.01 steps. By implementation, camera yaw uses relative device units without display-DPI, Windows-scaling, window-size, or renderer compensation; native Windows scaling and physical high-DPI behavior remain pending verification. With **Software cursor sensitivity** installed, the same setting scales relative virtual-cursor travel before the engine's unchanged workspace conversion and hit testing. Absolute Windows pointer coordinates remain 1:1.
- The default-enabled **Windows cursor** component requires Configuration and **Windows cursor pause input**. Lifecycle rendering selects absolute Windows screen coordinates at startup through `exec windows_cursor.cfg` in `game/usr/config.cfg`; there is no binary startup hook. ESC pause uses absolute input and resumes relative camera input without forcing capture in the main UI. Absolute coordinates are independent of `m_sensitivity`; without Windows cursor, relative software-cursor scaling still occurs exactly once when Software cursor sensitivity is selected. Clean quit can remove the exec, which lifecycle or reinstall reapplies when needed rather than automatically restoring it through a binary startup hook. Wine/Xvfb verification confirms ESC Cancel and Save-open hit testing, but the nested Save dialog Cancel does not close under Wine and remains a limitation. Native Windows pointer scaling is unverified, and the simulated-4K Wine absolute-click activation limitation also occurs in the stock game.

The default **60 FPS cap** uses an absolute engine-clock deadline to avoid the original high-frame-rate physics bugs without changing physics timing. It busy-waits when a frame is early. Renderer vsync is optional; use either d3d8to9 or the native DX8 vsync component, not both. Widescreen uses Vert-; use a 4:3 resolution with GPU aspect-ratio scaling for the original field of view.

## Manual crash reports

After a failure, run `CrashReport.bat`, or run `Setup.bat` and choose **Create crash report** (menu option 4). Confirm the prompt to create `HardTruckCrashReport-<timestamp>.zip` on your Desktop, with the extracted package folder as a fallback. The tool does not intentionally crash the game and does not monitor or launch it.

The report contains only sanitized `prism3d.crash` and the last 4000 lines of sanitized `prism3d.log` when available, plus `report.json` and `README.txt`. Metadata includes executable/DLL hashes, component state and versions, basic OS/GPU details, and log-presence flags. Usernames, computer names, paths, and IP addresses are redacted. Saves, profiles, backups, memory dumps, registry exports, dxdiag/MSInfo output, and arbitrary documents are excluded.

Nothing is uploaded automatically. Review the ZIP and decide yourself whether and where to share it.

## Uninstall

Close the game, run `Setup.bat`, and choose **Uninstall** (menu option 3). Setup restores backed-up files and removes installer-created files when they still match the installed payloads. Files edited after installation are reported and skipped rather than overwritten. Saves and unrelated files are preserved.

## Linux / Wine

Use a 64-bit Wine prefix for the bundled patcher, extract the release ZIP, and run:

```sh
./INSTALL.sh "/path/to/18 Wheels of Steel Hard Truck"
```

Use `./INSTALL.sh --yes "/path/to/game"` for unattended installation. The script installs all components and requires POSIX shell utilities, `sha256sum`, and Wine with `winepath`; Python and PowerShell are not required. It stages recognized executable and DLL variants locally, validates payloads, and stores originals with `installation.tsv` under `installer/backups/shell-*`. Start a new profile after installation.

The Linux path has no component selection or automatic uninstaller. Ordinary installation failures roll back earlier changes. After a catastrophic interruption, restore manually from the retained `installation.tsv` and `files/` backups.

The built-in frame cap works with DX8 and OpenGL under Wine. The installed configuration turns on OpenGL vsync (`gl_sync`, shown in the game as Sync Every Frame); DX8 vsync remains the optional `dx8_vsync` component.

## Credits

**MOD SDK: LeonKaarneem**

The in-game Credits retain the original SCS Software credits and include the Hard Truck Modern and MOD SDK attribution. See `modpack/README.md` for component details and `sdk/README.md` for authoring and release documentation.

## Contact

For inquiries about modding, remastering, or reviving your own game, contact **@LeonKaarneem** on [GitHub](https://github.com/LeonKaarneem) or email **LeonKaarneem@gmail.com**.
