"""Smoke test for sshtree: command building plus a scripted run of the GUI.

Run:  python tests/smoke_test.py
It opens the real window for about a second, drives the dialogs, and closes.
"""

import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import sshtree  # noqa: E402


def check(cond, msg):
    if not cond:
        raise SystemExit(f"FAIL: {msg}")
    print(f"ok   {msg}")


def test_builders(tmp: Path):
    pt = sshtree.parse_tunnel
    check(pt("L 8080 localhost:80") == ("-L", "8080:localhost:80"), "tunnel string L")
    check(pt("-R 2222 localhost:22") == ("-R", "2222:localhost:22"), "tunnel string -R")
    check(pt("D 1080") == ("-D", "1080"), "tunnel string D")
    check(pt("L 8080:localhost:80") == ("-L", "8080:localhost:80"), "tunnel compact")
    check(
        pt("local 127.0.0.1:8080:web:80") == ("-L", "127.0.0.1:8080:web:80"),
        "tunnel compact with bind",
    )
    check(
        pt({"type": "remote", "listen": "2222", "target": "localhost:22"})
        == ("-R", "2222:localhost:22"),
        "tunnel dict",
    )
    check(
        pt({"type": "L", "listen": 5432, "host": "db", "port": 5432})
        == ("-L", "5432:db:5432"),
        "tunnel dict host/port",
    )
    for bad in ("X 1 2", "L", "L 8080"):
        try:
            pt(bad)
        except ValueError:
            pass
        else:
            raise SystemExit(f"FAIL: {bad!r} accepted")
    print("ok   bad tunnels rejected")

    s = {
        "name": "t",
        "host": "h",
        "user": "u",
        "port": 2200,
        "identity_file": "~/.ssh/k",
        "jump_host": "j@gw",
        "agent_forwarding": True,
        "x11": "yes",
        "no_shell": False,
        "options": {"StrictHostKeyChecking": "no", "Compression": True, "Empty": ""},
        "tunnels": ["D 1080"],
        "extra_args": "-vv -o LogLevel=DEBUG",
        "command": "uptime",
    }
    cmd = sshtree.build_ssh_command(s)
    key = sshtree.expand_path("~/.ssh/k")
    check(
        cmd
        == [
            sshtree.resolve_ssh_path(None),
            "-p",
            "2200",
            "-i",
            key,
            "-J",
            "j@gw",
            "-A",
            "-X",
            "-o",
            "StrictHostKeyChecking=no",
            "-o",
            "Compression=yes",
            "-D",
            "1080",
            "-vv",
            "-o",
            "LogLevel=DEBUG",
            "u@h",
            "uptime",
        ],
        f"ssh command: {cmd}",
    )
    ssh_exe = sshtree.resolve_ssh_path(None)
    check(
        sshtree.build_ssh_command({"host": "h"}) == [ssh_exe, "h"],
        "minimal ssh command",
    )
    check(
        sshtree.build_ssh_command({"host": "h", "ssh_path": "/opt/bin/ssh"})[0]
        == sshtree.expand_path("/opt/bin/ssh"),
        "explicit ssh_path",
    )
    if sshtree.IS_WINDOWS:
        check(
            ssh_exe.lower().endswith(r"system32\openssh\ssh.exe"),
            f"auto ssh_path prefers Windows OpenSSH: {ssh_exe}",
        )
        check(
            sshtree.resolve_ssh_path("ssh") == ssh_exe,
            "ssh_path 'ssh' (0.1 example value) means auto",
        )
    check(sshtree.resolve_ssh_path("path") == "ssh", "ssh_path 'path' is the PATH ssh")
    cmd = sshtree.build_ssh_command(
        {"host": "h", "identity_file": ["~/.ssh/a", "", "~/.ssh/b"]}
    )
    check(
        cmd[1:]
        == [
            "-i",
            sshtree.expand_path("~/.ssh/a"),
            "-i",
            sshtree.expand_path("~/.ssh/b"),
            "h",
        ],
        f"identity_file list -> several -i: {cmd}",
    )
    try:
        sshtree.build_ssh_command({"name": "x"})
    except ValueError:
        print("ok   missing host rejected")
    else:
        raise SystemExit("FAIL: missing host accepted")

    # hold-on-exit: ssh runs through the script's own --exec runner
    orig = sshtree.IS_WINDOWS
    w = sshtree.wrap_hold_on_exit(["ssh", "-o", "A=b c", "h"], "error")
    check(
        w[0] == sshtree.console_python()
        and w[1].endswith("sshtree.py")
        and w[2:] == ["--exec", "error", "--", "ssh", "-o", "A=b c", "h"],
        f"hold wrapper: {w}",
    )
    check(
        sshtree.wrap_hold_on_exit(["ssh", "h"], "no")[3] == "never",
        "hold mode 'no' -> never",
    )
    check(
        sshtree.wrap_hold_on_exit(["ssh", "h"], None)[3] == "error",
        "hold mode default -> error",
    )
    check(
        not sshtree.console_python().lower().endswith("pythonw.exe"),
        "runner uses the console python",
    )

    # runner behaviour: patch wait_key and run real child processes
    waited = []
    real_wait = sshtree.wait_key
    sshtree.wait_key = lambda prompt: waited.append(prompt)
    try:
        py = sshtree.console_python()
        child = lambda code: [py, "-c", f"import sys; sys.exit({code})"]
        check(
            sshtree.run_in_terminal("error", child(0)) == 0 and not waited,
            "runner: exit 0 closes",
        )
        check(
            sshtree.run_in_terminal("error", child(1)) == 0 and not waited,
            "runner: remote exit 1 closes",
        )
        sshtree.run_in_terminal("error", child(255))
        check(
            len(waited) == 1 and "255" in waited[0], f"runner: exit 255 holds: {waited}"
        )
        waited.clear()
        sshtree.run_in_terminal("never", child(255))
        check(not waited, "runner: never mode does not hold")
        sshtree.run_in_terminal("always", child(0))
        check(len(waited) == 1, "runner: always mode holds")
        waited.clear()
        sshtree.run_in_terminal("error", ["definitely-not-a-program-xyz"])
        check(
            len(waited) == 1 and "cannot start" in waited[0],
            "runner: missing program reported",
        )
        waited.clear()
        # Ctrl+C: a KeyboardInterrupt during the wait must not hold, even at 255
        import _thread
        import threading

        threading.Timer(0.3, _thread.interrupt_main).start()
        sshtree.run_in_terminal(
            "error", [py, "-c", "import time, sys; time.sleep(1.2); sys.exit(255)"]
        )
        check(not waited, "runner: interrupted session closes silently")
    finally:
        sshtree.wait_key = real_wait
        sshtree.IS_WINDOWS = orig

    # terminal templates (the hold wrapper is tested above; bypass it here)
    real_wrap = sshtree.wrap_hold_on_exit
    sshtree.wrap_hold_on_exit = lambda cmd, mode: cmd
    argv, preset = sshtree.terminal_command(
        {"name": "My Box", "terminal": "wt", "hold_on_exit": "never"},
        ["ssh", "h", "a; b"],
    )
    check(
        preset == "wt"
        and argv[1:]
        == ["-w", "last", "new-tab", "--title", "My Box", "ssh", "h", "a\\; b"]
        and argv[0].lower().endswith(("wt", "wt.exe", "windowsterminal.exe")),
        f"wt template: {argv}",
    )
    argv, preset = sshtree.terminal_command(
        {"name": "x", "terminal": "console", "hold_on_exit": "never"}, ["ssh", "h"]
    )
    check(
        argv == ["cmd", "/c", "title", "x", "&", "ssh", "h"],
        f"console template: {argv}",
    )
    argv, preset = sshtree.terminal_command(
        {"name": "x", "terminal": "gnome-terminal", "hold_on_exit": "never"},
        ["ssh", "h"],
    )
    check(
        argv == ["gnome-terminal", "--title", "x", "--", "ssh", "h"],
        f"gnome template: {argv}",
    )
    try:
        sshtree.IS_WINDOWS = False  # the macOS preset always sees POSIX quoting
        argv, preset = sshtree.terminal_command(
            {"name": "x", "terminal": "macos-terminal", "hold_on_exit": "never"},
            ["ssh", "-o", 'A="q"', "h"],
        )
    finally:
        sshtree.IS_WINDOWS = orig
    check(
        argv[2] == 'tell application "Terminal" to do script "ssh -o \'A=\\"q\\"\' h"',
        f"applescript escaping: {argv[2]}",
    )
    argv, preset = sshtree.terminal_command(
        {
            "name": "x",
            "terminal": ["myterm", "-t", "{title}", "-e", "{cmdline}"],
            "hold_on_exit": "never",
        },
        ["ssh", "h"],
    )
    check(argv == ["myterm", "-t", "x", "-e", "ssh h"], f"custom template: {argv}")
    argv, preset = sshtree.terminal_command(
        {"name": "my box", "terminal": "qterminal", "hold_on_exit": "never"},
        ["ssh", "h"],
    )
    check(
        argv[:4] == ["qterminal", "-e", "sh", "-c"]
        and argv[5:] == ["my box", "ssh", "h"]
        and "\\033]0;%s\\007" in argv[4],
        f"qterminal preset sets the title: {argv}",
    )
    try:
        sshtree.resolve_terminal("nonsense")
    except ValueError:
        print("ok   unknown terminal rejected")
    else:
        raise SystemExit("FAIL: unknown terminal accepted")
    name, template = sshtree.resolve_terminal("auto")
    check(
        name in sshtree.TERMINAL_PRESETS,
        f"auto-detected terminal: {name} -> {template[0]}",
    )

    # terminal_path replaces the preset's executable
    fake_wt = tmp / "WindowsTerminal.exe"
    fake_wt.write_bytes(b"")
    argv, preset = sshtree.terminal_command(
        {
            "name": "x",
            "terminal": "wt",
            "terminal_path": str(fake_wt),
            "hold_on_exit": "never",
        },
        ["ssh", "h"],
    )
    check(
        preset == "wt"
        and argv == [str(fake_wt), "-w", "last", "new-tab", "--title", "x", "ssh", "h"],
        f"terminal_path used: {argv}",
    )
    argv, _ = sshtree.terminal_command(
        {
            "name": "x",
            "terminal": "gnome-terminal",
            "terminal_path": str(fake_wt),
            "hold_on_exit": "never",
        },
        ["ssh", "h"],
    )
    check(
        argv[0] == str(fake_wt) and argv[1:] == ["--title", "x", "--", "ssh", "h"],
        "terminal_path on other presets",
    )
    try:
        sshtree.resolve_terminal("wt", str(tmp / "missing.exe"))
    except FileNotFoundError:
        print("ok   missing terminal_path reported")
    else:
        raise SystemExit("FAIL: missing terminal_path accepted")
    name, template = sshtree.resolve_terminal("wt", "auto")
    check(
        (
            name == "wt" and template[0] != "wt"
            if sshtree.find_windows_terminal()
            else template[0] == "wt"
        ),
        f"wt auto path: {template[0]}",
    )
    sshtree.wrap_hold_on_exit = real_wrap

    # WinSCP
    fake = tmp / "WinSCP.exe"
    fake.write_bytes(b"")
    ppk = tmp / "key.ppk"
    ppk.write_bytes(b"")
    s = {
        "name": "w",
        "host": "h",
        "user": "u",
        "port": 2200,
        "identity_file": str(tmp / "key"),
        "winscp_path": str(fake),
        "jump_host": "j@gw:2022",
        "winscp_args": "/log=x.log",
    }
    argv = sshtree.build_winscp_command(s)
    check(
        argv
        == [
            str(fake),
            "sftp://u@h:2200/",
            f"/privatekey={ppk}",
            "/rawsettings",
            "Tunnel=1",
            "TunnelHostName=gw",
            "TunnelPortNumber=2022",
            "TunnelUserName=j",
            f"TunnelPublicKeyFile={ppk}",
            "/log=x.log",
        ],
        f"winscp command: {argv}",
    )
    s2 = {
        "host": "h",
        "winscp_path": str(fake),
        "winscp_protocol": "scp",
        "winscp_key": str(ppk),
    }
    check(
        sshtree.build_winscp_command(s2)
        == [str(fake), "scp://h:22/", f"/privatekey={ppk}"],
        "winscp explicit key",
    )
    try:
        sshtree.build_winscp_command(
            {"host": "h", "winscp_path": str(tmp / "missing.exe")}
        )
    except FileNotFoundError:
        print("ok   missing WinSCP reported")
    else:
        raise SystemExit("FAIL: missing winscp accepted")

    # after_launch normalisation
    al = sshtree.after_launch_of
    check(
        al({}) == "stay" and al({"after_launch": ""}) == "stay",
        "after_launch default is stay",
    )
    check(al({"after_launch": "Hide"}) == "hide", "after_launch is case-insensitive")
    check(al({"after_launch": True}) == "minimize", "after_launch true means minimize")
    check(al({"after_launch": "exit"}) == "quit", "after_launch exit means quit")
    check(
        al({"after_launch": "nonsense"}) == "stay",
        "unknown after_launch falls back to stay",
    )

    # SSH application choice: PuTTY command from the same session settings
    fake_putty = tmp / "putty.exe"
    fake_putty.write_bytes(b"")
    s = {
        "name": "p",
        "host": "h",
        "user": "u",
        "port": 2200,
        "identity_file": str(tmp / "key"),
        "agent_forwarding": True,
        "no_shell": True,
        "tunnels": ["L 8080 localhost:80", "D 1080"],
        "jump_host": "j@gw",
        "extra_args": "-pw-file x",
        "ssh_app": "putty",
        "putty_path": str(fake_putty),
    }
    cmd = sshtree.build_putty_command(s)
    check(
        cmd
        == [
            str(fake_putty),
            "-ssh",
            "-l",
            "u",
            "-P",
            "2200",
            "-i",
            str(ppk),
            "-A",
            "-N",
            "-L",
            "8080:localhost:80",
            "-D",
            "1080",
            "-proxycmd",
            "plink -batch -nc %host:%port j@gw",
            "-pw-file",
            "x",
            "h",
        ],
        f"putty command: {cmd}",
    )
    check(
        sshtree.build_session_command(s)[0] == str(fake_putty),
        "session command dispatches to putty",
    )
    check(
        sshtree.build_session_command({"host": "h"})[0]
        == sshtree.resolve_ssh_path(None),
        "session command default is OpenSSH",
    )
    check(
        sshtree.ssh_app_of({"ssh_app": "nonsense"}) == "openssh",
        "unknown ssh_app falls back to openssh",
    )

    # file transfer application choice
    fake_fz = tmp / "filezilla.exe"
    fake_fz.write_bytes(b"")
    s = {
        "host": "h",
        "user": "u",
        "port": 2200,
        "scp_app": "filezilla",
        "filezilla_path": str(fake_fz),
    }
    check(
        sshtree.build_file_transfer_command(s)
        == [str(fake_fz), "--logontype=interactive", "sftp://u@h:2200"],
        "filezilla command",
    )
    s = {
        "host": "h",
        "user": "u",
        "scp_app": "custom",
        "scp_command": "C:/Tools/x.exe {url} --user {user} --key {key}",
        "identity_file": "~/.ssh/k",
    }
    check(
        sshtree.build_file_transfer_command(s)
        == [
            "C:/Tools/x.exe",
            "sftp://u@h:22/",
            "--user",
            "u",
            "--key",
            sshtree.expand_path("~/.ssh/k"),
        ],
        "custom transfer command with placeholders",
    )
    for bad in ({"host": "h", "scp_app": "none"}, {"host": "h", "scp_app": "custom"}):
        try:
            sshtree.build_file_transfer_command(bad)
        except ValueError:
            pass
        else:
            raise SystemExit(f"FAIL: transfer command accepted for {bad}")
    print("ok   transfer: 'none' and empty custom command rejected")
    check(
        sshtree.transfer_app_of({"scp_app": "FileZilla"}) == "filezilla",
        "transfer app name normalised",
    )

    # which applications are offered depends on the operating system
    saved = (sshtree.IS_WINDOWS, sshtree.IS_MAC, sshtree.shutil.which)
    real_find_filezilla = sshtree.find_filezilla
    try:
        sshtree.IS_WINDOWS, sshtree.IS_MAC = True, False
        check(
            sshtree.transfer_apps() == ("winscp", "filezilla", "custom", "none"),
            "Windows offers WinSCP and FileZilla",
        )
        check(sshtree.transfer_app_of({}) == "winscp", "Windows default is WinSCP")
        check(
            sshtree.transfer_app_of({"scp_app": "dolphin"}) == "winscp",
            "a Linux file manager is not used on Windows",
        )
        sshtree.IS_WINDOWS, sshtree.IS_MAC = False, True
        check(
            sshtree.transfer_apps() == ("filezilla", "custom", "none"),
            "macOS offers FileZilla only",
        )
        sshtree.IS_WINDOWS, sshtree.IS_MAC = False, False
        apps = sshtree.transfer_apps()
        check(
            "winscp" not in apps
            and apps[0] == "filezilla"
            and all(fm in apps for fm in sshtree.FILE_MANAGERS),
            f"Linux offers FileZilla and file managers, no WinSCP: {apps}",
        )
        fake_bin = {
            "krusader": "/opt/bin/krusader",
            "pcmanfm-qt": "/opt/bin/pcmanfm-qt",
        }
        sshtree.shutil.which = lambda name, *a, **k: fake_bin.get(name)
        sshtree.find_filezilla = lambda configured: None
        for value in ("winscp", "auto", "", "nonsense"):
            check(
                sshtree.transfer_app_of({"scp_app": value}) == "krusader",
                f"scp_app {value!r} on Linux picks the first installed app",
            )
        check(
            sshtree.transfer_app_of({"scp_app": "pcmanfm-qt"}) == "pcmanfm-qt",
            "an explicit file manager is kept",
        )
        s = {"host": "h", "user": "u", "port": 2200, "scp_app": "winscp"}
        check(
            sshtree.build_file_transfer_command(s)
            == ["/opt/bin/krusader", "--right", "sftp://u@h:2200/"],
            "krusader command",
        )
        check(
            sshtree.build_file_transfer_command({"host": "h", "scp_app": "pcmanfm-qt"})
            == ["/opt/bin/pcmanfm-qt", "--new-window", "sftp://h:22/"],
            "pcmanfm-qt command",
        )
        try:
            sshtree.build_file_transfer_command({"host": "h", "scp_app": "dolphin"})
        except FileNotFoundError:
            print("ok   missing file manager reported")
        else:
            raise SystemExit("FAIL: missing file manager accepted")
        fake_bin.clear()
        check(
            sshtree.transfer_app_of({}) == "filezilla",
            "nothing installed: FileZilla (and its 'not found' message)",
        )
    finally:
        sshtree.IS_WINDOWS, sshtree.IS_MAC, sshtree.shutil.which = saved
        sshtree.find_filezilla = real_find_filezilla

    # config find + folder defaults
    cfg = sshtree.Config(tmp / "sessions.json")
    cfg.load()
    check(cfg.created and cfg.path.exists(), "example config written on first run")
    hit = cfg.find("Home lab/Customers/acme-prod")
    check(
        hit is not None and hit[0]["name"] == "acme-prod" and len(hit[1]) == 2,
        "find by path",
    )
    check(cfg.find("nas") is not None and cfg.find("nas/x") is None, "find by name")
    s = sshtree.effective_settings(cfg, *hit)
    check(
        s["identity_file"] == "~/.ssh/homelab"
        and s["user"] == "alice"
        and s["options"]
        == {"ServerAliveInterval": 30, "StrictHostKeyChecking": "accept-new"},
        "defaults merge chain",
    )

    check(
        sshtree.activate_running_instance(tmp / "instance.json") is False,
        "no running instance -> False",
    )


