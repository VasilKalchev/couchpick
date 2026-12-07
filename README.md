# Couchpick

Fullscreen game picker that pops up when you turn your gamepad on.
Lists native `.desktop` games, Bottles programs and Heroic (Epic) games, launches
the one you pick and exits.

## How it works

- `70-couchpick.rules`: udev rule. When a joystick device (`/dev/input/jsN`)
  appears, it asks the systemd user manager to start `couchpick@jsN.service`.
  Nothing runs while you are not using the gamepad.
- `couchpick.py`:
  1. exits unless that device is a gamepad (keyboard and mouse receivers often
     add a joystick device too), or another menu is already open
  2. scans for games (about 0.3 s, no Qt loaded yet)
  3. exits if a game is already running (`wineserver`, a Steam game, a native
     game binary or its flatpak), so a pad that reconnects mid-game does nothing
  4. otherwise shows the menu, reading `/dev/input/jsN` directly (event driven,
     no polling)
  5. launches the game in its own transient systemd unit and exits
- Started by udev, the menu closes when the gamepad goes to sleep. Started by
  hand (`./couchpick.py`), it keeps running and picks the gamepad up whenever
  it turns on (inotify on `/dev/input`, no polling).

Code: `couchpick/config.py` (settings), `couchpick/games.py` (finding, launching,
"already in a game"), `couchpick/artwork.py` (online covers), `couchpick/ui.py` (the menu),
`couchpick/paint.py` (drawing helpers and tile layout), `couchpick/sound.py` (cursor sounds).

## Controls

| Gamepad            | Keyboard        | Action |
|--------------------|-----------------|--------|
| D-pad / left stick | arrows          | move   |
| A                  | Enter / Space   | play   |
| X                  | V / Tab         | switch view: posters / thumbnails |
| Y                  | F11             | window / fullscreen |
| LT / RT            | PageUp / PageDown | a screenful up / down; in Name order, the previous / next letter (Home / End: first / last) |
| LB / RB            | Shift+arrows    | move the selected tile (Order: Custom only) |
| Back + LB / RB     |                 | jump to the screen on the left / right (saved as the Screen setting) |
| Start              | S / Menu        | settings |
| B / Back (hold)    | Esc / Q / Backspace (hold) | close the menu |
| B / Back           | Esc / Q / Backspace | leave settings |

On the games, B (or Esc) closes the menu only when held for a moment; its
button in the footer fills up meanwhile. B means "back" everywhere else, so one
press too many after leaving the settings does not close the menu.

Back + LB / RB moves the menu to the next screen in either direction, in window
mode too (through a KWin script, since a Wayland window cannot place itself).
So that the combination does not also go back, Back on its own acts when it is
released, not when it is pressed (on the games a jump cancels the hold to close).

The footer shows the selected game's full title, its launcher and its place in
the list, or, in the settings, where you are.

Mouse: click a tile to select it, click it again (or double-click) to play.
In settings, hovering picks a line, a click opens its values, the ‹ › arrows
step back and forward. The wheel moves up and down, right-click or a click beside
the panel goes back. In fullscreen the pointer hides when the pad or keyboard
is used and comes back when the mouse moves. The button hints in the footer
follow what was used last: gamepad buttons, keys, or, for the mouse, buttons to
click (Play, Settings, Close and so on).

