# this_file: sunatra/app.py
"""The Sunatra desktop window: your Suno library next to the audio you have."""

import os
import subprocess
import sys
import tkinter as tk
import tkinter.font
import webbrowser
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from importlib.util import find_spec
from pathlib import Path
from threading import Event
from tkinter import filedialog, messagebox, ttk

import darkdetect
import sv_ttk

from sunatra import library as lib
from sunatra.browser import RELEASES, SUNO_LIBRARY, installed_extension
from sunatra.catalogue import write_local_index
from sunatra.tagging import TagUpdate, apply_all, preview_all

GUIDE = """Sunatra compares your Suno library with the audio on this computer.

1.  Add the Chrome extension
Open chrome://extensions, turn on Developer mode, choose Load unpacked and pick the folder shown by Suno › Show Chrome Extension.

2.  Export your library
Sign in to Suno, open Sunatra from Chrome's toolbar, choose Scan library, then Export JSON. Leave the file in Downloads. Sunatra finds the newest one by itself.

3.  Tell Chrome what you already have
Choose Save index for Chrome here, then load that file in the side panel. Its Missing filter now shows only songs you still need.

4.  Bring downloads home
Songs from the side panel arrive in Downloads/Suno. Sunatra offers to move them into your library folder.

5.  Tag your files
Tag files writes titles, lyrics and other details into matching audio. You see the changes first, and the sound itself is never altered.

Songs are recognised by the Suno clip ID in the filename or tags, never by title."""
FILTERS = (
    ("all", "All"),
    ("disk", "On disk"),
    ("missing", "Missing"),
    ("liked", "Liked"),
    ("other", "Unrecognised"),
)
COLUMNS = (("title", "Title", 400), ("created", "Created", 95), ("length", "Length", 65), ("local", "Audio", 85))
MODIFIER = "Command" if sys.platform == "darwin" else "Control"


def length(seconds: object) -> str:
    if not isinstance(seconds, (int, float)):
        return ""
    return f"{int(seconds) // 60}:{int(seconds) % 60:02}"


def short_path(path: Path) -> str:
    try:
        return f"~/{path.relative_to(Path.home()).as_posix()}"
    except ValueError:
        return str(path)


def build_rows(snapshot: lib.Snapshot) -> dict[str, dict]:
    """One row per song, plus one per audio file that has no usable clip ID."""
    rows: dict[str, dict] = {}
    for clip_id in (*snapshot.clips, *snapshot.unlisted):
        clip, paths = snapshot.clips.get(clip_id, {}), snapshot.files.get(clip_id, [])
        rows[clip_id] = {
            "title": lib.song_name(clip) if clip or not paths else paths[0].stem,
            "created": clip.get("created_at", "")[:10],
            "length": length(clip.get("duration")),
            "local": f"{len(paths)} copies" if len(paths) > 1 else "On disk" if paths else "Missing",
            "groups": {"all", "disk" if paths else "missing", *(["liked"] if clip.get("liked") else [])},
            "sort": {"length": clip.get("duration") or 0, "created": clip.get("created_at", "")},
            "text": " ".join([clip_id, *map(str, clip.values()), *(path.name for path in paths)]).casefold(),
        }
    for item in snapshot.unidentified:
        rows[str(item.path)] = {
            "title": item.path.name,
            "created": "",
            "length": "",
            "local": "No ID",
            "groups": {"all", "other"},
            "sort": {"length": 0, "created": ""},
            "text": str(item.path).casefold(),
        }
    return rows


def describe_update(update: TagUpdate) -> str:
    lines = [update.audio.path.name]
    for name, value in update.fields.items():
        shown = f"{len(value.splitlines())} lines" if name == "lyrics" else value
        lines.append(f"    {name.replace('_', ' ')}: {shown}")
    return "\n".join(lines)


def open_path(path: Path, *, reveal: bool = False) -> None:
    if sys.platform == "win32":
        if reveal and path.is_file():
            subprocess.Popen(["explorer", "/select,", str(path)])
        else:
            os.startfile(path)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", *(["-R"] if reveal else []), str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path.parent if reveal and path.is_file() else path)])


