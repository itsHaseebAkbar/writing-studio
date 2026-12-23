"""Direct launcher for the standalone Writing Studio, not the H OS app grid."""
import argparse
from pathlib import Path
import tkinter as tk
from tkinter import messagebox

from apps.writing.app import APP
from hos.shell import Context, caption, configure
from hos.theme import BG, MONO, MUTED, SURFACE, WARNING

BASE = Path(__file__).resolve().parent
DEFAULT_WORKSPACE = BASE / 'storage'


def create_window(root, workspace=DEFAULT_WORKSPACE):
    """Create the real Writing Studio window and install its close/save hooks."""
    root.title(APP.title)
    root.configure(bg=BG)
    root.geometry('1150x760')
    root.minsize(780, 540)
    configure(root)
    status_line = caption(root, 'Local workspace', 9, MUTED, SURFACE,
                          family=MONO, anchor='w', padx=18, pady=7)
    status_line.pack(side='bottom', fill='x')

    def status(text, error=False):
        status_line.configure(text=text, fg=WARNING if error else MUTED)

    view = APP.factory(root, Context(Path(workspace).expanduser().resolve() / APP.id,
                                     status, lambda: view.nav('desk')))
    view.pack(fill='both', expand=True)
    view.show_status()

    def close():
        if view.can_close():
            view.on_close()
            root.destroy()

    root.protocol('WM_DELETE_WINDOW', close)
    return view, close


def main(argv=None):
    parser = argparse.ArgumentParser(description=APP.title)
    parser.add_argument('--workspace', type=Path, default=DEFAULT_WORKSPACE,
                        help='storage root, containing the writing-studio directory')
    args = parser.parse_args(argv)
    root = tk.Tk()
    try:
        create_window(root, args.workspace)
    except (OSError, ValueError, tk.TclError) as exc:
        root.withdraw()
        messagebox.showerror(f'{APP.title} startup', str(exc), parent=root)
        root.destroy()
        return 1
    root.mainloop()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