After A the menu shows the game's poster and "Starting…" until the game's
window takes over (at most 4 seconds), then exits. If the launch command fails
in that time, it says what went wrong in plain words (not installed any more,
can't be run, or quit right away), with the exit status in small print: X hides
the game from the menu, A tries again (not offered when the program is missing),
B goes back to the games.

Settings screen, in groups:

- Library: order (recently played, name, or custom), and Games: every game
  with a switch to show or hide it in the menu
- Game art: Game (left/right goes through every game, hidden ones too; A opens
  its poster and thumbnail), online artwork on/off
- Look: view, short titles on/off, size of tiles and text (small, medium, large, huge),
  background (art of the selected game, or a gradient), background blur (Off
  to 10)
- Display: mode (window/fullscreen), screen (KDE primary or a fixed output)
- Sound: click, tick, pop, blip, knock, bubble or off (each plays when chosen),
  and its volume
- Controller: button labels (Xbox, Nintendo or PlayStation names in the footer;
  the bottom face button always plays and the right one goes back), and whether
  the menu opens when a pad turns on (see Auto-launch)

Up/down picks a line, left/right steps its value, A opens the list of its
values to choose from (Game and Games: A opens their page), B goes back;
changes are saved right away. The list scrolls when it does not fit.

Custom order (Settings, Order: Custom; moving tiles is off in the other
orders): in the menu, LB / RB move the selected tile back / forward. In Games,
X picks up the selected game (in another order this switches to Custom,
starting from the order shown), up/down moves it, X (or A / B) drops it. With
the mouse, drag a game by its ⠿ grip. Games that are new since go at the end.

A game's page: its poster and thumbnail side by side; left/right picks one,
A opens a grid of every image found for the game: the launcher's art, Bottles'
cover, and (with online artwork on) Steam's poster, capsules, banner and
screenshots plus the Wikipedia infobox image. Images of the right shape come
first; each one shows its size in a corner. "Automatic" goes back
to the art the menu picks by itself. Choices live in `settings.json` under
`art_pick`.

By default recently played games move to the front. With "Short titles" on, tiles use
the usual abbreviations: GTA, RDR2, CoD, NFS, FF, DE for "The Definitive
Edition" and so on (add your own under `[abbreviations]`, below). Tiles with art show
just the art, since it names the game and the footer has the full title; a tile without
art shows its title and the icon of the launcher it comes from (Heroic, Bottles, or a
gamepad for native games). Titles too long for their place (the selected tile, the footer,
a settings value) scroll after a moment instead of being cut short. While online artwork
is being fetched, the footer says so.
Tile sizes follow the window: posters aim for about 2 rows on screen,
thumbnails for about 3.

## Artwork

In order: Heroic's image cache, Bottles' Library covers, then online lookups
(when "Online artwork" is on) for games missing a poster or a wide cover, or
whose poster is not roughly 2:3:

1. Steam store (no key): search by title, then the store's poster
   (`library_600x900`) and capsule images
2. Wikipedia (no key): the article's infobox image, for games not on Steam

Titles are matched loosely ("GTA" means "Grand Theft Auto", text in brackets
is dropped, trailing words are dropped until something matches). Results and
misses are cached in `~/.cache/couchpick/art/online.json`; misses are
retried after a week. Delete an entry there to look a game up again. Wrong
match? Give the lookup a better name with `art_names` (below).

## Install

Needs Python 3.11+, PySide6 (`python3-pyside6` on Fedora, `pyside6` on Arch,
`python3-pyside6.qtwidgets python3-pyside6.qtmultimedia` on Debian/Ubuntu) and
systemd. Made for KDE Plasma on Wayland; other desktops should work, minus
moving the window between screens.

```sh
git clone https://github.com/VasilKalchev/couchpick.git ~/.local/share/couchpick-src
cd ~/.local/share/couchpick-src
./install.sh     # user unit, .desktop file (window icon), udev rule (asks for sudo)
./uninstall.sh
```

The installed files point at this folder, so keep it where it is (run
`./install.sh` again after moving it).

### Auto-launch

After `./install.sh`, turning on (or plugging in) any gamepad opens the menu,
as long as you are logged in to a graphical session. To check it, or if
nothing happens:

1. `./couchpick.py --force` opens the menu by hand. If the pad does not move
   the cursor, the menu does not see it as a gamepad: go to step 3.
2. Turn the pad off and on, then look at the log:

   ```sh
   journalctl --user -u 'couchpick@*' -b
   ```

   Nothing there means the udev rule did not fire: check that
   `/etc/udev/rules.d/70-couchpick.rules` exists and that the pad creates a
   `/dev/input/js*` device (`ls /dev/input/js*` with the pad on and off).
3. Tell the menu which pad to use. Find its `vendor:product`:

   ```sh
   for j in /sys/class/input/js*; do
     echo "$j: $(cat $j/device/id/vendor):$(cat $j/device/id/product) $(cat $j/device/name)"
   done
   ```

   and put it at the top of `~/.config/couchpick/config.toml`:

   ```toml
   devices = ["2dc8:310a"]
   ```

   Only the pads listed then open the menu. This also helps with receivers that
   stay plugged in while the pad is off and show up as a gamepad then too (the
   8BitDo Ultimate 2C dongle is `2dc8:301c` with the pad off and `2dc8:310a`
   with it on: list only the second).

Without `devices`, any device with gamepad buttons counts; plain HID joysticks
that only have joystick buttons need to be listed.

Customizing:

- Several pads: list them all, `devices = ["2dc8:310a", "045e:0b13"]`. Whichever
  one turns on opens the menu and drives it; a second pad turning on while the
  menu is open does not open another one.
- Some pads only (say, not the one used for a flight sim): list just those.
- Off for a while: Settings, Controller, "Open when a pad turns on". The rule
  still starts the menu, which then exits at once. `./couchpick.py` by hand
  still works.
- Off for good: `sudo rm /etc/udev/rules.d/70-couchpick.rules`.
- Only some times or sessions: the rule starts `couchpick@jsN.service` in your
  systemd user session, so a drop-in can change it, e.g.
  `systemctl --user edit couchpick@.service` with
  `ExecCondition=/bin/sh -c '[ "$XDG_CURRENT_DESKTOP" = KDE ]'`.

## Config

Optional `~/.config/couchpick/config.toml`, for what the settings screen
does not cover:

```toml
# add to the built-in lists
extra_exclude_desktop = ["org.kde.kmines.desktop"]
extra_exclude_bottles = ["SomeInstaller"]
extra_exclude_titles = ["KMahjongg"]

# when the artwork lookup picks the wrong game or the art does not fit: another
# search name, a Wikipedia article ("wikipedia:<title>"), one image URL, or one
# URL per shape (tall = 2:3 poster, wide = 16:9)
[art_names]
"SanAndreas" = "Grand Theft Auto San Andreas"
"The Legend of Zelda: Ocarina of Time" = "wikipedia:The Legend of Zelda: Ocarina of Time (2026 video game)"
"Some Game" = "https://example.org/cover.jpg"
"Other Game" = { tall = "https://example.org/poster.jpg", wide = "https://example.org/16x9.jpg" }

# more tile abbreviations, on top of the built-in ones; "" removes a phrase
[abbreviations]
"Assassin's Creed" = "AC"

```

`devices` (gamepads to use, as `"vendor:product"`, see Auto-launch) must come before any
`[table]` such as `[art_names]` in the file, like every other plain key.

The settings screen writes `~/.config/couchpick/settings.json`, which wins
over `config.toml` for the keys it holds.

## Debug

```sh
./couchpick.py --list          # what it found, and the launch commands
./couchpick.py --force         # show even if a game seems to be running
journalctl --user -u 'couchpick@*'
```

## License

MIT, see `LICENSE`.