def test_tunnels(tmp: Path):
    """Background tunnels, with a small Python program standing in for ssh."""
    import socket
    import time

    s = {
        "name": "t",
        "host": "bastion",
        "no_shell": True,
        "tunnels": ["L 8080 db:5432", "D 127.0.0.1:1080", "R 2222 localhost:22"],
        "options": {"batchmode": "no"},
    }
    check(sshtree.runs_in_background(s), "no_shell session runs in the background")
    check(
        not sshtree.runs_in_background({**s, "ssh_app": "putty"})
        and not sshtree.runs_in_background({**s, "no_shell": False}),
        "PuTTY and shell sessions keep their window",
    )
    cmd = sshtree.build_tunnel_command({**s, "no_shell": "yes"})
    check(
        "-N" in cmd
        and "batchmode=no" in cmd
        and "BatchMode=yes" not in cmd
        and "ExitOnForwardFailure=yes" in cmd
        and "ServerAliveInterval=15" in cmd,
        f"tunnel command adds its options, the session's own win: {cmd}",
    )
    texts, listeners = sshtree.describe_tunnels(s)
    check(
        texts == ["L 8080 > db:5432", "D 127.0.0.1:1080", "R 2222 > localhost:22"]
        and listeners == [("127.0.0.1", 8080), ("127.0.0.1", 1080)],
        f"forwards described: {texts} {listeners}",
    )
    check(
        sshtree.describe_tunnels({"tunnels": ["L [::1]:8080 [fe80::1]:80"]})
        == (["L [::1]:8080 > [fe80::1]:80"], [("::1", 8080)]),
        "IPv6 forward described",
    )

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    fake_ssh = [
        sys.executable,
        "-c",
        "import socket, time\n"
        f"s = socket.socket(); s.bind(('127.0.0.1', {port})); s.listen()\n"
        "time.sleep(60)",
    ]
    session = {"host": "h", "no_shell": True, "tunnels": [f"L {port} db:5432"]}

    def wait_for(tunnel, state, seconds=10.0):
        end = time.monotonic() + seconds
        while tunnel.state != state and time.monotonic() < end:
            mgr.check()
            time.sleep(0.05)
        return tunnel.state == state

    mgr = sshtree.TunnelManager()
    try:
        t = mgr.start(("a", "t"), "t", session, argv=fake_ssh)
        check(t.state == "connecting" and mgr.active() == [t], "tunnel starts")
        check(wait_for(t, "up"), f"tunnel is up once its port answers: {t.state}")
        check(mgr.start(("a", "t"), "t", session, argv=fake_ssh) is t, "no twin")
        t.proc.kill()
        check(
            wait_for(t, "down") and "exit status" in t.detail and not mgr.active(),
            f"a tunnel whose ssh died is down and stays listed: {t.detail!r}",
        )
        failing = [
            sys.executable,
            "-c",
            "import sys; sys.stderr.write('Warning: Permanently added x\\n"
            "u@h: Permission denied (publickey).\\n'); sys.exit(255)",
        ]
        t2 = mgr.start(("a", "t"), "t", session, argv=failing)
        check(
            t2 is not t
            and wait_for(t2, "down")
            and t2.detail == "u@h: Permission denied (publickey). (exit status 255)",
            f"ssh's last words explain the failure: {t2.detail!r}",
        )
        t3 = mgr.start(("a", "t"), "t", session, argv=fake_ssh)
        check(wait_for(t3, "up"), "a tunnel that is down can be started again")
        try:
            mgr.start(("b",), "b", session, argv=fake_ssh)
            check(False, "a port in use is refused")
        except ValueError as exc:
            check("already in use" in str(exc), f"a port in use is refused: {exc}")
        mgr.stop(("a", "t"))
        t3.wait_stopped()
        check(
            mgr.get(("a", "t")) is None and t3.proc.poll() is not None,
            "disconnect ends ssh and forgets the tunnel",
        )
        no_port = {"host": "h", "no_shell": True, "tunnels": ["R 2222 localhost:22"]}
        saved, sshtree.TUNNEL_SETTLE_SECONDS = sshtree.TUNNEL_SETTLE_SECONDS, 0.2
        try:
            t4 = mgr.start(
                ("r",),
                "r",
                no_port,
                argv=fake_ssh[:2] + ["import time; time.sleep(60)"],
            )
            check(wait_for(t4, "up"), "remote-only tunnel counts as up after a while")
        finally:
            sshtree.TUNNEL_SETTLE_SECONDS = saved
        # automatic reconnect: a tunnel that keeps failing is tried again
        # after a growing pause; switching it off stops that
        saved_delays, sshtree.TUNNEL_RETRY_DELAYS = sshtree.TUNNEL_RETRY_DELAYS, (
            0.2,
            30,
        )
        try:
            t5 = mgr.start(("x",), "x", no_port, argv=failing, reconnect=True)
            check(wait_for(t5, "down"), "failing tunnel goes down")
            mgr.check()
            check(
                t5.retry_in is not None and t5 in mgr.active(),
                f"a retry is planned and the tunnel still counts: {t5.retry_in}",
            )
            end = time.monotonic() + 10
            while mgr.get(("x",)) is t5 and time.monotonic() < end:
                mgr.check()
                time.sleep(0.05)
            t6 = mgr.get(("x",))
            check(
                t6 is not t5 and t6.reconnect and t6.attempts == 1,
                f"tried again after the pause: attempts={t6.attempts}",
            )
            check(wait_for(t6, "down"), "second try fails too")
            mgr.check()
            check(
                t6.retry_in is not None and t6.retry_in > 20,
                f"the pause grows: {t6.retry_in}",
            )
            t6.reconnect = False
            mgr.check()
            check(
                t6.retry_in is None and t6 not in mgr.active(),
                "switching reconnect off cancels the retry",
            )
            sshtree.TUNNEL_RETRY_DELAYS = (0.2, 0.2)
            t7 = mgr.start(("y",), "y", session, argv=fake_ssh, reconnect=True)
            check(wait_for(t7, "up"), "tunnel with reconnect is up")
            t7.proc.kill()
            end = time.monotonic() + 10
            while time.monotonic() < end:
                mgr.check()
                now = mgr.get(("y",))
                if now is not t7 and now.state == "up":
                    break
                time.sleep(0.05)
            now = mgr.get(("y",))
            mgr.check()
            check(
                now is not t7 and now.state == "up" and now.attempts == 0,
                f"a tunnel that died comes back by itself: {now.state}",
            )
        finally:
            sshtree.TUNNEL_RETRY_DELAYS = saved_delays
    finally:
        mgr.stop_all()
    check(t4.proc.poll() is not None, "stop_all ends every ssh")
    d = {"tunnel_reconnect": True, "user": "u"}
    check(
        sshtree.apply_settings(d, {"tunnel_reconnect": True, "user": "u"}) == []
        and sshtree.apply_settings(d, {"tunnel_reconnect": ""}) == ["tunnel_reconnect"]
        and sshtree.apply_settings(d, {"tunnel_reconnect": True})
        == ["tunnel_reconnect"]
        and d["tunnel_reconnect"] is True,
        f"settings checkbox stores true or nothing: {d}",
    )


