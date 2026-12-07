# Installs Couchpick system-wide; used by the RPM (couchpick.spec) and by hand from a checkout:
#   sudo make install            (into /usr/local; make uninstall takes it out again)
#   make bump VERSION=0.2.0      (sets the version everywhere, adds a release to the metainfo)
#   make check                   (validates the data files, checks the versions agree)
#   make test                    (unit tests, offscreen, on the demo games of couchpick/demo.py)
#   make screenshots             (renders data/screenshots/ from the same games)
#   make demo-art                (rebuilds their posters in data/demo-art/; needs Pillow)

ID          = io.github.vasilkalchev.couchpick
PREFIX     ?= /usr/local
BINDIR     ?= $(PREFIX)/bin
DATADIR    ?= $(PREFIX)/share
UDEVRULESDIR ?= /etc/udev/rules.d
USERUNITDIR  ?= $(PREFIX)/lib/systemd/user
APPDIR      = $(DATADIR)/couchpick
VERSION_NOW = $(shell sed -n 's/^__version__ = "\(.*\)"/\1/p' couchpick/__init__.py)

.PHONY: install uninstall check test screenshots demo-art bump

install:
	install -Dm755 couchpick.py $(DESTDIR)$(APPDIR)/couchpick.py
	install -Dm644 -t $(DESTDIR)$(APPDIR)/couchpick couchpick/*.py
	install -d $(DESTDIR)$(BINDIR)
	ln -sfr $(DESTDIR)$(APPDIR)/couchpick.py $(DESTDIR)$(BINDIR)/couchpick
	install -Dm644 data/$(ID).desktop $(DESTDIR)$(DATADIR)/applications/$(ID).desktop
	install -Dm644 data/$(ID).metainfo.xml $(DESTDIR)$(DATADIR)/metainfo/$(ID).metainfo.xml
	install -Dm644 data/$(ID).svg $(DESTDIR)$(DATADIR)/icons/hicolor/scalable/apps/$(ID).svg
	install -Dm644 data/70-couchpick.rules $(DESTDIR)$(UDEVRULESDIR)/70-couchpick.rules
	install -d $(DESTDIR)$(USERUNITDIR)
	sed 's|/usr/bin/couchpick|$(BINDIR)/couchpick|' data/couchpick@.service > $(DESTDIR)$(USERUNITDIR)/couchpick@.service

uninstall:
	rm -rf $(DESTDIR)$(APPDIR)
	rm -f $(DESTDIR)$(BINDIR)/couchpick $(DESTDIR)$(DATADIR)/applications/$(ID).desktop \
	      $(DESTDIR)$(DATADIR)/metainfo/$(ID).metainfo.xml $(DESTDIR)$(DATADIR)/icons/hicolor/scalable/apps/$(ID).svg \
	      $(DESTDIR)$(UDEVRULESDIR)/70-couchpick.rules $(DESTDIR)$(USERUNITDIR)/couchpick@.service

check:
	desktop-file-validate data/$(ID).desktop
	appstreamcli validate --no-net data/$(ID).metainfo.xml
	@grep -q '^Version: *$(VERSION_NOW)$$' couchpick.spec || { echo "couchpick.spec: Version is not $(VERSION_NOW)"; exit 1; }
	@grep -q '<release version="$(VERSION_NOW)"' data/$(ID).metainfo.xml || { echo "metainfo: no release $(VERSION_NOW)"; exit 1; }
	@head -1 debian/changelog | grep -q '($(VERSION_NOW)-' || { echo "debian/changelog: not $(VERSION_NOW)"; exit 1; }
	@grep -q '^Version: $(VERSION_NOW)$$' packaging/obs/couchpick.dsc || { echo "couchpick.dsc: Version is not $(VERSION_NOW)"; exit 1; }
	@grep -q '^pkgver=$(VERSION_NOW)$$' packaging/arch/PKGBUILD || { echo "PKGBUILD: pkgver is not $(VERSION_NOW)"; exit 1; }
	@echo "version $(VERSION_NOW) everywhere"

test:
	QT_QPA_PLATFORM=offscreen python3 -m unittest discover -s tests -t .

screenshots:
	python3 tools/screenshots.py

demo-art:
	python3 tools/demo_art.py

bump:
	@test -n "$(VERSION)" || { echo "usage: make bump VERSION=x.y.z"; exit 1; }
	sed -i 's/^__version__ = .*/__version__ = "$(VERSION)"/' couchpick/__init__.py
	sed -i 's/^Version: .*/Version:        $(VERSION)/; s/^Release: .*/Release:        1%{?dist}/' couchpick.spec
	sed -i 's|  <releases>|  <releases>\n    <release version="$(VERSION)" date="$(shell date +%F)"/>|' data/$(ID).metainfo.xml
	sed -i 's/^Version: .*/Version: $(VERSION)/' packaging/obs/couchpick.dsc
	sed -i 's/^pkgver=.*/pkgver=$(VERSION)/; s/^pkgrel=.*/pkgrel=1/' packaging/arch/PKGBUILD
	{ printf 'couchpick ($(VERSION)-1) unstable; urgency=medium\n\n  * New release: see the metainfo or the GitHub release.\n\n -- %s  %s\n\n' \
	  "$$(sed -n 's/^Maintainer: //p' debian/control)" "$$(date -R)"; cat debian/changelog; } > debian/changelog.new
	mv debian/changelog.new debian/changelog
	@echo "now: describe the release in data/$(ID).metainfo.xml, commit, tag v$(VERSION), push the tag"
