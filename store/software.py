#!/usr/bin/python3
"""Tuxphone's Flatpak-only edition of VibeOS Software."""
import ctypes
import os
import re
import subprocess
import threading

COLUMNS = '--columns=application,branch,origin,name,description'
REF = re.compile(r'[A-Za-z_][A-Za-z0-9_-]*(?:\.[A-Za-z0-9_-]+){2,}//[A-Za-z0-9][A-Za-z0-9_.-]*')


def command(action, ref=''):
    if action == 'installed':
        return ['flatpak', 'list', '--user', '--app', COLUMNS]
    if action in ('catalog', 'updates'):
        flags = ['--updates'] if action == 'updates' else []
        return ['flatpak', 'remote-ls', '--user', '--app', COLUMNS, *flags, 'flathub']
    if action not in ('install', 'update', 'uninstall') or not REF.fullmatch(ref):
        raise ValueError('Ungültige App oder Aktion')
    source = ['flathub'] if action == 'install' else []
    return ['flatpak', action, '--user', '--app', '--noninteractive', '-y', *source, ref]


def run(action, ref=''):
    result = subprocess.run(command(action, ref), capture_output=True, text=True,
                            timeout=1800, stdin=subprocess.DEVNULL)
    if result.returncode:
        raise RuntimeError((result.stderr or result.stdout).strip()[-450:] or 'Flatpak-Fehler')
    return result.stdout


def parse(output):
    items = {}
    for line in output.splitlines():
        fields = line.split('\t')
        if len(fields) < 3:
            continue
        ident, branch, origin, name, desc = (fields + ['', ''])[:5]
        ref = ident + '//' + branch
        if REF.fullmatch(ref) and origin == 'flathub':
            items[ref] = (name or ident, desc)
    return items


def main():
    import gi
    gi.require_version('Gtk', '4.0')
    from gi.repository import Gtk, GLib, Gio, Pango

    class Store(Gtk.Application):
        def do_activate(self):
            if self.get_active_window():
                self.get_active_window().present()
                return
            self.lib = ctypes.CDLL('libvibeos-1.so.0')
            self.lib.vibeos_init()
            from pathlib import Path
            self.lib.vibeos_css_load_string.restype = ctypes.c_void_p
            self.lib.vibeos_css_load_string(Path("/usr/share/tuxphone/software.css").read_bytes(), 601)
            self.win = Gtk.ApplicationWindow(application=self, title='TuxOS Store',
                                             default_width=380, default_height=720)
            self.win.add_css_class('vibeos')
            self.win.add_css_class('sw-window')
            self.win.connect('close-request', self.close_request)
            self.busy = False
            self.mode = 'catalog'
            self.items = {}
            self.installed = {}
            self.limit = 35
            base = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
            for edge in ('top', 'bottom', 'start', 'end'):
                getattr(base, 'set_margin_' + edge)(12)
            self.win.set_child(base)
            self.search = Gtk.SearchEntry(placeholder_text='Flathub durchsuchen')
            self.search.connect('search-changed', self.filter_changed)
            base.append(self.search)
            bar = Gtk.Box(homogeneous=True, spacing=3)
            for text, mode in [('Entdecken','catalog'), ('Installiert','installed'), ('Updates','updates')]:
                btn = Gtk.Button(label=text)
                btn.connect('clicked', lambda _, m=mode: self.load(m))
                bar.append(btn)
            base.append(bar)
            self.status = Gtk.Label(wrap=True, xalign=0, max_width_chars=35)
            self.status.add_css_class('sw-caption')
            base.append(self.status)
            self.scroll = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
            base.append(self.scroll)
            self.win.present()
            self.load('catalog')

        def close_request(self, window):
            if self.busy:
                window.set_visible(False)
            return self.busy

        def filter_changed(self, *_):
            self.limit = 35
            if not self.busy:
                self.render()

        def load(self, mode, action=None, ref=''):
            if self.busy:
                return
            self.busy = True
            self.mode = mode
            self.win.get_child().set_sensitive(False)
            self.status.set_text('Flatpak arbeitet …' if action else 'Apps werden geladen …')

            def worker():
                try:
                    if action:
                        run(action, ref)
                    installed = parse(run('installed'))
                    items = installed if mode == 'installed' else parse(run(mode))
                    if mode == 'updates':
                        items = {k:v for k,v in items.items() if k in installed}
                    GLib.idle_add(self.done, installed, items, '')
                except Exception as err:
                    GLib.idle_add(self.done, {}, {}, str(err))
            threading.Thread(target=worker, daemon=True).start()

        def done(self, installed, items, error):
            self.busy = False
            self.win.get_child().set_sensitive(True)
            self.items, self.installed = items, installed
            self.limit = 35
            self.render()
            if error:
                self.status.set_text(error + '\nZum Wiederholen den Reiter antippen.')
            if not self.win.get_visible():
                self.quit()
            return False

        def render(self):
            query = self.search.get_text().casefold().strip()
            rows = [(name, ref, desc) for ref,(name,desc) in self.items.items()
                    if query in (name+' '+ref+' '+desc).casefold()]
            rows.sort(key=lambda item: item[0].casefold())
            self.status.set_text(f'Flathub · Persönlich · {len(rows)} Apps')
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            for name, ref, desc in rows[:self.limit]:
                label = Gtk.Label(label=name, xalign=0, ellipsize=Pango.EllipsizeMode.END,
                                  max_width_chars=20, hexpand=True)
                label.add_css_class('sw-body-text')
                row = Gtk.Box(spacing=4)
                row.append(label)
                action = ('update' if self.mode == 'updates' else
                          'uninstall' if ref in self.installed else 'install')
                title = {'install':'Installieren','uninstall':'Entfernen','update':'Aktualisieren'}[action]
                btn = Gtk.Button(label=title)
                for style in ('sw-button','small','tonal'):
                    btn.add_css_class(style)
                btn.connect('clicked', self.confirm, title, action, ref, name, desc)
                row.append(btn)
                box.append(row)
                detail = Gtk.Label(label=desc or ref, xalign=0, wrap=True, lines=2,
                                   ellipsize=Pango.EllipsizeMode.END, max_width_chars=32)
                detail.add_css_class('sw-caption')
                box.append(detail)
                box.append(Gtk.Separator())
            if len(rows) > self.limit:
                more = Gtk.Button(label='Weitere Apps')
                more.connect('clicked', self.more)
                box.append(more)
            self.scroll.set_child(box)

        def more(self, *_):
            self.limit += 35
            self.render()

        def confirm(self, button, title, action, ref, name, desc):
            dialog = Gtk.AlertDialog(message=f'{name} · {title}?',
                                     detail=f'{ref}\nFlathub · Nur für dich\n\n{desc}',
                                     buttons=['Abbrechen',title], cancel_button=0, default_button=0)
            def respond(obj, result):
                if obj.choose_finish(result) == 1:
                    self.load(self.mode, action, ref)
            dialog.choose(self.win, None, respond)

    Store(application_id='org.tuxphone.Store').run(None)


if __name__ == '__main__':
    if os.getuid() == 0:
        raise SystemExit('Nur als Benutzer starten')
    main()