def test_importer(tmp: Path):
    import import_putty_registry as imp

    pf = imp.parse_port_forwardings
    check(
        pf("L3306=db:3306,D9001=,4R2222=localhost:22,,6L80=[::1]:80")
        == ["L 3306 db:3306", "D 9001", "R 2222 localhost:22", "L 80 [::1]:80"],
        "PuTTY port forwardings parsed",
    )
    ppk = tmp / "mykey.ppk"
    ppk.write_bytes(b"")
    check(
        imp.map_key_file(str(ppk)) == (None, str(ppk).replace("\\", "/")),
        "ppk without OpenSSH twin kept for WinSCP",
    )
    (tmp / "mykey").write_bytes(b"")
    ident, wk = imp.map_key_file(str(ppk))
    check(
        ident is not None and ident.endswith("/mykey") and wk is None,
        f"ppk mapped to OpenSSH key: {ident}",
    )

    sessions = {
        "Default Settings": {"HostName": "", "AgentFwd": 1},
        "WinSCP temporary session": {"HostName": "x", "AgentFwd": 0},
        "alpha": {
            "HostName": "root@alpha.lan",
            "PortNumber": 22,
            "AgentFwd": 1,
            "PsmPath": "Sessions\\Lab\\Sub",
        },
        "beta": {
            "HostName": "beta.lan",
            "UserName": "admin",
            "PortNumber": 2222,
            "AgentFwd": 1,
            "PortForwardings": "L8080=localhost:80",
            "PsmPath": "Sessions\\Lab",
        },
        "gamma": {
            "HostName": "gamma",
            "AgentFwd": 0,
            "X11Forward": 1,
            "Compression": 1,
            "RemoteCommand": "uptime",
            "ProxyMethod": 5,
            "ProxyTelnetCommand": "plink -nc %host:%port gw",
        },
    }
    tree, derived, notes = imp.build_tree(sessions)
    check(derived == {"agent_forwarding": True}, f"derived defaults: {derived}")
    names = [n["name"] for n in tree]
    check(names == ["Lab", "gamma"], f"top level: {names}")
    lab = tree[0]["children"]
    check(
        [n["name"] for n in lab] == ["Sub", "beta"],
        f"Lab folder: {[n['name'] for n in lab]}",
    )
    alpha = lab[0]["children"][0]
    check(
        alpha == {"name": "alpha", "host": "alpha.lan", "user": "root"},
        f"alpha: {alpha}",
    )
    beta = lab[1]
    check(
        beta
        == {
            "name": "beta",
            "host": "beta.lan",
            "user": "admin",
            "port": 2222,
            "tunnels": ["L 8080 localhost:80"],
        },
        f"beta: {beta}",
    )
    gamma = tree[1]
    check(
        gamma["agent_forwarding"] is False
        and gamma["x11"] is True
        and gamma["command"] == "uptime"
        and gamma["options"] == {"Compression": "yes"}
        and "plink" in gamma["_note"],
        f"gamma: {gamma}",
    )
    check(len(notes) == 1 and notes[0].startswith("gamma:"), f"notes: {notes}")
    # the GUI import applies the same tree to a config: merge, then replace + backup
    cfg = sshtree.Config(tmp / "import-target.json")
    cfg.load()
    before = len(list(sshtree.walk_sessions(cfg.tree, [])))
    added = sshtree.apply_putty_import(
        cfg, json.loads(json.dumps(tree)), derived, "merge"
    )
    cfg.save()
    check(
        added == 3
        and len(list(sshtree.walk_sessions(cfg.tree, []))) == before + 3
        and cfg.defaults.get("agent_forwarding") is True,
        f"GUI import merge: added={added}",
    )
    replaced = sshtree.apply_putty_import(
        cfg, json.loads(json.dumps(tree)), derived, "replace"
    )
    backups = list(tmp.glob("import-target.json.bak-*"))
    check(
        replaced == 3
        and [n["name"] for n in cfg.tree] == ["Lab", "gamma"]
        and len(backups) == 1,
        f"GUI import replace with backup: {replaced} {backups}",
    )

    existing = [
        {"name": "Lab", "children": [{"name": "beta", "host": "old"}]},
        {"name": "mine", "host": "m"},
    ]
    added = imp.merge_trees(existing, tree)
    check(
        added == 2
        and existing[0]["children"][0]["host"] == "old"
        and [n["name"] for n in existing] == ["Lab", "mine", "gamma"],
        f"merge keeps existing: {existing}",
    )


