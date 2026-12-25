# Riffkit in the Windows Start menu: what it would take

Not built. `riffkit setup-menu` is for Linux only and says so elsewhere.

- **The shortcut:** a `.lnk` file in
  `%APPDATA%\Microsoft\Windows\Start Menu\Programs`, made with PowerShell's
  `WScript.Shell`, with `brand/exports/windows-riffkit.ico` as its icon. The
  icon isn't in the wheel yet.
- **No black window:** `riffkit.exe` is a console program, so a click would open
  a console that ends Riffkit when closed. The shortcut needs `pythonw.exe`
  with a small start file. `pythonw` has no `sys.stdout` or `sys.stderr`, so
  `riffkit_app.main` needs somewhere to print.
- **Saying why it failed:** a message box, from something that still works when
  Riffkit's own Python doesn't. On Linux that is a shell script.
- **One server for two quick clicks:** `one_start_at_a_time` uses `fcntl`, which
  Windows doesn't have. `msvcrt.locking` or a named mutex would do it.
- **Testing:** GitHub's Windows machine can make the shortcut, start it and see
  the page answer. It can't show what a person sees: the icon, a flash of a
  console, or the message box. That needs a look on a real Windows computer.
