# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/) and the project uses
[Semantic Versioning](https://semver.org/).

## [0.4.0] - 2026-12-30

### Added

- Background tunnels: a tunnels-only session (`no_shell`) no longer opens a
  terminal. Launching it starts ssh in the background, and a Tunnels panel
  at the bottom of the window lists every tunnel with a dot: amber while
  connecting, green when up, red when ssh has ended, with ssh's last message
  as the reason. The panel's menu disconnects, reconnects and shows the
  session; the session's menu has Connect / Disconnect Tunnel and Launch In
  Terminal (the old behaviour, for a password, a passphrase or a new host
  key).
- Tunnels-only sessions have their own icon in the tree, two arrows, which
  take the colour of the tunnel's state.
- Automatic reconnect for background tunnels (`tunnel_reconnect`): a tunnel
  that goes down is started again after 2, 5, 10, 30 and then every 60
  seconds. It is a checkbox in the menu of the Tunnels panel (saved with the
  session), a field on the session's Tunnels tab, and a checkbox in
  Settings, General for all tunnels.

### Changed

- Tunnels in the background run with `BatchMode=yes`,
  `ExitOnForwardFailure=yes`, `ServerAliveInterval=15` and
  `ServerAliveCountMax=3` unless the session sets these options itself.
- `after_launch` does not apply to a tunnel started in the background, and
  `quit` only minimizes the window while tunnels are connected. Exiting with
  connected tunnels asks first.
- The tree icon follows the effective `no_shell`, so one inherited from a
  folder counts too.

### Fixed

- Linux: a click elsewhere closes the context menu again. The menu's grab
  was released right after opening it, so it stayed open until an entry was
  chosen.
- "Open in FileZilla" no longer starts FileZilla behind a modal password
  dialog: it is started with `--logontype=interactive`, so the agent and
  FileZilla's key files are tried first.
- Ctrl+A selects the whole text in every field, not only in the single-line
  ones: also in the tunnel and ssh option boxes and in the folder name
  prompts, and with Caps Lock on.

## [0.3.2] - 2026-12-28

### Added

- Linux file managers as file transfer applications: `scp_app` can be
  `dolphin`, `krusader` or `pcmanfm-qt`, which open the session as
  `sftp://user@host:port/`.
- `scp_app: auto` (the default): WinSCP on Windows, otherwise the first
  installed one of FileZilla, Dolphin, Krusader, PCManFM-Qt.

### Changed

- WinSCP is only offered on Windows. Elsewhere it is gone from the
  application list, the WinSCP fields are hidden in the dialogs, and a
  config that says `scp_app: winscp` uses the default for the system
  instead of failing with "WinSCP.exe not found".

## [0.3.1] - 2026-12-28

### Added

- `qterminal` terminal preset (LXQt), also picked up by `terminal: auto`.
  QTerminal has no title option, so the session name is set as the window
  title with an escape sequence before ssh starts.

### Fixed

- Ctrl+A selects the whole text in the filter bar and the other entry
  fields (Tk's default there is "go to the start of the line").

## [0.3.0] - 2026-11-28

### Added

- `after_launch` (Settings, General): what the window does once a session is
  open. `stay` (default), `minimize`, `hide` (vanish but keep running, so the
  hotkey brings it back instantly) or `quit`. Applies to file transfers too;
  a launch that fails leaves the window open so the error stays readable.

## [0.2.6] - 2026-11-07

### Changed

- Enter saves the session dialog (inside the tunnels and options boxes it
  still inserts a line break; Ctrl+Enter saves from anywhere).
- After creating, duplicating or editing a session the row is highlighted
  and the tree has the keyboard focus.

## [0.2.5] - 2026-11-07

### Added

- The keyboard's context-menu key (and Shift+F10) opens the context menu
  for the focused row, or the empty-space menu when nothing is focused.

## [0.2.4] - 2026-11-07

### Fixed

- `ssh_path: "ssh"`, the value the 0.1 example config wrote, means `auto`
  again (prefer the built-in Windows OpenSSH, which can use Pageant). 0.2.1
  had turned it into "the ssh on the PATH", which on machines with Git for
  Windows silently switched sessions to Git's ssh and broke agent
  authentication. Use the new value `path` for the PATH ssh on purpose.

## [0.2.3] - 2026-11-07

### Changed

- Ctrl+F on an already filled filter selects the text, so typing replaces
  it. Starting to type in the tree still appends to a fresh filter.

## [0.2.2] - 2026-11-07

### Added

- Packaged builds for Linux (x86_64 tarball) and macOS (Apple Silicon
  `SshTree.app`), next to the Windows zip, plus `SHA256SUMS.txt` on every
  release. The macOS app is unsigned; see the README for the Gatekeeper step.

## [0.2.1] - 2026-11-07

### Changed

- About is a proper dialog: icon, version, licence and repository link, and
  the machine facts (config, state, SSH, terminal, file transfer, Python,
  platform) in a table of copyable fields instead of a wrapped message box.
  Buttons to copy the details and to open the config folder.

## [0.2.0] - 2026-11-07

### Changed

- Context menus depend on what was clicked: a session, a folder or empty
  space each get their own menu with only the entries that apply, so nothing
  is greyed out any more. The "Session Management" submenu is gone; folder
  operations live on folders and empty space, application items (refresh,
  sort, lock, settings, config file, about, exit) are flat on empty space and
  in an "SSH Tree" submenu elsewhere.
- "Launch WinSCP" became "Open in WinSCP / FileZilla / Open File Transfer",
  depending on the configured application.

### Added

- Settings dialog for the machine-specific defaults: SSH application, ssh and
  putty executables, terminal, hold mode, file transfer application and
  executables, close button behaviour, tree font.
- Choice of SSH application: OpenSSH in a terminal (default) or PuTTY
  (`ssh_app`, per session or globally). PuTTY gets the same user, port, key
  (`.ppk` preferred), tunnels, agent and X11 forwarding, `-N` and jump host
  (via plink).
- Choice of file transfer application: WinSCP, FileZilla, a custom command
  template with placeholders, or none (`scp_app`, `scp_command`,
  `filezilla_path`).
- Import PuTTY sessions from the GUI (Windows): add missing sessions or
  replace the tree, with a backup of the config file.

## [0.1.0] - 2026-11-07

First release.

### Added

- Folder tree of SSH sessions, configured in one JSON file with global and
  per-folder defaults.
- Launches sessions in Windows Terminal, the classic console, Terminal.app,
  iTerm, gnome-terminal, konsole and other terminals, or a custom template.
- Port forwardings (local, remote, dynamic), jump hosts, remote commands,
  arbitrary `-o` options, agent and X11 forwarding, "tunnels only" sessions.
- Launch sessions in WinSCP on Windows.
- Single-instance activation: bind any hotkey tool to the script and the
  running window comes to the front.
- Importer for PuTTY sessions and PuTTY Session Manager folders from the
  Windows registry.
- Standalone Windows build (`SshTree.exe` plus `sshtree-cli.exe`).

[0.4.0]: https://github.com/larsborn/sshtree/releases/tag/v0.4.0
[0.3.2]: https://github.com/larsborn/sshtree/releases/tag/v0.3.2
[0.3.1]: https://github.com/larsborn/sshtree/releases/tag/v0.3.1
[0.3.0]: https://github.com/larsborn/sshtree/releases/tag/v0.3.0
[0.2.6]: https://github.com/larsborn/sshtree/releases/tag/v0.2.6
[0.2.5]: https://github.com/larsborn/sshtree/releases/tag/v0.2.5
[0.2.4]: https://github.com/larsborn/sshtree/releases/tag/v0.2.4
[0.2.3]: https://github.com/larsborn/sshtree/releases/tag/v0.2.3
[0.2.2]: https://github.com/larsborn/sshtree/releases/tag/v0.2.2
[0.2.1]: https://github.com/larsborn/sshtree/releases/tag/v0.2.1
[0.2.0]: https://github.com/larsborn/sshtree/releases/tag/v0.2.0
[0.1.0]: https://github.com/larsborn/sshtree/releases/tag/v0.1.0