def test_gui(tmp: Path):
    import tkinter as tk
    from tkinter import messagebox, simpledialog

    cfg = sshtree.Config(tmp / "sessions.json")
    cfg.load()
    messagebox.askyesno = lambda *a, **k: True
    messagebox.showerror = lambda *a, **k: (_ for _ in ()).throw(
        AssertionError(f"showerror: {a}")
    )
    simpledialog.askstring = lambda *a, **k: "Smoke folder"
    results = {}

    def fill_dialog(app, values, tunnels=None):
        dialogs = [w for w in app.winfo_children() if isinstance(w, tk.Toplevel)]
        assert dialogs, "no dialog open"
        dlg = dialogs[-1]
        for k, v in values.items():
            dlg.vars[k].set(v)
        if tunnels:
            dlg.texts["tunnels"].delete("1.0", "end")
            dlg.texts["tunnels"].insert("1.0", tunnels)
        dlg._ok()

    def drive(app):
        try:
            # a bare X server (xvfb in CI) never hands the window the input
            # focus by itself, and the focus checks below depend on it
            app.focus_force()
            app.update()
            # the test drives the widgets directly; keystrokes or clicks from a
            # person at the machine must not reach them meanwhile
            for w in (app, app.tree, app.filter_entry):
                w.bindtags((str(w),))
            names = [app.tree.item(i, "text") for i in app.tree.get_children("")]
            results["top"] = names
            app.set_all_open(True)

            # background tunnels: a no_shell session connects without a
            # window and shows up in the panel at the bottom
            import socket
            import time

            def menu_labels(menu):
                end = menu.index("end")
                return [
                    menu.entrycget(i, "label")
                    for i in range(0 if end is None else end + 1)
                    if menu.type(i) == "command"
                ]

            def icon_of(widget, iid):
                image = widget.item(iid, "image")
                image = image[0] if isinstance(image, (tuple, list)) else image
                return next(k for k, v in app.icons.items() if str(v) == str(image))

            def wait_state(tunnel, state):
                end = time.monotonic() + 10
                while tunnel.state != state and time.monotonic() < end:
                    app.update()
                    time.sleep(0.05)
                app.update()
                return tunnel.state

            with socket.socket() as probe:
                probe.bind(("127.0.0.1", 0))
                port = probe.getsockname()[1]
            key = ("Home lab", "db tunnel")
            app.select_path(key)
            node = app.selected_node()
            saved_tunnels, node["tunnels"] = node["tunnels"], [f"L {port} db:5432"]
            real_build = sshtree.build_tunnel_command
            sshtree.build_tunnel_command = lambda s: [
                sys.executable,
                "-c",
                "import socket, time\n"
                f"s = socket.socket(); s.bind(('127.0.0.1', {port})); s.listen()\n"
                "time.sleep(60)",
            ]
            tun = {}
            try:
                row = app.selected_iid()
                tun["idle_icon"] = icon_of(app.tree, row)
                tun["panel_hidden"] = not app.tunnel_panel.winfo_manager()
                tun["menu_idle"] = menu_labels(app.build_context_menu("session"))[:2]
                app.after_launch = "hide"
                app.launch_selected()
                app.update()
                app.after_launch = "stay"
                tunnel = app.tunnels.get(key)
                tun["window_stays"] = app.state()
                tun["panel_shown"] = bool(app.tunnel_panel.winfo_manager())
                rows = app.tunnel_list.get_children("")
                tun["connecting"] = (
                    app.tunnel_list.item(rows[0], "text"),
                    icon_of(app.tunnel_list, rows[0]),
                    icon_of(app.tree, row),
                )
                tun["up_state"] = wait_state(tunnel, "up")
                rows = app.tunnel_list.get_children("")
                tun["up"] = (
                    app.tunnel_list.item(rows[0], "text"),
                    icon_of(app.tunnel_list, rows[0]),
                    icon_of(app.tree, row),
                )
                tun["menu_up"] = menu_labels(app.build_context_menu("session"))[:2]
                app.launch_selected()  # a second Enter starts no twin
                tun["no_twin"] = app.tunnels.get(key) is tunnel
                app.rebuild()  # the icon survives a rebuild of the tree
                tun["up_rebuilt"] = icon_of(app.tree, app.selected_iid())
                tunnel.proc.kill()
                tun["down_state"] = wait_state(tunnel, "down")
                rows = app.tunnel_list.get_children("")
                tun["down"] = (
                    icon_of(app.tunnel_list, rows[0]),
                    icon_of(app.tree, app.selected_iid()),
                    "exit status" in app.tunnel_list.item(rows[0], "text"),
                )
                app.tunnel_list.selection_set(rows[0])
                tun["menu_down"] = menu_labels(app.build_tunnel_menu())
                # the checkbox in the panel's menu: switches the tunnel and
                # is written to the session; unticking removes the key again
                menu = app.build_tunnel_menu()
                tun["check_label"] = [
                    menu.entrycget(i, "label")
                    for i in range(menu.index("end") + 1)
                    if menu.type(i) == "checkbutton"
                ]
                app._reconnect_var.set(True)
                app.toggle_tunnel_reconnect()
                tun["check_on"] = (tunnel.reconnect, node.get("tunnel_reconnect"))
                app.build_tunnel_menu()
                tun["check_shown"] = app._reconnect_var.get()
                app._reconnect_var.set(False)
                app.toggle_tunnel_reconnect()
                tun["check_off"] = (
                    tunnel.reconnect,
                    "tunnel_reconnect" in node,
                    tunnel.retry_at,
                )
                app.reconnect_tunnel()
                tunnel = app.tunnels.get(key)
                tun["reconnected"] = wait_state(tunnel, "up")
                app.select_tunnel_row(key)
                tun["menu_panel_up"] = menu_labels(app.build_tunnel_menu())
                app.disconnect_tunnel()
                app.update()
                tunnel.wait_stopped()
                tun["gone"] = (
                    app.tunnels.get(key) is None,
                    tunnel.proc.poll() is not None,
                    not app.tunnel_panel.winfo_manager(),
                    icon_of(app.tree, app.selected_iid()),
                )
            finally:
                sshtree.build_tunnel_command = real_build
                node["tunnels"] = saved_tunnels
                app.tunnels.stop_all()
            results["tunnel"] = tun

            app.select_path(("Home lab", "Customers", "acme-prod"))
            app.on_select()
            results["status"] = app.status_var.get()
            results["cmd_copy"] = None
            app.copy_command()
            results["cmd_copy"] = app.clipboard_get()
            app.select_edge(first=True)
            results["home"] = app.selected_path()
            app.select_edge(first=False)
            results["end"] = app.selected_path()
            app.filter_var.set("nas")
            app.select_edge(first=False)
            results["end_nested"] = app.selected_path()
            app.tree.selection_set(())
            app.filter_var.set("acme")
            app.focus_first_session()
            results["enter_select"] = app.selected_path()
            results["enter_focus"] = app.focus_get() is app.tree
            app.filter_var.set("zzz-nothing")
            app.tree.selection_set(())
            app.focus_first_session()
            results["enter_none"] = app.selected_path()
            app.filter_var.set("")

            # filter bar: hidden at start, opened by Ctrl+F / typing, Escape in stages
            results["bar_hidden_at_start"] = not app.filter_bar.winfo_manager()
            app.show_filter("abc")
            app.update()
            results["bar_shown"] = bool(app.filter_bar.winfo_manager())
            # Ctrl+F on an existing filter selects the whole text
            results["typed_not_selected"] = not app.filter_entry.selection_present()
            app.show_filter()
            app.update()
            results["ctrlf_selected"] = (
                app.filter_entry.selection_present()
                and app.filter_entry.selection_get() == "abc"
            )
            # Ctrl+A selects the whole text as well; it is a class binding,
            # so the entry needs its class tag back for this one keystroke
            app.filter_entry.selection_clear()
            app.filter_entry.focus_force()
            app.update()
            app.filter_entry.bindtags((str(app.filter_entry), "TEntry"))
            app.filter_entry.event_generate("<Control-a>")
            app.update()
            app.filter_entry.bindtags((str(app.filter_entry),))
            results["ctrla_selected"] = (
                app.filter_entry.selection_present()
                and app.filter_entry.selection_get() == "abc"
            )
            app.on_escape()
            results["esc_cleared"] = app.filter_var.get()
            results["bar_after_clear"] = bool(app.filter_bar.winfo_manager())
            app.on_escape()
            app.update()
            results["bar_after_second_esc"] = bool(app.filter_bar.winfo_manager())
            saved_action, app.close_action = app.close_action, "hide"
            app.on_escape()
            app.update()
            results["esc_state"] = app.state()
            app.close_action = saved_action
            app.show_window()
            app.update()

            app.filter_var.set("acme")
            results["filtered"] = sorted(app.tree.item(i, "text") for i in app.nodes)
            app.filter_var.set("")

            # New session through the dialog
            app.tree.selection_set(())
            app.after(
                150,
                lambda: fill_dialog(
                    app,
                    {
                        "name": "smoke",
                        "host": "10.9.9.9",
                        "port": "2201",
                        "no_shell": "yes",
                    },
                    "L 8080 localhost:80\nD 1080",
                ),
            )
            app.new_session()
            # the new session is highlighted and the tree has the focus
            results["new_selected"] = app.selected_path()
            # on a bare X server nothing hands the focus back to the window
            # after the modal dialog closes (a window manager does); mimic that
            app.focus_force()
            app.update()
            results["new_focus"] = app.focus_get() is app.tree
            # Edit it: rename + move into a folder
            app.select_path(("smoke",))
            dlg_folder = "Home lab/Customers"

            def set_folder_then_ok():
                dlg = [w for w in app.winfo_children() if isinstance(w, tk.Toplevel)][
                    -1
                ]
                dlg.folder_var.set(dlg_folder)
                fill_dialog(app, {"name": "smoke2"})

            app.after(150, set_folder_then_ok)
            app.edit_session()
            results["edit_selected"] = app.selected_path()
            # duplicate: Enter in the Name field saves, the copy is highlighted
            app.select_path(("Home lab", "Customers", "smoke2"))

            def press_enter_in_dialog():
                dlg = [w for w in app.winfo_children() if isinstance(w, tk.Toplevel)][
                    -1
                ]
                dlg.vars["name"].set("smoke3")
                dlg._on_return(None)  # Enter with the Name entry focused

            app.after(150, press_enter_in_dialog)
            app.duplicate_session()
            results["dup_selected"] = app.selected_path()

            # Enter inside the tunnels text box must NOT save
            def enter_in_text_box():
                dlg = [w for w in app.winfo_children() if isinstance(w, tk.Toplevel)][
                    -1
                ]
                from types import SimpleNamespace

                # Ctrl+A in a multi-line box and in a classic entry (as in
                # the folder name prompts) selects everything, Caps Lock or not
                box = dlg.texts["tunnels"]
                dlg.notebook.select(1)  # the Tunnels tab, so the box can take focus
                dlg.update()
                box.delete("1.0", "end")
                box.insert("1.0", "L 8080 localhost:80\nD 1080")
                box.focus_force()
                dlg.update()
                box.event_generate("<Control-a>")
                dlg.update()
                results["ctrla_text"] = (
                    box.tag_ranges("sel")
                    and box.get("sel.first", "sel.last")
                    == box.get("1.0", "end-1c")
                    != ""
                )
                plain = tk.Entry(dlg)
                plain.insert(0, "classic entry")
                plain.pack()
                plain.focus_force()
                dlg.update()
                plain.event_generate("<Control-A>")
                dlg.update()
                results["ctrla_classic"] = (
                    plain.selection_present()
                    and plain.selection_get() == "classic entry"
                )
                event = SimpleNamespace(widget=dlg.texts["tunnels"])
                results["enter_in_text_keeps_dialog"] = (
                    dlg._on_return(event) is None and dlg.winfo_exists()
                )
                dlg.destroy()

            app.after(150, enter_in_text_box)
            app.edit_session()
            # New folder at top level, move smoke2 into it by the move helper
            app.tree.selection_set(())
            app.new_folder()
            app.select_path(("Home lab", "Customers", "smoke2"))
            app._move(app.selected_iid(), ("Smoke folder",))
            # Delete the example-host session
            app.select_path(("example-host",))
            app.delete_node()
            results["sort_host"] = None
            app.sort_var.set("host")
            app.on_sort_change()
            app.locked_var.set(True)
            app.on_lock_change()
            results["locked_title"] = app.title()
            app.locked_var.set(False)
            app.on_lock_change()
            app.refresh()

            # single-instance activation: a second launch talks to this window
            results["activated"] = sshtree.activate_running_instance(
                tmp / "instance.json", "show"
            )
            results["activation_event"] = app.events.get(timeout=2)
            # use the withdraw path: iconify needs a window manager (none on xvfb)
            saved_action, app.close_action = app.close_action, "hide"
            app.hide_window()
            app.update()
            results["hidden_state"] = app.state()
            app.show_window()
            app.update()
            results["shown_state"] = app.state()
            app.close_action = saved_action

            # after_launch: the window gets out of the way once a session runs
            real_launch, real_error = sshtree.launch_session, messagebox.showerror
            launched = []
            sshtree.launch_session = lambda s: launched.append(s.get("name")) or [
                "ssh",
                "demo",
            ]
            try:
                app.select_path(("Home lab", "nas"))
                for mode in ("stay", "minimize", "hide"):
                    app.deiconify()
                    app.update()
                    app.after_launch = mode
                    app.launch_selected()
                    app.update()
                    results[f"al_{mode}"] = app.state()
                # a launch that fails must leave the window where it is
                app.deiconify()
                app.update()
                sshtree.launch_session = lambda s: (_ for _ in ()).throw(
                    RuntimeError("boom")
                )
                messagebox.showerror = lambda *a, **k: None
                app.after_launch = "hide"
                app.launch_selected()
                app.update()
                results["al_failed"] = app.state()
            finally:
                sshtree.launch_session, messagebox.showerror = real_launch, real_error
                app.after_launch = "stay"
                app.deiconify()
                app.update()
            results["al_launched"] = launched

            # context menus: built per target, no disabled entries anywhere
            def labels(menu):
                out = []
                end = menu.index("end")
                for i in range(0 if end is None else end + 1):
                    if menu.type(i) in ("command", "cascade", "checkbutton"):
                        out.append(menu.entrycget(i, "label"))
                        if menu.entrycget(i, "state") == "disabled":
                            out.append("<DISABLED>")
                return out

            menus = {
                kind: labels(app.build_context_menu(kind))
                for kind in ("session", "folder", "background")
            }
            app.locked_var.set(True)
            menus["session_locked"] = labels(app.build_context_menu("session"))
            app.locked_var.set(False)
            results["menus"] = menus

            # settings: the dialog's result is applied to the defaults
            defaults = dict(app.cfg.defaults)
            changed = sshtree.apply_settings(
                defaults, {"ssh_app": "putty", "user": "", "font": "Tahoma 8"}
            )
            results["settings"] = (
                sorted(changed),
                defaults.get("ssh_app"),
                "user" in defaults,
                defaults.get("font"),
            )

            # scrollbar auto-hides: few rows -> hidden, many rows -> shown
            app.geometry("360x600")
            app.set_all_open(True)
            app.update()
            results["vsb_tall"] = bool(app.vsb.winfo_manager())
            dummies = [app.tree.insert("", "end", text=f"dummy{i}") for i in range(60)]
            app.update()
            results["vsb_small"] = bool(app.vsb.winfo_manager())
            app.tree.delete(*dummies)
            app.update()
            results["vsb_after"] = bool(app.vsb.winfo_manager())

            # re-showing keeps the inner focus: tree entry stays focused,
            # and the filter entry stays focused if the user was typing there
            app.hide_filter()
            app.select_path(("Home lab", "Customers", "acme-prod"))
            app.tree.focus_set()
            app.update()
            app.hide_window()
            app.update()
            app.show_window()
            app.update()
            results["refocus_tree"] = app.focus_get() is app.tree
            results["refocus_sel"] = app.selected_path()
            app.show_filter("acme")
            app.update()
            app.hide_window()
            app.update()
            app.show_window()
            app.update()
            results["refocus_entry"] = app.focus_get() is app.filter_entry
            app.hide_filter()
        except Exception:  # noqa: BLE001
            import traceback

            results["error"] = traceback.format_exc()
        finally:
            app.on_close()

    sshtree.run_gui(cfg, on_ready=drive)

    check(
        "error" not in results, f"GUI script ran without error: {results.get('error')}"
    )
    check(
        results["top"] == ["Home lab", "example-host"],
        f"top level order: {results['top']}",
    )
    check(
        results["status"].split()[0].lower().rstrip('"').endswith(("ssh", "ssh.exe"))
        and "alice@10.0.0.5" in results["status"],
        f"status preview: {results['status']}",
    )
    check(results["cmd_copy"] == results["status"], "copy command matches preview")
    check(
        results["filtered"] == ["Customers", "Home lab", "acme-prod"],
        f"filter: {results['filtered']}",
    )
    check("[locked]" in results["locked_title"], "lock shows in title")
    check(
        results["home"] == ("Home lab",)
        and results["end"] == ("example-host",)
        and results["end_nested"] == ("Home lab", "nas"),
        f"Home/End: {results['home']} {results['end']} {results['end_nested']}",
    )
    check(
        results["enter_select"] == ("Home lab", "Customers", "acme-prod")
        and results["enter_focus"] is True
        and results["enter_none"] is None,
        f"Enter in filter selects first match: {results['enter_select']} "
        f"focus={results['enter_focus']} none={results['enter_none']}",
    )
    check(
        results["bar_hidden_at_start"]
        and results["bar_shown"]
        and results["esc_cleared"] == ""
        and results["bar_after_clear"]
        and not results["bar_after_second_esc"]
        and results["esc_state"] == "withdrawn"
        and results["ctrlf_selected"]
        and results["typed_not_selected"],
        "filter bar hidden by default; Escape clears, hides the bar, then the window: "
        f"ctrlf_selects={results['ctrlf_selected']} typed_unselected={results['typed_not_selected']} "
        f"{ {k: v for k, v in results.items() if k.startswith(('bar', 'esc'))} }",
    )
    check(results["ctrla_selected"], "Ctrl+A selects the whole filter text")
    check(
        results["ctrla_text"] and results["ctrla_classic"],
        f"Ctrl+A selects all in text boxes and classic entries: "
        f"text={results['ctrla_text']} classic={results['ctrla_classic']}",
    )
    check(
        results["activated"] is True and results["activation_event"] == "show",
        f"activation via socket: {results['activated']} / {results['activation_event']}",
    )
    check(
        results["hidden_state"] in ("iconic", "withdrawn")
        and results["shown_state"] == "normal",
        f"hide/show window: {results['hidden_state']} -> {results['shown_state']}",
    )
    check(not (tmp / "instance.json").exists(), "instance.json removed on exit")
    check(
        results["al_stay"] == "normal"
        and results["al_hide"] == "withdrawn"
        and results["al_minimize"] != "withdrawn"  # iconify needs a window manager
        and results["al_failed"] == "normal"
        and results["al_launched"] == ["nas"] * 3,
        "after_launch: stay / minimize / hide, and a failed launch stays: "
        f"{ {k: v for k, v in results.items() if k.startswith('al_')} }",
    )
    check(
        results["new_selected"] == ("smoke",)
        and results["new_focus"]
        and results["edit_selected"] == ("Home lab", "Customers", "smoke2")
        and results["dup_selected"] == ("Home lab", "Customers", "smoke3")
        and results["enter_in_text_keeps_dialog"],
        "dialog: Enter saves (not in text boxes), new/edited/duplicated row is "
        f"highlighted: {results['new_selected']} {results['edit_selected']} "
        f"{results['dup_selected']} focus={results['new_focus']} "
        f"enter_in_text_keeps_dialog={results['enter_in_text_keeps_dialog']}",
    )
    tun = results["tunnel"]
    check(
        tun["idle_icon"] == "tunnel_None"
        and tun["panel_hidden"]
        and tun["menu_idle"] == ["Connect Tunnel", "Launch In Terminal"],
        f"tunnel session: own icon, own menu, no panel yet: {tun['idle_icon']} "
        f"{tun['menu_idle']} hidden={tun['panel_hidden']}",
    )
    check(
        tun["panel_shown"]
        and tun["window_stays"] == "normal"
        and tun["connecting"]
        == ("db tunnel   connecting...", "dot_connecting", "tunnel_connecting"),
        f"tunnel connects in the background, window stays: {tun['connecting']} "
        f"{tun['window_stays']}",
    )
    check(
        tun["up_state"] == "up"
        and tun["up"][1:] == ("dot_up", "tunnel_up")
        and tun["up"][0].startswith("db tunnel   L ")
        and tun["up_rebuilt"] == "tunnel_up"
        and tun["menu_up"] == ["Disconnect Tunnel", "Launch In Terminal"]
        and tun["no_twin"],
        f"tunnel up: green dot, forwards listed: {tun['up']} {tun['menu_up']}",
    )
    check(
        tun["down_state"] == "down"
        and tun["down"] == ("dot_down", "tunnel_down", True)
        and tun["menu_down"][:2] == ["Reconnect", "Remove From List"],
        f"tunnel whose ssh died: red dot and the reason: {tun['down']} "
        f"{tun['menu_down']}",
    )
    check(
        tun["reconnected"] == "up"
        and tun["menu_panel_up"][0] == "Disconnect"
        and tun["gone"] == (True, True, True, "tunnel_None"),
        f"reconnect, then disconnect clears the panel: {tun['gone']}",
    )
    check(
        tun["check_label"] == ["Reconnect Automatically"]
        and tun["check_on"] == (True, True)
        and tun["check_shown"] is True
        and tun["check_off"] == (False, False, None),
        f"reconnect checkbox in the panel menu: {tun['check_label']} "
        f"on={tun['check_on']} off={tun['check_off']}",
    )
    m = results["menus"]
    check(
        all("<DISABLED>" not in v for v in m.values()),
        f"no disabled context menu entries: {m}",
    )
    check(
        m["session"][:1] == ["Launch Session"]
        and "Edit Session..." in m["session"]
        and "Delete Session" in m["session"]
        and "Rename Folder..." not in m["session"]
        and m["session"][-1] == sshtree.APP_NAME,
        f"session menu: {m['session']}",
    )
    check(
        m["folder"][:2] == ["Launch All Sessions", "Launch All Including Subfolders"]
        and "New Subfolder..." in m["folder"]
        and "Rename Folder..." in m["folder"]
        and "Launch Session" not in m["folder"]
        and "Edit Session..." not in m["folder"],
        f"folder menu: {m['folder']}",
    )
    check(
        m["background"][:2] == ["New Session...", "New Folder..."]
        and "Settings..." in m["background"]
        and "About" in m["background"]
        and "Exit" in m["background"]
        and "Launch Session" not in m["background"],
        f"background menu: {m['background']}",
    )
    check(
        "Edit Session..." not in m["session_locked"]
        and "Launch Session" in m["session_locked"],
        f"locked session menu hides editing: {m['session_locked']}",
    )
    check(
        results["settings"]
        == (["font", "ssh_app", "user"], "putty", False, "Tahoma 8"),
        f"settings applied: {results['settings']}",
    )
    check(
        results["vsb_tall"] is False
        and results["vsb_small"] is True
        and results["vsb_after"] is False,
        f"scrollbar auto-hide: few={results['vsb_tall']} many={results['vsb_small']} "
        f"after={results['vsb_after']}",
    )
    check(
        results["refocus_tree"]
        and results["refocus_sel"] == ("Home lab", "Customers", "acme-prod")
        and results["refocus_entry"],
        f"re-show restores inner focus: tree={results['refocus_tree']} "
        f"sel={results['refocus_sel']} entry={results['refocus_entry']}",
    )

    saved = json.loads((tmp / "sessions.json").read_text(encoding="utf-8"))
    top_names = [n["name"] for n in saved["tree"]]
    check(
        "example-host" not in top_names and "Smoke folder" in top_names,
        f"saved top level: {top_names}",
    )
    folder = next(n for n in saved["tree"] if n["name"] == "Smoke folder")
    check(
        [n["name"] for n in folder["children"]] == ["smoke2"],
        f"moved session: {folder}",
    )
    smoke = folder["children"][0]
    check(
        smoke
        == {
            "name": "smoke2",
            "host": "10.9.9.9",
            "port": 2201,
            "no_shell": True,
            "tunnels": ["L 8080 localhost:80", "D 1080"],
        },
        f"dialog values saved: {smoke}",
    )
    state = json.loads((tmp / "state.json").read_text(encoding="utf-8"))
    check(
        state["sort"] == "host"
        and "geometry" in state
        and ["Home lab"] in state["expanded"],
        f"state saved: {state}",
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        test_builders(tmp)
        test_tunnels(tmp)
        test_importer(tmp)
        if os.environ.get("SSHTREE_SKIP_GUI"):
            print("info GUI test skipped (SSHTREE_SKIP_GUI set)")
        else:
            test_gui(tmp)
    print("ALL OK")
