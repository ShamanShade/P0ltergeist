# P0ltergeist

Everything installed on your PC on one full-screen page, with TinyRec macros built in. Windows only.

**Start it:** install Python 3.10 or newer from python.org, then double-click `Start P0ltergeist.bat`.
The first start downloads what it needs.

- **Found by itself:** Steam, Epic, GOG and Xbox games, Roblox, Modrinth instances, and Start menu programs.
- **Your own software:** *Add software* > *Watch a folder*, tick the programs you want.
- **Roblox experiences:** *Add software* > *Pin a Roblox experience*, paste the link.
- **Macros:** open the TinyRec tile to record and save one, then pick a game > *Add a macro*. Launching the game
  opens TinyRec with it loaded; with several you choose one. Press your TinyRec play hotkey when you're in.
  Macros never start by themselves.
- **Recent and play time:** Steam and Modrinth times are read from those apps. P0ltergeist counts other games and
  your own .exe programs while it's open. Windows programs and scripts aren't counted.
- **Your own look:** pick a tile > *More* (or right-click it) to change its name or picture.
- **Collections:** *More* > *Collections* makes your own filters, such as "Horror". *Surprise me* picks a random game
  from what's showing.
- **Hiding things:** pick a tile > *Hide*. To hide or bring back many at once, use *Settings*.
- **Ember:** sign in on the right for friends, chat and "Playing ...". *Join* puts you in a friend's Roblox server if
  their Roblox privacy settings allow it. Staying signed in to the Ember app as well needs an Ember server with
  the "panel" feature; older ones allow one sign-in at a time.
- **Keys:** arrows to move, Enter to launch, F5 to look again, F11 to leave full screen.

- **Power:** close P0ltergeist, sleep, restart or shut down. *Settings* can start P0ltergeist with Windows.
- **Xbox controller:** stick or D-pad to move, A launch, B back, X pin, Y more, LB/RB change filter, Menu settings,
  View to type a search, RT into the Ember panel and LT out. A on a text box opens the on-screen keyboard. Hold
  View and Menu for a second in a game to come back to P0ltergeist.

Your library choices are saved in `%APPDATA%\P0ltergeist\config.json`. TinyRec keeps its settings in
`tinyrec/tinyrec_config.json`, which isn't uploaded to GitHub.

**Installer:** pushing to `main` on GitHub builds `P0ltergeist-Setup.exe`, checks it and puts it on the Releases page.
Installed copies then offer the update. Copies run from this folder don't update themselves.

Tests: `python tests/test_library.py`, `python tests/test_app.py`,
`python tests/test_ember.py path/to/Ember`, `python tinyrec/tests/test_rec.py tinyrec`
