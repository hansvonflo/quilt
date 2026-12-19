"""Windows-friendly first run. Configure only the folder the user chooses."""
from pathlib import Path


def _defaults(root: Path) -> dict:
    from . import settings
    from .core import is_doc, pages
    from .setup import previous_setup

    config = settings.load(root)
    if not settings.configured(root):
        config["storage"] = "classic" if any(is_doc(p["path"]) for p in pages(root)) else "local"
        previous = previous_setup(root)
        # Keep earlier agent guidance. Otherwise match the English library, CLI and Quick setup.
        config["language"] = next(iter(previous.values()), "en")
        config["agents"] = list(previous)
    if not config["agents"]:
        config["agents"] = ["codex"]
    return config


def _style_settings(dialog):
    from tkinter import ttk

    # The Windows ttk themes draw several controls in system colours.
    style = ttk.Style(dialog)
    style.theme_use("clam")
    panel, hover, line, text = "#101010", "#191919", "#383838", "#d0d0d0"
    dialog.configure(background="black")
    style.configure(".", background="black", foreground=text, bordercolor=line,
                    lightcolor="black", darkcolor="black", focuscolor="white",
                    selectbackground=line, selectforeground="white")
    style.map(".", background=[("disabled", "black"), ("active", hover)],
              foreground=[("disabled", "#808080")], selectbackground=[("!focus", line)])
    style.configure("TNotebook.Tab", padding=(12, 7))
    style.map("TNotebook.Tab", background=[("selected", panel), ("active", hover), ("", "black")],
              foreground=[("selected", "white")], lightcolor=[("", "black")], padding=[("selected", (12, 7))])
    style.configure("TCheckbutton", indicatorbackground=panel, indicatorforeground="white",
                    upperbordercolor="#808080", lowerbordercolor="#808080")
    style.map("TCheckbutton", indicatorbackground=[("disabled", "black"), ("active", line)],
              indicatorforeground=[("disabled", "#808080")])
    style.configure("TCombobox", background=panel, arrowcolor=text, padding=5, lightcolor=panel)
    style.map("TCombobox", fieldbackground=[("readonly", panel)], background=[("active", hover)],
              bordercolor=[("focus", "white")])
    for key, value in (("background", panel), ("foreground", text),
                       ("selectBackground", line), ("selectForeground", "white")):
        dialog.option_add("*TCombobox*Listbox." + key, value)
    style.configure("TButton", background=panel, relief="flat", padding=(12, 6))
    style.map("TButton", background=[("pressed", line), ("active", hover)],
              lightcolor=[("", panel)], darkcolor=[("", panel)])
    style.configure("Primary.TButton", background="white", foreground="black",
                    bordercolor="white", focuscolor="black")
    style.map("Primary.TButton", background=[("pressed", "#bbbbbb"), ("active", "#e0e0e0")],
              lightcolor=[("", "white")], darkcolor=[("", "white")])


