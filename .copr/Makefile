# COPR "make srpm" build: builds the source RPM from this checkout.
# COPR calls: make -f .copr/Makefile srpm outdir=<dir> spec=<spec>
TOP := $(shell git rev-parse --show-toplevel)
VERSION := $(shell sed -n 's/^__version__ = "\(.*\)"/\1/p' $(TOP)/couchpick/__init__.py)

srpm:
	dnf -y install git rpm-build
	cd $(TOP) && git archive --prefix=couchpick-$(VERSION)/ -o $(outdir)/couchpick-$(VERSION).tar.gz HEAD
	rpmbuild -bs --define "_sourcedir $(outdir)" --define "_srcrpmdir $(outdir)" $(TOP)/couchpick.spec
