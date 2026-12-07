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
BuildRequires:  appstream
BuildRequires:  systemd-rpm-macros
# the tests
BuildRequires:  python3-pyside6
BuildRequires:  python3-pyyaml

Requires:       python3 >= 3.11
Requires:       python3-pyside6
# Bottles libraries are YAML
Requires:       python3-pyyaml
Requires:       systemd-udev
# gdbus: moving the window to another screen on KDE
Recommends:     glib2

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
# the COPR repository: installed from a downloaded .rpm, updates still come through Discover
install -Dm644 data/couchpick-copr.repo %{buildroot}%{_sysconfdir}/yum.repos.d/_copr:copr.fedorainfracloud.org:va5yx:couchpick.repo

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
%config(noreplace) %{_sysconfdir}/yum.repos.d/_copr:copr.fedorainfracloud.org:va5yx:couchpick.repo

%changelog
* Mon Dec 07 2026 Vasil Kalchev <VasilKalchev@users.noreply.github.com> - 0.1.1-1
- Demo mode, tests, screenshots, new icon
- Adds the COPR repository, for updates

* Mon Dec 07 2026 Vasil Kalchev <VasilKalchev@users.noreply.github.com> - 0.1.0-1
- First release
