# this_file: sunatra/revival.py
"""Desktop catalogue, local audio matching and tag preview."""

import os
import subprocess
import sys
import tkinter as tk
from collections import defaultdict
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from threading import Event
from tkinter import filedialog, messagebox, ttk

from mutagen import MutagenError

from sunatra.catalogue import Clip, read_library, write_local_index
from sunatra.tagging import LocalAudio, TagUpdate, apply_update, preview_update, scan_audio

GUIDE = """1. Choose Open Suno browser to reuse Sunatra's Chrome for Testing profile.
Sign in to Suno in that window. If the extension is not installed, open chrome://extensions,
enable Developer mode and load the Sunatra chrome_extension folder.
2. Click Sunatra in the Chrome toolbar. Choose Scan Suno library, then Export library JSON.
3. Import Library JSON here. Scan the folder that contains your Suno audio files.
Sunatra filenames use the UTC creation time, then the title and full clip ID.
If a download has only a title in its filename, identify the track in Suno, select its row
here, and use Copy clip ID. Add a space and the ID before the filename extension, then rescan.
4. Choose Preview tags and review the affected files and fields before applying.
5. Export the local index and import it in Chrome to identify missing audio. Use Suno's
Download menu and its credit confirmation for each track you decide to download.
Scan your folder again and export a fresh local index after new files arrive."""
FILE_ERRORS = (OSError, ValueError, MutagenError)


def _preview(rows: list[LocalAudio], clips: dict[str, Clip]) -> tuple[list[TagUpdate], list[str]]:
    updates, problems = [], []
    for audio in rows:
        if audio.clip_id is None or audio.clip_id not in clips:
            continue
        try:
            update = preview_update(audio, clips[audio.clip_id])
            if update.fields:
                updates.append(update)
        except FILE_ERRORS as error:
            problems.append(f"{audio.path} — {error}")
    return updates, problems


def _apply(updates: list[TagUpdate], stop: Event) -> tuple[int, list[str]]:
    changed, problems = 0, []
    for update in updates:
        if stop.is_set():
            break
        try:
            changed += apply_update(update)
        except FILE_ERRORS as error:
            problems.append(f"{update.audio.path} — {error}")
    return changed, problems


