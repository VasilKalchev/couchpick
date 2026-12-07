# One spec for every distribution it is built for (the openSUSE Build Service: Fedora and openSUSE
# Tumbleweed; Bazzite and other Fedora Atomic systems use the Fedora one).
# Dependencies by what they provide (python3dist(), udev), so the names fit them all.
%{!?_metainfodir: %global _metainfodir %{_datadir}/metainfo}
%{!?_udevrulesdir: %global _udevrulesdir %{_prefix}/lib/udev/rules.d}
%{!?_userunitdir: %global _userunitdir %{_prefix}/lib/systemd/user}
# the package repository on the openSUSE Build Service, added by the package (see %%install)
%if 0%{?suse_version}
%global obs_repo openSUSE_Tumbleweed
%global repofile %{_sysconfdir}/zypp/repos.d/couchpick.repo
%else
%global obs_repo Fedora_$releasever
%global repofile %{_sysconfdir}/yum.repos.d/couchpick.repo
%endif

Name:           couchpick
Version:        0.1.1
Release:        1%{?dist}
Summary:        Game picker that opens when you turn your gamepad on

License:        MIT
URL:            https://github.com/VasilKalchev/couchpick
Source0:        %{url}/archive/v%{version}/%{name}-%{version}.tar.gz

BuildArch:      noarch
BuildRequires:  make
BuildRequires:  desktop-file-utils
%if 0%{?suse_version}
BuildRequires:  AppStream
%else
BuildRequires:  appstream
%endif
BuildRequires:  systemd-rpm-macros
# the tests
BuildRequires:  python3 >= 3.11
BuildRequires:  python3dist(pyside6)
BuildRequires:  python3dist(pyyaml)

Requires:       python3 >= 3.11
Requires:       python3dist(pyside6)
# Bottles libraries are YAML
Requires:       python3dist(pyyaml)
Requires:       udev
# gdbus: moving the window to another screen on KDE
%if 0%{?suse_version}
Recommends:     glib2-tools
%else
Recommends:     /usr/bin/gdbus
%endif

%description
Turn the gamepad on and a fullscreen menu of every installed game appears:
native games, Bottles programs and Heroic (Epic) games in one list. Pick one
with the pad, it launches, and the menu gets out of the way. Nothing runs in
the background while the pad is off.

%prep
%autosetup

%build

%install
%make_install PREFIX=%{_prefix} UDEVRULESDIR=%{_udevrulesdir} USERUNITDIR=%{_userunitdir}
# the package repository: installed from a downloaded .rpm, updates still come through Discover
sed 's|@REPO@|%{obs_repo}|g' data/couchpick.repo > repo
install -Dm644 repo %{buildroot}%{repofile}

%check
make check test

%files
%license LICENSE
%doc README.md
%{_bindir}/couchpick
%{_datadir}/couchpick/
%{_datadir}/applications/io.github.vasilkalchev.couchpick.desktop
%{_metainfodir}/io.github.vasilkalchev.couchpick.metainfo.xml
%{_datadir}/icons/hicolor/scalable/apps/io.github.vasilkalchev.couchpick.svg
%{_udevrulesdir}/70-couchpick.rules
%{_userunitdir}/couchpick@.service
%config(noreplace) %{repofile}

%changelog
* Mon Dec 07 2026 Vasil Kalchev <VasilKalchev@users.noreply.github.com> - 0.1.1-1
- Demo mode, tests, screenshots, new icon
- Adds the COPR repository, for updates

* Mon Dec 07 2026 Vasil Kalchev <VasilKalchev@users.noreply.github.com> - 0.1.0-1
- First release
