# COPR "make srpm" build: builds the source RPM from this checkout.
# COPR calls: make -f .copr/Makefile srpm outdir=<dir> spec=<spec>
# the checkout, found from this file (git is not installed yet when make reads it)
TOP := $(abspath $(dir $(lastword $(MAKEFILE_LIST)))/..)
VERSION := $(shell sed -n 's/^__version__ = "\(.*\)"/\1/p' $(TOP)/couchpick/__init__.py)

srpm:
	dnf -y install git rpm-build
	cd $(TOP) && git archive --prefix=couchpick-$(VERSION)/ -o $(outdir)/couchpick-$(VERSION).tar.gz HEAD
	rpmbuild -bs --define "_sourcedir $(outdir)" --define "_srcrpmdir $(outdir)" $(TOP)/couchpick.spec
