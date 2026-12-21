"""Start Network LABS 2: python -m netlabs [project.netlab]"""

from __future__ import annotations

import sys

NO_TK = ('Network LABS a besoin de Tk, l’interface graphique de Python.\n'
         'Sous Ubuntu ou Debian : sudo apt install python3-tk')


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    try:
        import tkinter as tk
    except ImportError:
        print(NO_TK, file=sys.stderr)
        return 1
    from .ui.theme import make_dpi_aware
    make_dpi_aware()
    try:
        root = tk.Tk(className='NetworkLABS')
    except tk.TclError as error:  # no screen to draw on
        print(f'Network LABS : {error}', file=sys.stderr)
        return 1
    from .ui.app import App
    from .ui.crash import watch
    watch(root)
    app = App(root)
    width, height = app.look.px(1280), app.look.px(800)
    screen_width, screen_height = root.winfo_screenwidth(), root.winfo_screenheight()
    root.geometry(f'{min(width, screen_width - 40)}x{min(height, screen_height - 80)}+20+20')
    if argv:
        root.after_idle(app.open, argv[0])
    root.mainloop()
    return 0


if __name__ == '__main__':
    sys.exit(main())
