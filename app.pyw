"""Writing Studio standalone desktop entry point."""
import argparse
from contextlib import closing
import os
from pathlib import Path
import sys
from tempfile import TemporaryFile
import tkinter as tk
from tkinter import messagebox

from writing_studio.editor import Studio
from writing_studio.icons import bitmap
from writing_studio.store import Store, draft
from writing_studio.ui import Context, caption, configure
from writing_studio.theme import ACCENT, BG, MONO, MUTED, SURFACE, WARNING, load_fonts

TITLE = 'Writing Studio'
APP_ID = 'writing-studio'
FROZEN = getattr(sys, 'frozen', False)
BASE = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parent
DEFAULT_WORKSPACE = BASE / ('Writing Studio Data' if FROZEN else 'storage')


def default_workspace():
    """Keep EXE data next to the executable where possible, never in its extraction directory."""
    if not FROZEN:
        return DEFAULT_WORKSPACE
    try:
        library = DEFAULT_WORKSPACE / APP_ID
        library.mkdir(parents=True, exist_ok=True)
        with TemporaryFile(dir=library):
            pass
        return DEFAULT_WORKSPACE
    except OSError:
        local = Path(os.environ.get('LOCALAPPDATA') or (Path.home() / 'AppData' / 'Local'))
        return local / TITLE


def create_window(root, workspace=None):
    """Create the actual Writing Studio window, with real save and close hooks."""
    workspace = default_workspace() if workspace is None else workspace
    root.title(TITLE)
    root.configure(bg=BG)
    root.geometry('1150x760')
    root.minsize(780, 540)
    configure(root)
    root.iconphoto(True, bitmap(root, 'writing', 48, ACCENT), bitmap(root, 'writing', 24, ACCENT))
    status_line = caption(root, 'Local workspace', 9, MUTED, SURFACE,
                          family=MONO, anchor='w', padx=18, pady=7)
    status_line.pack(side='bottom', fill='x')

    def status(text, error=False):
        status_line.configure(text=text, fg=WARNING if error else MUTED)

    view = Studio(root, Context(Path(workspace).expanduser().resolve() / APP_ID, status))
    view.pack(fill='both', expand=True)
    view.show_status()

    def close():
        if view.can_close():
            view.on_close()
            root.destroy()

    root.protocol('WM_DELETE_WINDOW', close)
    return view, close


def smoke_test(workspace):
    """Real GUI startup and synthetic save/reopen, only in a new or empty workspace."""
    workspace = Path(workspace).expanduser().resolve()
    if workspace.exists() and (not workspace.is_dir() or any(workspace.iterdir())):
        return 2
    workspace.mkdir(parents=True, exist_ok=True)
    root = None
    view = None
    errors = []
    try:
        if os.name == 'nt' and not load_fonts():
            raise RuntimeError('Bundled fonts could not be loaded.')
        root = tk.Tk()
        root.report_callback_exception = lambda *err: errors.append(err[1])
        view, close = create_window(root, workspace)
        root.update_idletasks()
        if root.title() != TITLE or view.route[0] != 'desk':
            raise RuntimeError('Unexpected startup view.')
        if view.data['series'] or view.data['documents']:
            raise RuntimeError('Smoke workspace was not empty.')
        fixture = draft('Smoke-test fixture', body='Synthetic writing fixture.')
        view.data['documents'].append(fixture)
        view.change(fixture)
        if not view.save():
            raise RuntimeError(view.problem)
        root.after(200, root.quit)
        root.mainloop()
        if errors:
            raise RuntimeError(str(errors[0]))
        close()
        root = view = None
        with closing(Store(workspace / APP_ID)) as restored:
            docs = restored.load()['documents']
            if len(docs) != 1 or docs[0]['body'] != fixture['body']:
                raise RuntimeError('Smoke save/reopen failed.')
        return 0
    except Exception as exc:
        (workspace / 'smoke-error.txt').write_text(str(exc), encoding='utf-8')
        return 1
    finally:
        if view is not None:
            view.on_close()
        if root is not None:
            root.destroy()


def main(argv=None):
    parser = argparse.ArgumentParser(description=TITLE)
    parser.add_argument('--workspace', type=Path,
                        help='storage root, containing the writing-studio directory')
    parser.add_argument('--smoke-test', action='store_true',
                        help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.smoke_test:
        # Never use the user's real default workspace during a build test.
        if args.workspace is None:
            parser.error('--smoke-test requires a fresh --workspace')
        return smoke_test(args.workspace)
    root = tk.Tk()
    try:
        create_window(root, args.workspace)
    except (OSError, ValueError, tk.TclError) as exc:
        root.withdraw()
        messagebox.showerror(f'{TITLE} startup', str(exc), parent=root)
        root.destroy()
        return 1
    root.mainloop()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
