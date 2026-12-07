# Couchpick

Fullscreen game picker that pops up when you turn your gamepad on.
Lists native `.desktop` games, Bottles programs and Heroic (Epic) games, launches
the one you pick and exits.

## Install

Every package adds Couchpick's repository on the
[openSUSE Build Service](https://build.opensuse.org/package/show/home:va5yx/couchpick), so updates
then come with system updates, through Discover like any other app.

### Fedora

Download the `.rpm` from the
[latest release](https://github.com/VasilKalchev/couchpick/releases/latest) and open it: Discover
installs it. Or from a terminal:

```sh
curl -fsSL https://raw.githubusercontent.com/VasilKalchev/couchpick/main/data/couchpick.repo \
  | sed 's/@REPO@/Fedora_$releasever/g' | sudo tee /etc/yum.repos.d/couchpick.repo
sudo dnf install couchpick
```

### Bazzite, Aurora, Kinoite (Fedora Atomic)

These install system packages by layering them onto the image, then rebooting. Add the repository
as above, then:

```sh
curl -fsSL https://raw.githubusercontent.com/VasilKalchev/couchpick/main/data/couchpick.repo \
  | sed 's/@REPO@/Fedora_$releasever/g' | sudo tee /etc/yum.repos.d/couchpick.repo
rpm-ostree install couchpick
systemctl reboot
```

Updates come with the system's own (`rpm-ostree upgrade`, or Bazzite's automatic updates). Layer
it from the repository rather than the downloaded `.rpm`: a layered local file never updates.

### openSUSE Tumbleweed

```sh
curl -fsSL https://raw.githubusercontent.com/VasilKalchev/couchpick/main/data/couchpick.repo \
  | sed 's/@REPO@/openSUSE_Tumbleweed/g' | sudo tee /etc/zypp/repos.d/couchpick.repo
sudo zypper --gpg-auto-import-keys install couchpick
```

### Debian 13, Ubuntu 26.04 (Kubuntu, KDE neon)

Download the `.deb` from the
[latest release](https://github.com/VasilKalchev/couchpick/releases/latest) and open it, or:

```sh
sudo apt install ./couchpick_*_all.deb
```

Older releases (Ubuntu 24.04, Debian 12) have no PySide6 package, so Couchpick can't be installed
there as a package.

### Arch, CachyOS, EndeavourOS, Manjaro

From the [AUR](https://aur.archlinux.org/packages/couchpick), with an AUR helper:

```sh
yay -S couchpick
```

### Other distributions

Install Python 3.11+, PySide6 (with QtSvg and QtMultimedia) and PyYAML, then:

```sh
git clone https://github.com/VasilKalchev/couchpick.git
cd couchpick
sudo make install      # into /usr/local; sudo make uninstall takes it out
sudo udevadm control --reload
```

Made for KDE Plasma on Wayland. Other desktops should work, except moving the
window between screens.

### Auto-launch

Nothing to set up: once installed, turning on (or plugging in) a gamepad opens
the menu, as long as you are logged in to a desktop. Couchpick is also in the
app menu, to open by hand.

Turn it off in Settings, Controller, "Open when a pad turns on".

Only if the wrong device opens the menu (or the right one does not), tell it
which pads to use, at the top of `~/.config/couchpick/config.toml`:

```toml
devices = ["2dc8:310a", "045e:0b13"]   # vendor:product, as many as you like
```

`couchpick --pads` lists what is connected. Without `devices` any gamepad
counts. Lists help with:

- a pad that is not taken for a gamepad (some generic ones only have joystick
  buttons)
- receivers that look like a gamepad even with the pad off (the 8BitDo Ultimate
  2C dongle is `2dc8:301c` with the pad off and `2dc8:310a` with it on: list
  only the second)
- pads that should not open the menu: list only the others

## How it works

- `data/70-couchpick.rules`: udev rule, installed by the package. When a joystick device (`/dev/input/jsN`)
  appears, it asks the systemd user manager to start `couchpick@jsN.service`.
  Nothing runs while you are not using the gamepad.
- `couchpick` (`couchpick.py`):
  1. exits unless that device is a gamepad (keyboard and mouse receivers often
     add a joystick device too), or another menu is already open
  2. scans for games (about 0.3 s, no Qt loaded yet)
  3. exits if a game is already running (`wineserver`, a Steam game, a native
     game binary or its flatpak), so a pad that reconnects mid-game does nothing
  4. otherwise shows the menu, reading `/dev/input/jsN` directly (event driven,
     no polling)
  5. launches the game in its own transient systemd unit and exits
- Started by udev, the menu closes when the gamepad goes to sleep. Started by
  hand (from the app menu, or `couchpick`), it keeps running and picks the gamepad up whenever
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

`devices` (see Auto-launch) must come before any
`[table]` such as `[art_names]` in the file, like every other plain key.

The settings screen writes `~/.config/couchpick/settings.json`, which wins
over `config.toml` for the keys it holds.

## Demo, tests, screenshots

`couchpick --demo` shows a list of open-source games (`couchpick/demo.py`)
instead of yours, with its own settings and play history, so nothing real is
touched. `make test` runs the tests on the same games, and `make screenshots`
renders `data/screenshots/` from them.

Their posters (`data/demo-art/`, rebuilt by `make demo-art`) are made from each
game's own artwork and logo, and are under those games' licenses, not MIT: see
`data/demo-art/CREDITS.md`. The same goes for the screenshots. They are not in
the package, so an installed `couchpick --demo` shows icons instead.

## Debug

```sh
couchpick --version
couchpick --pads                 # joystick devices, and which count as gamepads
couchpick --list                 # what it found, and the launch commands
couchpick --force                # show even if a game seems to be running
journalctl --user -u 'couchpick@*' -b
```

From a checkout, `./couchpick.py` runs the code in place (with `--force`
while an installed copy is not around to auto-launch).

## Releasing

```sh
make bump VERSION=0.2.0   # every version: __init__.py, the spec, debian/, the dsc, the PKGBUILD, the metainfo
# describe the release in data/io.github.vasilkalchev.couchpick.metainfo.xml
make check
git commit -am "Release 0.2.0" && git tag -a v0.2.0 -m 0.2.0 && git push --follow-tags
```

The tag's workflow attaches the `.rpm` and `.deb` to the GitHub release and starts the openSUSE
Build Service (`packaging/obs/`), which builds every distribution's repository. The AUR package
(`packaging/arch/PKGBUILD`) is pushed to the AUR by hand.

## License

MIT, see `LICENSE`.
