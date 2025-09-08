import os
import sys


def setup_tk_env_windows() -> None:
    """
    Пытается автоматически выставить TCL_LIBRARY/TK_LIBRARY на Windows, если они не заданы,
    используя пути относительно установленного Python (sys.base_prefix / sys.prefix).
    Делать вызов ДО первого создания Tk().
    """
    if os.name != "nt":
        return

    def find_dir(candidates: list[str], marker_files: list[str]) -> str | None:
        for p in candidates:
            try:
                if all(os.path.exists(os.path.join(p, mf)) for mf in marker_files):
                    return p
            except Exception:
                pass
        return None

    base = sys.base_prefix  # базовый Python, а не venv
    pref = sys.prefix  # текущий (может быть venv)

    tcl_candidates = [
        os.path.join(base, "tcl", "tcl8.6"),
        os.path.join(pref, "tcl", "tcl8.6"),
        os.path.join(base, "Lib", "tcl8.6"),
        os.path.join(pref, "Lib", "tcl8.6"),
    ]
    tk_candidates = [
        os.path.join(base, "tcl", "tk8.6"),
        os.path.join(pref, "tcl", "tk8.6"),
        os.path.join(base, "Lib", "tk8.6"),
        os.path.join(pref, "Lib", "tk8.6"),
    ]

    # Ищем init.tcl для Tcl и tk.tcl/init.tcl для Tk
    if "TCL_LIBRARY" not in os.environ:
        tcl_dir = find_dir(tcl_candidates, ["init.tcl"])
        if tcl_dir:
            os.environ["TCL_LIBRARY"] = tcl_dir
    if "TK_LIBRARY" not in os.environ:
        tk_dir = find_dir(tk_candidates, ["tk.tcl"]) or find_dir(tk_candidates, ["init.tcl"])
        if tk_dir:
            os.environ["TK_LIBRARY"] = tk_dir