def _choose_settings(app, root: Path, config: dict) -> dict | None:
    """Keep local paths, private rules and the configuration transaction out of HTTP."""
    import tkinter as tk
    from tkinter import ttk
    from .settings import ACTIONS

    dialog = tk.Toplevel(app)
    dialog.withdraw()
    _style_settings(dialog)
    dialog.attributes("-topmost", True)
    dialog.resizable(True, False)
    body = ttk.Frame(dialog, padding=18)
    body.pack(fill="both", expand=True)
    ttk.Label(body, text=str(root), wraplength=480).pack(anchor="w", pady=(0, 12))
    tabs = ttk.Notebook(body)
    tabs.pack(fill="both", expand=True)
    basic, sources, access = [ttk.Frame(tabs, padding=14) for _ in range(3)]
    for tab in (basic, sources, access):
        tabs.add(tab)
        tab.columnconfigure(1, weight=1)
    labels = []

    def localized(widget, german, english):
        labels.append((widget, german, english))
        return widget

    def choice(i, title, labels, selected):
        localized(ttk.Label(basic), *title).grid(row=i, column=0, sticky="w", padx=(0, 18), pady=8)
        box = ttk.Combobox(basic, values=labels, width=34, state="readonly")
        box.current(selected)
        box.grid(row=i, column=1, sticky="ew", pady=8)
        return box

    storage = choice(0, ("Speicher", "Storage"), ("Local · .quilt/wiki/", "Classic · docs/"),
                     int(config["storage"] == "classic"))
    language = choice(1, ("Projektsprache", "Project language"), ("Deutsch", "English"),
                      int(config["language"] == "en"))
    clients = [("codex",), ("claude",), ("codex", "claude")]
    agent = choice(2, ("Agenten", "Clients"), ("Codex", "Claude Code", "Codex + Claude Code"),
                   next(i for i, pair in enumerate(clients) if set(pair) == set(config["agents"])))
    localized(ttk.Label(basic, wraplength=435, justify="left"),
              "Local hält Seiten privat. Classic nutzt Markdown für Git. Beim Wechsel bleiben beide "
              "Wikis getrennt erhalten. Die Auswahl ersetzt bisherige Quilt-Anbindungen. Eigene Regeln bleiben.",
              "Local keeps pages private. Classic uses Markdown for Git. Switching preserves both wiki trees "
              "separately. The selected clients replace prior Quilt integrations. Custom rules are preserved."
              ).grid(row=3, columnspan=2, sticky="w", pady=(15, 0))
    localized(ttk.Label(sources, wraplength=440),
              "Ein Eintrag pro Zeile. Pfade ab Projektordner. Ohne Auswahl erfasst Quilt alle zulässigen Quellen.",
              "One entry per line. Use project-relative paths. Empty source lists include all permitted sources."
              ).grid(row=0, columnspan=2, sticky="w", pady=(0, 8))
    fields = {}
    for i, (name, de, en) in enumerate((
            ("include", "Quellen", "Include"), ("exclude", "Ausschlüsse", "Exclude"),
            ("guide", "Markdown-Anleitungen", "Markdown guides"), ("rules", "Private Regeln", "Private rules")), 1):
        localized(ttk.Label(sources), de, en).grid(row=i, column=0, sticky="nw", padx=(0, 12), pady=6)
        field = tk.Text(sources, height=2, width=36, wrap="none", font="TkTextFont", undo=True,
                        background="#101010", foreground="#d0d0d0", insertbackground="white",
                        selectbackground="#383838", selectforeground="white", borderwidth=0,
                        highlightbackground="#383838", highlightcolor="white", highlightthickness=1,
                        padx=6, pady=4)
        field.insert("1.0", "\n".join(config[name]))
        field.grid(row=i, column=1, sticky="ew", pady=4)
        fields[name] = field
    flags = {action: tk.BooleanVar(master=dialog, value=action in config["allow"]) for action in ACTIONS}
    checks = {}

    def toggle():
        for action in ACTIONS[1:]:
            checks[action].state(["!disabled"] if flags["read"].get() else ["disabled"])

    localized(ttk.Label(access, wraplength=440),
              "Diese Rechte gelten nur für MCP in diesem Projekt. Ohne Lesezugriff ist MCP aus.",
              "Permissions apply only to MCP in this project. Disabling read access turns MCP off."
              ).grid(row=0, columnspan=2, sticky="w", pady=(0, 12))
    for i, (action, de, en) in enumerate((
            ("read", "Lesen, Suche und Status", "Read, search and status"),
            ("edit", "Entwürfe und Speichern", "Drafts and publishing"),
            ("review", "Prüfnachweise", "Review evidence"),
            ("jobs", "Aufträge und Übergaben", "Assignments and handoffs"),
            ("theme", "Darstellung", "Appearance"), ("assets", "Medien", "Media")), 1):
        box = ttk.Checkbutton(access, variable=flags[action], command=toggle)
        localized(box, de, en).grid(row=i, column=0, sticky="w", pady=3)
        checks[action] = box
    toggle()
    result = None

    def accept():
        nonlocal result
        result = dict(local=storage.current() == 0, language=("de", "en")[language.current()],
                      agents=clients[agent.current()])
        for key, field in fields.items():
            lines = [s.strip() for s in field.get("1.0", "end").splitlines() if s.strip()]
            if lines != config[key]:
                result[key] = lines
        result["allow"] = [action for action in ACTIONS if flags["read"].get() and flags[action].get()]
        dialog.destroy()

    footer = ttk.Frame(body)
    footer.pack(fill="x", pady=(16, 0))
    localized(ttk.Button(footer, command=accept, style="Primary.TButton"), "Vorschau", "Preview").pack(side="right")
    localized(ttk.Button(footer, command=dialog.destroy), "Abbrechen", "Cancel").pack(side="right", padx=8)

    def translate(event=None):
        de = language.current() == 0
        dialog.title("Quilt · Einrichtung" if de else "Quilt · Setup")
        tabs.tab(basic, text="Projekt" if de else "Project")
        tabs.tab(sources, text="Quellen und Regeln" if de else "Sources and rules")
        tabs.tab(access, text="MCP")
        for widget, german, english in labels:
            widget.configure(text=german if de else english)

    language.bind("<<ComboboxSelected>>", translate)
    translate()
    dialog.bind("<Escape>", lambda event: dialog.destroy())
    dialog.update_idletasks()
    x = max(0, (dialog.winfo_screenwidth() - dialog.winfo_reqwidth()) // 2)
    y = max(0, (dialog.winfo_screenheight() - dialog.winfo_reqheight()) // 2)
    dialog.geometry(f"+{x}+{y}")
    dialog.deiconify()
    dialog.grab_set()
    storage.focus_set()
    app.wait_window(dialog)
    return result


def choose_project(*, quick=False) -> Path | None:
    try:
        import tkinter as tk
        from tkinter import filedialog, messagebox
    except ImportError as exc:
        raise ValueError("No folder picker available. Use quilt init --local and quilt open.") from exc

    from .local import search
    from .setup import configure, SetupReport

    app = tk.Tk()
    app.withdraw()
    app.attributes("-topmost", True)
    try:
        folder = filedialog.askdirectory(parent=app, title="Quilt · Choose project folder",
                                        mustexist=True)
        if not folder:
            return None
        try:
            if quick:
                from .session import approve, local_folder
                root = local_folder(Path(folder))
                if not messagebox.askokcancel("Watch this folder?",
                        f"{root}\n\nQuilt will look for changes in source files while the project is open. "
                        "Pages and the index stay in .quilt/ on this computer. "
                        "Choose Advanced setup if you need custom exclusions.\n\nStart watching?", parent=app):
                    return None
                approve(root)
                return root
            root = Path(folder).resolve(strict=True)
            options = _choose_settings(app, root, _defaults(root))
            if not options:
                return None
            de = options["language"] == "de"
            report = SetupReport()
            changes = configure(root, **options, dry_run=True, report=report)
            if changes:
                remove = "Entfernen" if de else "Remove"
                preview = "\n".join(f"  {remove if name in report.removed else '•'}  {name}" for name in changes)
                notes = "\n".join(report.notes)
                selection = " · ".join([report.config["storage"], options["language"], *options["agents"]])
                title = "Quilt einrichten" if de else "Set up Quilt"
                question = "Diese Änderungen anwenden?" if de else "Apply these changes?"
                if not messagebox.askokcancel(title, f"{root}\n{selection}\n\n{question}\n\n{preview}\n\n{notes}",
                                              parent=app):
                    return None
                report = SetupReport()
                configure(root, **options, report=report)
            search(root)
        except (OSError, ValueError, RuntimeError) as exc:
            messagebox.showerror("Quilt", str(exc), parent=app)
            raise
        if changes:
            info = ("Prüfe die Quilt-Hooks in den Projekteinstellungen. Starte danach einen neuen Chat."
                    if de else "Review the Quilt hooks in project settings and start a fresh session.")
            if report.backup:
                info += ("\n\nVor weiteren Änderungen rückgängig machen mit" if de else
                         "\n\nUndo before further edits with") + f" quilt restore {report.backup}"
            messagebox.showinfo("Quilt", info, parent=app)
    finally:
        app.destroy()
    return root


def launch() -> int:
    """Standalone fallback for installations without a desktop shell."""
    from .web import serve
    from .library import register
    try:
        root = choose_project()
    except (OSError, ValueError, RuntimeError):
        return 1
    if root:
        register(root)
        serve([root])
    return 0