class CatalogueWindow:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.clips: dict[str, Clip] = {}
        self.audio: list[LocalAudio] | None = None
        self.folder: Path | None = None
        self.matches: dict[str, list[Path]] = {}
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.stop = Event()
        self.status = tk.StringVar(value="Import Library JSON to browse your Suno catalogue.")
        self.credits = tk.StringVar()
        self.search = tk.StringVar()
        self.filter = tk.StringVar(value="All")
        root.title("Sunatra")
        root.geometry("1020x690")
        root.minsize(720, 520)
        root.protocol("WM_DELETE_WINDOW", self._close)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(2, weight=3)
        root.rowconfigure(4, weight=2)

        toolbar = ttk.Frame(root, padding=8)
        toolbar.grid(sticky="ew")
        self.buttons = []
        for index, (label, action) in enumerate(
            (
                ("Import Library JSON", self.import_library),
                ("Import via account adapter", self.import_account),
                ("Scan audio folder", self.scan_folder),
                ("Rescan", self.rescan),
                ("Export local index", self.export_index),
                ("Preview tags", self.preview_tags),
                ("Check download credits", self.check_download_credits),
                ("Open Suno browser", self.open_suno_browser),
            )
        ):
            button = ttk.Button(toolbar, text=label, command=action)
            button.grid(row=index // 4, column=index % 4, sticky="ew", padx=2, pady=2)
            self.buttons.append(button)
        guide_row, guide_column = divmod(len(self.buttons), 4)
        ttk.Button(toolbar, text="Start guide", command=self.show_guide).grid(
            row=guide_row, column=guide_column, sticky="ew", padx=2, pady=2
        )

        filters = ttk.Frame(root, padding=(8, 0, 8, 4))
        filters.grid(row=1, sticky="ew")
        ttk.Label(filters, text="Search").pack(side="left")
        search_box = ttk.Entry(filters, textvariable=self.search)
        search_box.pack(side="left", fill="x", expand=True, padx=6)
        root.bind("<Control-f>", lambda _: search_box.focus_set())
        if sys.platform == "darwin":
            root.bind("<Command-f>", lambda _: search_box.focus_set())
        ttk.Label(filters, text="Show").pack(side="left")
        ttk.Combobox(
            filters,
            textvariable=self.filter,
            values=("All", "Matched", "Missing", "Unmatched", "Liked"),
            state="readonly",
            width=12,
        ).pack(side="left", padx=6)

        tree_frame = ttk.Frame(root, padding=(8, 0))
        tree_frame.grid(row=2, sticky="nsew")
        tree_frame.columnconfigure(0, weight=1)
        tree_frame.rowconfigure(0, weight=1)
        columns = ("title", "artist", "presence")
        self.tree = ttk.Treeview(tree_frame, columns=columns, show="headings", selectmode="browse")
        self.tree.grid(sticky="nsew")
        scrollbar = ttk.Scrollbar(tree_frame, command=self.tree.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=scrollbar.set)
        for column, heading, width in zip(
            columns, ("Track or file", "Artist", "Local audio"), (380, 140, 110), strict=True
        ):
            self.tree.heading(column, text=heading)
            self.tree.column(column, width=width)
        self.tree.bind("<<TreeviewSelect>>", self._show_details)
        self.tree.bind("<Return>", lambda _: self.open_audio())

        actions = ttk.Frame(root, padding=(8, 4))
        actions.grid(row=3, sticky="ew")
        ttk.Button(actions, text="Copy clip ID", command=self.copy_id).pack(side="left")
        ttk.Button(actions, text="Open audio", command=self.open_audio).pack(side="left", padx=6)
        self.cancel_button = ttk.Button(actions, text="Stop after current file", command=self.stop.set)
        self.cancel_button.pack(side="right")
        self.cancel_button.state(["disabled"])
        self.details = tk.Text(root, wrap="word", height=7, state="disabled", padx=8, pady=6)
        self.details.grid(row=4, sticky="nsew", padx=8)
        ttk.Label(root, textvariable=self.status, padding=8).grid(row=5, sticky="w")
        ttk.Label(root, textvariable=self.credits, padding=(8, 0, 8, 8)).grid(row=6, sticky="w")

        self.search.trace_add("write", self._refresh)
        self.filter.trace_add("write", self._refresh)
        self._refresh()

    def _close(self) -> None:
        self.stop.set()
        self.pool.shutdown(wait=False, cancel_futures=True)
        self.root.destroy()

    def _background(self, label: str, work: Callable, done: Callable) -> None:
        self.status.set(label)
        for button in self.buttons:
            button.state(["disabled"])
        future = self.pool.submit(work)
        self.root.after(60, self._poll, future, done)

    def _poll(self, future: Future, done: Callable) -> None:
        if not future.done():
            self.root.after(60, self._poll, future, done)
            return
        for button in self.buttons:
            button.state(["!disabled"])
        self.cancel_button.state(["disabled"])
        try:
            done(future.result())
        except (*FILE_ERRORS, ImportError) as error:
            self.status.set("Operation failed.")
            messagebox.showerror("Sunatra", str(error), parent=self.root)

    def _load(self, clips: dict[str, Clip]) -> None:
        self.clips = clips
        self._refresh()
        self.status.set(f"Loaded {len(clips):,} tracks.")

    def import_library(self) -> None:
        path = filedialog.askopenfilename(parent=self.root, filetypes=[("Library JSON", "*.json")])
        if path:
            self._background("Reading Library JSON…", lambda: read_library(Path(path)), self._load)

    def import_account(self) -> None:
        from sunatra.suno_account import load_account_library

        self.stop.clear()
        self.cancel_button.configure(text="Cancel account import")
        self.cancel_button.state(["!disabled"])
        self._background(
            "Reading library through the account adapter…",
            lambda: load_account_library(cancelled=self.stop.is_set),
            self._load,
        )

    def open_suno_browser(self) -> None:
        from sunatra.browser import open_suno_browser

        self._background(
            "Opening Sunatra's Chrome for Testing profile…",
            open_suno_browser,
            lambda _: self.status.set("Sign in to Suno and open the Sunatra side panel in Chrome for Testing."),
        )

    def check_download_credits(self) -> None:
        from sunatra.suno_account import load_download_credits

        self.credits.set("")

        def complete(credits: int) -> None:
            self.credits.set(f"Suno download credits remaining: {credits:,}")
            self.status.set("Review download charges and confirm in Suno.")

        self._background("Checking Suno download credits…", load_download_credits, complete)

    def scan_folder(self) -> None:
        folder = filedialog.askdirectory(parent=self.root, mustexist=True)
        if folder:
            self._scan(Path(folder))

    def rescan(self) -> None:
        if self.folder is None:
            self.scan_folder()
        else:
            self._scan(self.folder)

    def _scan(self, folder: Path) -> None:
        def complete(rows: list[LocalAudio]) -> None:
            self.folder, self.audio = folder, rows
            self._refresh()

        self._background(f"Scanning {folder}…", lambda: scan_audio(folder), complete)

    def _refresh(self, *_: object) -> None:
        selected = self._selected()
        self.tree.delete(*self.tree.get_children())
        self.unmatched = {}
        matches: dict[str, list[Path]] = defaultdict(list)
        for audio in self.audio or []:
            if audio.clip_id in self.clips:
                matches[audio.clip_id].append(audio.path)
            else:
                self.unmatched[str(audio.path)] = audio
        self.matches = dict(matches)
        query = self.search.get().strip().casefold()
        shown = self.filter.get()
        missing = 0
        for clip_id, clip in self.clips.items():
            local = "Matched" if clip_id in matches else "Unscanned" if self.audio is None else "Missing"
            missing += local == "Missing"
            if shown != "All" and shown != local and not (shown == "Liked" and clip.get("liked")):
                continue
            if query in " ".join([clip_id, *(str(value) for value in clip.values())]).casefold():
                self.tree.insert(
                    "", "end", iid=clip_id, values=(clip.get("title") or clip_id, clip.get("artist", ""), local)
                )
        if shown in ("All", "Unmatched"):
            for key, audio in self.unmatched.items():
                if query in f"{audio.path} {audio.clip_id or ''}".casefold():
                    self.tree.insert("", "end", iid=key, values=(audio.path.name, "", "Unmatched"))
        if selected and self.tree.exists(selected):
            self.tree.selection_set(selected)
            self.tree.focus(selected)
        self._show_details()
        if self.audio is not None:
            self.status.set(
                f"{len(matches):,} matched tracks, {missing:,} missing, {len(self.unmatched):,} unmatched files"
            )

    def _selected(self) -> str:
        return next(iter(self.tree.selection()), "")

    def _show_details(self, _: object = None) -> None:
        key = self._selected()
        lines = []
        if key in self.clips:
            clip = self.clips[key]
            lines.append(f"Clip ID  {key}")
            lines.extend(
                f"{field.replace('_', ' ').capitalize()}  {value}" for field, value in clip.items() if field != "lyrics"
            )
            lines.extend(str(path) for path in self.matches.get(key, []))
            if "lyrics" in clip:
                lines.extend(("", clip["lyrics"]))
        elif key in self.unmatched:
            audio = self.unmatched[key]
            lines = [
                str(audio.path),
                audio.problem
                or (
                    f"Clip {audio.clip_id} is absent from the catalogue." if audio.clip_id else "No Suno clip ID found."
                ),
            ]
        self.details.configure(state="normal")
        self.details.delete("1.0", "end")
        self.details.insert("1.0", "\n".join(lines))
        self.details.configure(state="disabled")

    def copy_id(self) -> None:
        key = self._selected()
        if key in self.clips:
            self.root.clipboard_clear()
            self.root.clipboard_append(key)
            self.status.set("Clip ID copied. Add a space and the ID before the matching audio filename extension.")

    def open_audio(self) -> None:
        paths = self.matches.get(self._selected(), [])
        if not paths:
            return
        path = paths[0]
        if len(paths) > 1:
            choice = filedialog.askopenfilename(
                parent=self.root,
                title="Choose a matched copy",
                initialdir=path.parent,
                initialfile=path.name,
            )
            if not choice or Path(choice) not in paths:
                return
            path = Path(choice)
        try:
            if sys.platform == "win32":
                os.startfile(path)
            else:
                subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)])
        except OSError as error:
            messagebox.showerror("Open audio", str(error), parent=self.root)

    def export_index(self) -> None:
        if self.folder is None:
            messagebox.showinfo("Local index", "Scan an audio folder first.", parent=self.root)
            return
        filename = filedialog.asksaveasfilename(
            parent=self.root,
            initialfile="sunatra-local.json",
            defaultextension=".json",
            filetypes=[("Local index JSON", "*.json")],
            title="Export local audio index",
        )
        if filename:
            if Path(filename).suffix.casefold() != ".json":
                messagebox.showerror("Local index", "Choose a filename ending in .json.", parent=self.root)
                return
            folder = self.folder

            def export() -> list[LocalAudio]:
                rows = scan_audio(folder)
                write_local_index(Path(filename), {item.clip_id for item in rows if item.clip_id is not None})
                return rows

            def complete(rows: list[LocalAudio]) -> None:
                self.audio = rows
                self._refresh()
                self.status.set(f"Saved {Path(filename).name} from a fresh scan of {len(rows):,} files.")

            self._background("Refreshing local audio index…", export, complete)

    def preview_tags(self) -> None:
        if self.audio is None or not self.clips:
            messagebox.showinfo("Preview tags", "Import Library JSON and scan an audio folder first.", parent=self.root)
            return
        rows, clips = self.audio, self.clips
        self._background("Preparing tag preview…", lambda: _preview(rows, clips), self._show_preview)

    def _show_preview(self, result: tuple[list[TagUpdate], list[str]]) -> None:
        updates, problems = result
        text = "\n\n".join(
            f"{update.audio.path}\n"
            + "\n".join(f"  {field.replace('_', ' ')}  {value}" for field, value in update.fields.items())
            for update in updates
        )
        if problems:
            text += "\n\nSkipped files\n" + "\n".join(problems)
        self._dialog(
            "Preview tags",
            f"{len(updates):,} files would change.\n\n" + text,
            ("Apply tags", lambda: self._apply_tags(updates)) if updates else None,
        )

    def _apply_tags(self, updates: list[TagUpdate]) -> None:
        self.stop.clear()
        self.cancel_button.configure(text="Stop after current file")
        self.cancel_button.state(["!disabled"])

        def complete(result: tuple[int, list[str]]) -> None:
            count, problems = result
            summary = f"Updated {count:,} of {len(updates):,} files."
            if self.stop.is_set():
                summary += " Tagging stopped."
            self.status.set(summary)
            if problems:
                self._dialog("Tagging results", summary + "\n\n" + "\n".join(problems))

        self._background("Writing verified tags…", lambda: _apply(updates, self.stop), complete)

    def _dialog(self, title: str, content: str, action: tuple[str, Callable] | None = None) -> None:
        window = tk.Toplevel(self.root)
        window.title(title)
        window.transient(self.root)
        window.geometry("750x520")
        window.columnconfigure(0, weight=1)
        window.rowconfigure(0, weight=1)
        box = tk.Text(window, wrap="word", padx=10, pady=10)
        box.grid(sticky="nsew")
        scrollbar = ttk.Scrollbar(window, command=box.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        box.configure(yscrollcommand=scrollbar.set)
        box.insert("1.0", content)
        box.configure(state="disabled")
        buttons = ttk.Frame(window, padding=8)
        buttons.grid(sticky="e")
        close = ttk.Button(buttons, text="Cancel" if action else "Close", command=window.destroy)
        close.pack(side="left")
        window.bind("<Escape>", lambda _: window.destroy())
        if action:
            label, callback = action

            def apply() -> None:
                window.destroy()
                callback()

            ttk.Button(buttons, text=label, command=apply).pack(side="left", padx=6)
        window.grab_set()
        close.focus_set()

    def show_guide(self) -> None:
        self._dialog("Start guide", GUIDE)


def main() -> None:
    root = tk.Tk()
    CatalogueWindow(root)
    root.mainloop()


if __name__ == "__main__":
    main()