class SunatraWindow:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.folder = lib.library_folder()
        self.library: lib.Library | None = None  # Set only when the user picks a file.
        self.snapshot: lib.Snapshot | None = None
        self.moves: list[lib.Move] = []
        self.rows: dict[str, dict] = {}
        self.sorting = ("", False)
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.stop = Event()
        self.busy = False
        self.pending_filter: str | None = None
        self.headline = tk.StringVar(value="Sunatra")
        self.subtitle = tk.StringVar(value=short_path(self.folder))
        self.status = tk.StringVar()
        self.search = tk.StringVar()
        self.shown = tk.StringVar(value="all")

        root.title("Sunatra")
        root.geometry("1080x720")
        root.minsize(820, 520)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(3, weight=1)
        self._build_menu()
        self._build_header()
        self._build_notice()
        self._build_filters()
        self._build_body()
        self._build_footer()
        self.search.trace_add("write", self._filter_soon)
        self.reload()

    # --- Layout -----------------------------------------------------------------

    def _build_menu(self) -> None:
        bar = tk.Menu(self.root)
        key = "⌘" if sys.platform == "darwin" else "Ctrl+"

        def menu(label: str, items: tuple) -> None:
            entry = tk.Menu(bar, tearoff=False)
            for item in items:
                if item is None:
                    entry.add_separator()
                else:
                    name, action, shortcut = item
                    entry.add_command(label=name, command=action, accelerator=f"{key}{shortcut}" if shortcut else "")
            bar.add_cascade(label=label, menu=entry)

        menu(
            "Library",
            (
                ("Choose Folder…", self.choose_folder, "O"),
                ("Show Folder", self.show_folder, ""),
                ("Refresh", self.reload, "R"),
                None,
                ("Open Library JSON…", self.choose_library, ""),
                ("Save Index for Chrome", self.save_index, "S"),
                ("Save Index As…", self.save_index_as, ""),
                ("Tag Files…", self.preview_tags, "T"),
            ),
        )
        profile = (("Open Sunatra's Chrome Profile", self.open_profile, ""),) if find_spec("playwrightauthor") else ()
        menu(
            "Suno",
            (
                ("Open Suno Library", lambda: webbrowser.open(SUNO_LIBRARY), ""),
                *profile,
                ("Show Chrome Extension", self.show_extension, ""),
                None,
                ("Import with Account Reader", self.import_account, ""),
                ("Check Download Credits", self.check_credits, ""),
            ),
        )
        menu("Help", (("How Sunatra Works", self.show_guide, ""),))
        self.root.configure(menu=bar)
        for letter, action in (
            ("o", self.choose_folder),
            ("r", self.reload),
            ("s", self.save_index),
            ("t", self.preview_tags),
            ("f", lambda: self.search_box.focus_set()),
        ):
            self.root.bind(f"<{MODIFIER}-{letter}>", self._shortcut(action))
        if sys.platform == "darwin":
            self.root.createcommand("tk::mac::Quit", self.close)

    def _shortcut(self, action: Callable[[], None]) -> Callable[[tk.Event], None]:
        return lambda _: action()

    def _sorter(self, column: str) -> Callable[[], None]:
        return lambda: self.sort_by(column)

    def _build_header(self) -> None:
        header = ttk.Frame(self.root, padding=(20, 16, 20, 8))
        header.grid(sticky="ew")
        header.columnconfigure(0, weight=1)
        ttk.Label(header, textvariable=self.headline, style="Headline.TLabel").grid(sticky="w")
        ttk.Label(header, textvariable=self.subtitle, style="Muted.TLabel").grid(row=1, sticky="w", pady=(2, 0))
        self.folder_button = ttk.Button(header, text="Change folder…", command=self.choose_folder)
        self.folder_button.grid(row=0, column=1, rowspan=2)

    def _build_notice(self) -> None:
        self.notice = ttk.Frame(self.root, style="Card.TFrame", padding=(14, 10))
        self.notice.grid(row=1, sticky="ew", padx=20, pady=(4, 8))
        self.notice.columnconfigure(0, weight=1)
        self.notice_text = ttk.Label(self.notice)
        self.notice_text.grid(sticky="w")
        self.notice_buttons = [ttk.Button(self.notice), ttk.Button(self.notice)]
        self.notice.grid_remove()

    def _build_filters(self) -> None:
        bar = ttk.Frame(self.root, padding=(20, 0, 20, 8))
        bar.grid(row=2, sticky="ew")
        self.filter_buttons = {}
        for key, label in FILTERS:
            button = ttk.Radiobutton(
                bar, text=label, value=key, variable=self.shown, style="Toggle.TButton", command=self._show_rows
            )
            button.pack(side="left", padx=(0, 6))
            self.filter_buttons[key] = button
        self.search_box = ttk.Entry(bar, textvariable=self.search, width=26)
        self.search_box.pack(side="right")
        self.search_box.bind("<Escape>", lambda _: self.search.set(""))
        ttk.Label(bar, text="Search", style="Muted.TLabel").pack(side="right", padx=(0, 8))

    def _build_body(self) -> None:
        body = ttk.PanedWindow(self.root, orient="horizontal")
        body.grid(row=3, sticky="nsew", padx=20)
        table = ttk.Frame(body)
        table.columnconfigure(0, weight=1)
        table.rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(table, columns=[name for name, _, _ in COLUMNS], show="headings", selectmode="browse")
        self.tree.grid(sticky="nsew")
        scrollbar = ttk.Scrollbar(table, command=self.tree.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=scrollbar.set)
        for name, heading, width in COLUMNS:
            self.tree.heading(name, text=heading, anchor="w", command=self._sorter(name))
            self.tree.column(name, width=width, minwidth=50, stretch=name == "title", anchor="w")
        self.tree.tag_configure("faint", foreground="#8a8a8a")
        self.tree.bind("<<TreeviewSelect>>", self._show_details)
        self.tree.bind("<Double-1>", self._activate)
        self.tree.bind("<Return>", self._activate)
        self.empty = ttk.Label(table, style="Muted.TLabel", justify="center")

        details = ttk.Frame(body, padding=(16, 0, 0, 0))
        details.columnconfigure(0, weight=1)
        details.rowconfigure(3, weight=1)
        self.detail_title = ttk.Label(details, style="Title.TLabel", wraplength=280)
        self.detail_title.grid(sticky="ew")
        self.detail_meta = ttk.Label(details, style="Muted.TLabel", wraplength=280, justify="left")
        self.detail_meta.grid(row=1, sticky="ew", pady=(4, 8))
        actions = ttk.Frame(details)
        actions.grid(row=2, sticky="w", pady=(0, 10))
        self.play_button = ttk.Button(actions, text="Play", command=self.play)
        self.reveal_button = ttk.Button(actions, text="Show file", command=self.reveal)
        self.suno_button = ttk.Button(actions, text="Open on Suno", command=self.open_on_suno)
        for button in (self.play_button, self.reveal_button, self.suno_button):
            button.pack(side="left", padx=(0, 6))
        self.lyrics = tk.Text(
            details, wrap="word", width=34, state="disabled", relief="flat", borderwidth=0, highlightthickness=0
        )
        self.lyrics.grid(row=3, sticky="nsew")
        details.bind("<Configure>", self._wrap_details)
        body.add(table, weight=3)
        body.add(details, weight=1)

    def _build_footer(self) -> None:
        footer = ttk.Frame(self.root, padding=(20, 12, 20, 16))
        footer.grid(row=4, sticky="ew")
        footer.columnconfigure(1, weight=1)
        self.progress = ttk.Progressbar(footer, mode="indeterminate", length=90)
        ttk.Label(footer, textvariable=self.status, style="Muted.TLabel").grid(row=0, column=1, sticky="w")
        self.stop_button = ttk.Button(footer, text="Stop", command=self.stop.set)
        self.tag_button = ttk.Button(footer, text="Tag files…", command=self.preview_tags)
        self.tag_button.grid(row=0, column=3, padx=8)
        self.index_button = ttk.Button(
            footer, text="Save index for Chrome", style="Accent.TButton", command=self.save_index
        )
        self.index_button.grid(row=0, column=4)

    # --- Background work --------------------------------------------------------

    def run(self, label: str, work: Callable, done: Callable, *, stoppable: bool = False) -> None:
        if self.busy:
            return
        self.busy = True
        self.stop.clear()
        self.status.set(label)
        self.progress.grid(row=0, column=0, padx=(0, 10))
        self.progress.start(12)
        if stoppable:
            self.stop_button.grid(row=0, column=2)
        self._update_actions()
        self.root.after(40, self._poll, self.pool.submit(work), done)

    def _poll(self, future: Future, done: Callable) -> None:
        if not future.done():
            self.root.after(40, self._poll, future, done)
            return
        self.busy = False
        self.progress.stop()
        self.progress.grid_remove()
        self.stop_button.grid_remove()
        self.status.set("")
        try:
            done(future.result())
        except Exception as error:  # Every failure must reach the person at the window.
            messagebox.showerror("Sunatra", str(error) or type(error).__name__, parent=self.root)
        self._update_actions()

    def _update_actions(self) -> None:
        def enable(button: ttk.Button, ready: bool) -> None:
            button.state(["!disabled" if ready and not self.busy else "disabled"])

        snapshot = self.snapshot
        enable(self.folder_button, True)
        enable(self.index_button, snapshot is not None and bool(snapshot.files))
        enable(self.tag_button, snapshot is not None and bool(snapshot.files.keys() & snapshot.clips.keys()))
        for button in self.notice_buttons:
            enable(button, True)

    def close(self) -> None:
        self.stop.set()
        self.pool.shutdown(wait=False, cancel_futures=True)
        self.root.destroy()

    # --- Library ----------------------------------------------------------------

    def reload(self, after: Callable[[], None] | None = None, folder: Path | None = None) -> None:
        """Read a folder. Folder, list and planned moves change together, and only on success."""
        folder, chosen = folder or self.folder, self.library

        def work() -> tuple[lib.Snapshot | None, list[lib.Move]]:
            if not folder.is_dir():
                return None, []
            snapshot = lib.take_snapshot(folder, chosen)
            try:
                moves = lib.plan_collect(folder, lib.downloads_folder(), set(snapshot.files))
            except (OSError, ValueError):
                moves = []  # The library is still usable when Downloads cannot be read.
            return snapshot, moves

        def done(result: tuple[lib.Snapshot | None, list[lib.Move]]) -> None:
            self.folder = folder
            self.snapshot, self.moves = result
            self._show_snapshot()
            if after:
                after()

        self.run(f"Reading {short_path(folder)}…", work, done)

    def _show_snapshot(self) -> None:
        snapshot = self.snapshot
        self.rows = build_rows(snapshot) if snapshot else {}
        where = short_path(self.folder)
        if snapshot is None:
            self.headline.set("Welcome to Sunatra")
            self.subtitle.set(f"There is no folder at {where} yet.")
        elif snapshot.library is None:
            self.headline.set(f"{len(snapshot.files):,} songs on disk")
            self.subtitle.set(where)
        else:
            have = len(snapshot.clips) - len(snapshot.missing)
            self.headline.set(f"{have:,} of {len(snapshot.clips):,} songs on disk")
            exported = snapshot.library.exported.astimezone()
            self.subtitle.set(f"{where}  ·  library exported {exported.day} {exported:%B %Y}")
        self._show_notice()
        for key, label in FILTERS:
            count = sum(key in row["groups"] for row in self.rows.values())
            self.filter_buttons[key].configure(text=f"{label}  {count:,}" if self.rows else label)
        if any("other" in row["groups"] for row in self.rows.values()):
            self.filter_buttons["other"].pack(side="left", padx=(0, 6))
        else:
            self.filter_buttons["other"].pack_forget()
            if self.shown.get() == "other":
                self.shown.set("all")
        self._show_rows()

    def _show_notice(self) -> None:
        """Show the single most useful next step, or nothing."""
        if self.snapshot is None:
            text = f"Sunatra keeps your songs in {short_path(self.folder)}."
            actions = [("Create folder", self.create_folder), ("Choose another…", self.choose_folder)]
        elif self.snapshot.library is None:
            text = "Export your library from the Sunatra panel in Chrome to see titles, lyrics and missing songs."
            actions = [("How it works", self.show_guide), ("Open library JSON…", self.choose_library)]
        elif self.moves:
            songs = "1 new song is" if len(self.moves) == 1 else f"{len(self.moves):,} new songs are"
            text = f"{songs} waiting in {short_path(lib.downloads_folder())}."
            actions = [("Move here", self.collect)]
        else:
            self.notice.grid_remove()
            return
        self.notice_text.configure(text=text)
        for column, button in enumerate(self.notice_buttons, start=1):
            if column <= len(actions):
                label, action = actions[column - 1]
                button.configure(text=label, command=action)
                button.grid(row=0, column=column, padx=(8, 0))
            else:
                button.grid_remove()
        self.notice.grid()

    def create_folder(self) -> None:
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            messagebox.showerror("Sunatra", str(error), parent=self.root)
            return
        self.reload()

    def choose_folder(self) -> None:
        start = self.folder if self.folder.is_dir() else Path.home()
        chosen = "" if self.busy else filedialog.askdirectory(parent=self.root, initialdir=start, mustexist=True)
        if chosen:
            folder = Path(chosen)
            self.reload(lambda: lib.remember_folder(folder), folder)

    def choose_library(self) -> None:
        if self.busy:
            return
        path = filedialog.askopenfilename(parent=self.root, filetypes=[("Library JSON", "*.json")])
        if path:

            def done(library: lib.Library) -> None:
                self.library = library
                self.busy = False
                self.reload()

            self.run("Reading library…", lambda: lib.open_library(Path(path)), done)

    def collect(self) -> None:
        moves = self.moves
        size = sum(move.source.stat().st_size for move in moves if move.source.exists())
        if self.busy or not messagebox.askokcancel(
            "Move new songs",
            f"Move {len(moves):,} songs ({size / 1e6:,.0f} MB) from {short_path(lib.downloads_folder())} "
            f"to {short_path(self.folder)}?\n\nExisting files are never replaced.",
            parent=self.root,
        ):
            return

        def done(result: tuple[int, list[str]]) -> None:
            count, problems = result
            self.reload(lambda: self.status.set(f"Moved {count:,} songs."))
            if problems:
                self.dialog("Some songs stayed in Downloads", "\n".join(problems))

        self.run("Moving songs…", lambda: lib.collect(moves), done)

    def save_index(self) -> None:
        self._save_index(self.folder / lib.INDEX_NAME)

    def save_index_as(self) -> None:
        if self.busy:
            return
        name = filedialog.asksaveasfilename(
            parent=self.root,
            initialfile=lib.INDEX_NAME,
            defaultextension=".json",
            filetypes=[("Local index", "*.json")],
        )
        if name:
            self._save_index(Path(name))

    def _save_index(self, path: Path) -> None:
        folder = self.folder

        def work() -> int:
            clip_ids = set(lib.Snapshot(folder, lib.scan_audio(folder)).files)
            write_local_index(path, clip_ids)
            return len(clip_ids)

        self.run(
            "Saving index…",
            work,
            lambda count: self.status.set(f"Saved {count:,} songs to {short_path(path)}. Load it in the Chrome panel."),
        )

    def import_account(self) -> None:
        from sunatra.suno_account import load_account_library

        def work() -> lib.Library:
            clips = load_account_library(cancelled=self.stop.is_set)
            return lib.Library(Path("Suno account"), clips, lib.datetime.now(lib.timezone.utc))

        def done(library: lib.Library) -> None:
            self.library = library
            self.reload()

        self.run("Reading your Suno account…", work, done, stoppable=True)

    def check_credits(self) -> None:
        from sunatra.suno_account import load_download_credits

        self.run(
            "Checking download credits…",
            load_download_credits,
            lambda count: self.status.set(f"{count:,} Suno download credits left."),
        )

    def open_profile(self) -> None:
        from sunatra.browser import open_suno_browser

        self.run(
            "Opening Chrome…",
            open_suno_browser,
            lambda _: self.status.set("Sign in to Suno there, then open Sunatra from the toolbar."),
        )

    # --- Tagging ----------------------------------------------------------------

    def preview_tags(self) -> None:
        snapshot = self.snapshot
        if snapshot is not None and snapshot.files.keys() & snapshot.clips.keys():
            self.run("Comparing tags…", lambda: preview_all(snapshot.audio, snapshot.clips), self._show_preview)

    def _show_preview(self, result: tuple[list[TagUpdate], list[str]]) -> None:
        updates, problems = result
        if not updates and not problems:
            self.status.set("Every matched file already has the right tags.")
            return
        text = "\n\n".join(describe_update(update) for update in updates)
        if problems:
            text += "\n\nSkipped\n" + "\n".join(problems)
        action = (f"Tag {len(updates):,} files", lambda: self._apply_tags(updates)) if updates else None
        self.dialog("Tag files", text.strip(), action)

    def _apply_tags(self, updates: list[TagUpdate]) -> None:
        def done(result: tuple[int, list[str]]) -> None:
            count, problems = result
            stopped = " Stopped early." if self.stop.is_set() else ""
            self.status.set(f"Tagged {count:,} of {len(updates):,} files.{stopped}")
            if problems:
                self.dialog("Some files were not tagged", "\n".join(problems))

        self.run("Writing tags…", lambda: apply_all(updates, self.stop.is_set), done, stoppable=True)

    # --- List and details -------------------------------------------------------

    def sort_by(self, column: str) -> None:
        current, descending = self.sorting
        self.sorting = (column, not descending if column == current else False)
        for name, heading, _ in COLUMNS:
            arrow = (" ↓" if self.sorting[1] else " ↑") if name == column else ""
            self.tree.heading(name, text=heading + arrow)
        self._show_rows()

    def _filter_soon(self, *_: object) -> None:
        if self.pending_filter:
            self.root.after_cancel(self.pending_filter)
        self.pending_filter = self.root.after(120, self._show_rows)

    def visible_rows(self) -> list[tuple[str, dict]]:
        query, group = self.search.get().strip().casefold(), self.shown.get()
        rows = [item for item in self.rows.items() if group in item[1]["groups"] and query in item[1]["text"]]
        column, descending = self.sorting
        if column:
            rows.sort(key=lambda item: item[1]["sort"].get(column, item[1][column].casefold()), reverse=descending)
        return rows

    def _show_rows(self) -> None:
        self.pending_filter = None
        selected = self._selected()
        self.tree.delete(*self.tree.get_children())
        rows = self.visible_rows()
        for key, row in rows:
            faint = () if "disk" in row["groups"] else ("faint",)
            self.tree.insert("", "end", iid=key, values=[row[name] for name, _, _ in COLUMNS], tags=faint)
        if selected and self.tree.exists(selected):
            self.tree.selection_set(selected)
            self.tree.see(selected)
        if rows:
            self.empty.place_forget()
        else:
            self.empty.configure(text="Nothing matches." if self.rows else "No songs yet.")
            self.empty.place(relx=0.5, rely=0.45, anchor="center")
        self._show_details()

    def _selected(self) -> str:
        return next(iter(self.tree.selection()), "")

    def _paths(self) -> list[Path]:
        key = self._selected()
        if not key or self.snapshot is None:
            return []
        return self.snapshot.files.get(key) or ([Path(key)] if "other" in self.rows[key]["groups"] else [])

    def _show_details(self, _: object = None) -> None:
        key = self._selected()
        row = self.rows.get(key)
        clip = self.snapshot.clips.get(key, {}) if self.snapshot else {}
        paths = self._paths()
        lines, body = [], ""
        if row:
            facts = [clip.get("artist"), row["created"], row["length"], clip.get("model")]
            lines.append("  ·  ".join(str(fact) for fact in facts if fact))
            if clip.get("tags"):
                style = " ".join(clip["tags"].split())
                lines.append(style if len(style) <= 240 else style[:239] + "…")
            if len(paths) > 1:
                lines.extend(short_path(path) for path in paths)
            body = clip.get("lyrics", "")
            if "other" in row["groups"] and self.snapshot:
                problem = next((item.problem for item in self.snapshot.unidentified if str(item.path) == key), "")
                body = problem or "No Suno clip ID was found. Add the ID to the end of the filename, then refresh."
        self.detail_title.configure(text=row["title"] if row else "Select a song" if self.rows else "")
        self.detail_meta.configure(text="\n".join(line for line in lines if line))
        self.play_button.state(["!disabled" if paths else "disabled"])
        self.reveal_button.state(["!disabled" if paths else "disabled"])
        self.suno_button.state(["!disabled" if row and "other" not in row["groups"] else "disabled"])
        self.lyrics.configure(state="normal")
        self.lyrics.delete("1.0", "end")
        self.lyrics.insert("1.0", body)
        self.lyrics.configure(state="disabled")

    def _wrap_details(self, event: tk.Event) -> None:
        width = max(160, event.width - 24)
        self.detail_title.configure(wraplength=width)
        self.detail_meta.configure(wraplength=width)

    def _activate(self, event: tk.Event) -> None:
        if event.type == tk.EventType.ButtonPress and self.tree.identify_region(event.x, event.y) != "cell":
            return
        if self._paths():
            self.play()
        else:
            self.open_on_suno()

    def _open(self, path: Path, *, reveal: bool = False) -> None:
        try:
            open_path(path, reveal=reveal)
        except OSError as error:
            messagebox.showerror("Sunatra", str(error), parent=self.root)

    def play(self) -> None:
        for path in self._paths()[:1]:
            self._open(path)

    def reveal(self) -> None:
        for path in self._paths()[:1]:
            self._open(path, reveal=True)

    def show_extension(self) -> None:
        try:
            self._open(installed_extension())
        except ValueError:
            webbrowser.open(RELEASES)

    def show_folder(self) -> None:
        self._open(self.folder)

    def open_on_suno(self) -> None:
        key = self._selected()
        if key and "other" not in self.rows[key]["groups"]:
            webbrowser.open(f"https://suno.com/song/{key}")

    # --- Dialogs ----------------------------------------------------------------

    def show_guide(self) -> None:
        self.dialog("How Sunatra works", GUIDE)

    def dialog(self, title: str, content: str, action: tuple[str, Callable] | None = None) -> None:
        window = tk.Toplevel(self.root)
        window.title(title)
        window.transient(self.root)
        window.geometry("680x520")
        window.columnconfigure(0, weight=1)
        window.rowconfigure(0, weight=1)
        frame = ttk.Frame(window, padding=16)
        frame.grid(sticky="nsew")
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)
        box = tk.Text(frame, wrap="word", relief="flat", borderwidth=0, highlightthickness=0, padx=4, pady=4)
        box.grid(sticky="nsew")
        scrollbar = ttk.Scrollbar(frame, command=box.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        box.configure(yscrollcommand=scrollbar.set, font="TkDefaultFont")
        box.insert("1.0", content)
        box.configure(state="disabled")
        buttons = ttk.Frame(frame)
        buttons.grid(row=1, columnspan=2, sticky="e", pady=(14, 0))
        close = ttk.Button(buttons, text="Cancel" if action else "Close", command=window.destroy)
        close.pack(side="left")
        window.bind("<Escape>", lambda _: window.destroy())
        if action:
            label, callback = action

            def confirm() -> None:
                if self.busy:
                    self.root.bell()  # Keep the dialog, so a confirmed action is never lost.
                    return
                window.destroy()
                callback()

            ttk.Button(buttons, text=label, style="Accent.TButton", command=confirm).pack(side="left", padx=(8, 0))
        window.grab_set()
        close.focus_set()


def apply_theme(root: tk.Tk) -> None:
    light = bool(darkdetect.isLight())
    sv_ttk.set_theme("light" if light else "dark", root)
    family = tkinter.font.nametofont("TkDefaultFont").actual("family")
    style = ttk.Style(root)
    style.configure("Headline.TLabel", font=(family, 22, "bold"))
    style.configure("Title.TLabel", font=(family, 15, "bold"))
    style.configure("Muted.TLabel", foreground="#666666" if light else "#a0a0a0")
    style.configure("Treeview", rowheight=28)
    style.configure("Treeview.Heading", padding=(8, 5))
    style.map("Treeview", background=[("selected", "#cfe6fa" if light else "#264b68")])
    root.option_add("*TLabel.foreground", "")  # The theme's palette would override label styles.
    root.option_add("*Text.font", "TkDefaultFont")
    root.update()  # The theme recolours existing labels when styles change. Let that pass before building any.


def main() -> None:
    root = tk.Tk()
    apply_theme(root)
    SunatraWindow(root)
    root.mainloop()


if __name__ == "__main__":
    main()
