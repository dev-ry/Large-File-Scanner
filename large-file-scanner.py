import csv
import os
import sys
import threading
import subprocess
from datetime import datetime
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

# Optional: Pillow for image thumbnails and badges
try:
    from PIL import Image, ImageTk, ImageOps, ImageDraw, ImageFont
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

# Optional: send2trash for safe Recycle Bin deletion
try:
    from send2trash import send2trash
    HAS_SEND2TRASH = True
except ImportError:
    HAS_SEND2TRASH = False

GENERIC_ICONS = {}


class LargeFileScannerApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Large File Scanner with Previews")
        self.root.geometry("1050x650")
        self.root.minsize(850, 500)

        self.results = []
        self.stop_event = threading.Event()
        self.scanning = False
        self.thumbnail_refs = {}

        self._build_ui()

    def _build_ui(self):
        self.style = ttk.Style()
        self.style.theme_use("vista" if os.name == "nt" else "clam")
        self.style.configure("Treeview", rowheight=50)

        # --- Top Controls Frame ---
        top_frame = ttk.Frame(self.root, padding=10)
        top_frame.pack(fill=tk.X)

        ttk.Label(top_frame, text="Folder:").pack(side=tk.LEFT)

        self.folder_var = tk.StringVar(value=os.getcwd())
        self.folder_entry = ttk.Entry(top_frame, textvariable=self.folder_var)
        self.folder_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(5, 5))

        ttk.Button(top_frame, text="Browse...", command=self.browse_folder).pack(side=tk.LEFT, padx=(0, 10))

        ttk.Label(top_frame, text="Min Size (MB):").pack(side=tk.LEFT)
        self.size_var = tk.StringVar(value="600")
        self.size_entry = ttk.Entry(top_frame, textvariable=self.size_var, width=8)
        self.size_entry.pack(side=tk.LEFT, padx=(5, 10))

        self.scan_btn = ttk.Button(top_frame, text="Start Scan", command=self.toggle_scan)
        self.scan_btn.pack(side=tk.LEFT, padx=(0, 5))

        self.delete_btn = ttk.Button(top_frame, text="Delete Selected", command=self.delete_selected, state=tk.DISABLED)
        self.delete_btn.pack(side=tk.LEFT, padx=(0, 5))

        self.export_btn = ttk.Button(top_frame, text="Export CSV", command=self.export_csv, state=tk.DISABLED)
        self.export_btn.pack(side=tk.LEFT)

        # Informational hint
        delete_mode = "Recycle Bin" if HAS_SEND2TRASH else "Permanent Delete (install send2trash for Recycle Bin)"
        hint_lbl = ttk.Label(
            self.root,
            text=f"Tip: Double-click to open | Right-click or press Delete to remove  •  Delete mode: {delete_mode}",
            foreground="gray",
        )
        hint_lbl.pack(anchor="w", padx=15, pady=(0, 5))

        # --- Table Frame ---
        table_frame = ttk.Frame(self.root, padding=(10, 0, 10, 10))
        table_frame.pack(fill=tk.BOTH, expand=True)

        columns = ("size_mb", "modified", "path")
        self.tree = ttk.Treeview(table_frame, columns=columns, show="tree headings", selectmode="browse")

        self.tree.heading("#0", text="Preview (Double-click to open)", anchor=tk.W)
        self.tree.heading("size_mb", text="Size (MB)", anchor=tk.E)
        self.tree.heading("modified", text="Last Modified", anchor=tk.CENTER)
        self.tree.heading("path", text="Full Path", anchor=tk.W)

        self.tree.column("#0", width=220, stretch=False, anchor=tk.W)
        self.tree.column("size_mb", width=100, stretch=False, anchor=tk.E)
        self.tree.column("modified", width=150, stretch=False, anchor=tk.CENTER)
        self.tree.column("path", width=550, anchor=tk.W)

        y_scroll = ttk.Scrollbar(table_frame, orient=tk.VERTICAL, command=self.tree.yview)
        x_scroll = ttk.Scrollbar(table_frame, orient=tk.HORIZONTAL, command=self.tree.xview)
        self.tree.configure(yscrollcommand=y_scroll.set, xscrollcommand=x_scroll.set)

        self.tree.grid(row=0, column=0, sticky="nsew")
        y_scroll.grid(row=0, column=1, sticky="ns")
        x_scroll.grid(row=1, column=0, sticky="ew")

        table_frame.rowconfigure(0, weight=1)
        table_frame.columnconfigure(0, weight=1)

        # Bindings
        self.tree.bind("<Double-1>", self.open_file)
        self.tree.bind("<<TreeviewSelect>>", self._on_selection_change)
        self.tree.bind("<Button-3>", self._show_context_menu)
        self.tree.bind("<Delete>", lambda event: self.delete_selected())

        # Right-click context menu
        self.context_menu = tk.Menu(self.root, tearoff=0)
        self.context_menu.add_command(label="Open File", command=self.open_selected)
        self.context_menu.add_command(label="Open Containing Folder", command=self.open_containing_folder)
        self.context_menu.add_separator()
        self.context_menu.add_command(
            label="Move to Recycle Bin" if HAS_SEND2TRASH else "Delete Permanently",
            command=self.delete_selected,
        )

        # --- Bottom Status Bar ---
        status_frame = ttk.Frame(self.root, padding=(10, 0, 10, 10))
        status_frame.pack(fill=tk.X)

        self.status_var = tk.StringVar(value="Ready.")
        ttk.Label(status_frame, textvariable=self.status_var).pack(side=tk.LEFT)

        self.progress = ttk.Progressbar(status_frame, mode="indeterminate", length=180)
        self.progress.pack(side=tk.RIGHT)

    def _on_selection_change(self, event=None):
        has_selection = bool(self.tree.selection())
        self.delete_btn.config(state=tk.NORMAL if has_selection else tk.DISABLED)

    def _show_context_menu(self, event):
        item_id = self.tree.identify_row(event.y)
        if item_id:
            self.tree.selection_set(item_id)
            self.context_menu.tk_popup(event.x_root, event.y_root)

    def _get_selected_item(self):
        selection = self.tree.selection()
        if not selection:
            return None, None
        item_id = selection[0]
        values = self.tree.item(item_id, "values")
        if not values or len(values) < 3:
            return None, None
        return item_id, values[2]

    def browse_folder(self):
        selected = filedialog.askdirectory(initialdir=self.folder_var.get() or os.getcwd())
        if selected:
            self.folder_var.set(selected)

    def toggle_scan(self):
        if self.scanning:
            self.stop_event.set()
            self.status_var.set("Stopping scan...")
            return

        folder = self.folder_var.get().strip()
        if not os.path.isdir(folder):
            messagebox.showerror("Invalid Folder", "Please select a valid directory to scan.")
            return

        try:
            min_mb = float(self.size_var.get().strip())
            if min_mb < 0:
                raise ValueError
        except ValueError:
            messagebox.showerror("Invalid Size", "Please enter a valid positive number for Min Size (MB).")
            return

        self.results.clear()
        self.thumbnail_refs.clear()
        for row in self.tree.get_children():
            self.tree.delete(row)

        self.scanning = True
        self.stop_event.clear()
        self.scan_btn.config(text="Cancel Scan")
        self.delete_btn.config(state=tk.DISABLED)
        self.export_btn.config(state=tk.DISABLED)
        self.progress.start(10)
        self.status_var.set(f"Scanning {folder}...")

        thread = threading.Thread(
            target=self._scan_worker,
            args=(folder, min_mb * 1024 * 1024),
            daemon=True,
        )
        thread.start()

    def generate_thumbnail(self, filepath):
        ext = os.path.splitext(filepath)[1].lower()
        thumb_size = (40, 40)

        if HAS_PIL and ext in (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tiff", ".webp"):
            try:
                with Image.open(filepath) as img:
                    img_thumb = ImageOps.fit(img, thumb_size, Image.Resampling.LANCZOS)
                    return ImageTk.PhotoImage(img_thumb)
            except Exception:
                pass

        if HAS_PIL:
            try:
                badge = Image.new("RGBA", thumb_size, "#e1e1e1")
                draw = ImageDraw.Draw(badge)

                color = "#333333"
                if ext in (".mp4", ".mkv", ".avi", ".mov"):
                    color = "#d32f2f"
                elif ext in (".zip", ".rar", ".7z", ".tar"):
                    color = "#fbc02d"
                elif ext in (".iso", ".img", ".vmdk"):
                    color = "#0288d1"
                elif ext in (".exe", ".msi", ".bat"):
                    color = "#388e3c"
                elif ext in (".dat", ".sys", ".db"):
                    color = "#7b1fa2"

                draw.rounded_rectangle([2, 2, 38, 38], radius=5, fill=color)
                ext_str = ext[1:4].upper() if len(ext) > 1 else "FILE"

                try:
                    font = ImageFont.load_default()
                    draw.text((20, 20), ext_str, fill="white", font=font, anchor="mm")
                except Exception:
                    draw.text((8, 14), ext_str, fill="white")

                return ImageTk.PhotoImage(badge)
            except Exception:
                pass

        badge_name = ext[1:].upper() if len(ext) > 1 else "FILE"
        if badge_name not in GENERIC_ICONS:
            p = tk.PhotoImage(width=40, height=40)
            p.put("#cccccc", to=(0, 0, 39, 39))
            GENERIC_ICONS[badge_name] = p
        return GENERIC_ICONS[badge_name]

    def _scan_worker(self, folder, threshold_bytes):
        found = []
        scanned_count = 0

        for root_dir, _, files in os.walk(folder):
            if self.stop_event.is_set():
                break

            for filename in files:
                if self.stop_event.is_set():
                    break

                full_path = os.path.join(root_dir, filename)
                scanned_count += 1

                try:
                    stat = os.stat(full_path)
                    if stat.st_size > threshold_bytes:
                        size_mb = round(stat.st_size / (1024 * 1024), 2)
                        modified = datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
                        found.append((size_mb, modified, full_path))
                except OSError:
                    continue

                if scanned_count % 300 == 0:
                    self.root.after(0, self.status_var.set, f"Scanned {scanned_count:,} files | Found {len(found)}...")

        found.sort(key=lambda x: x[0], reverse=True)
        self.root.after(0, self._scan_complete, found, scanned_count, self.stop_event.is_set())

    def _scan_complete(self, found, scanned_count, was_cancelled):
        self.results = found

        for size_mb, modified, filepath in self.results:
            filename = os.path.basename(filepath)
            thumb = self.generate_thumbnail(filepath)
            self.thumbnail_refs[filepath] = thumb

            self.tree.insert(
                "",
                tk.END,
                text=f"  {filename}",
                image=thumb,
                values=(f"{size_mb:,.2f}", modified, filepath),
            )

        self.progress.stop()
        self.scanning = False
        self.scan_btn.config(text="Start Scan")

        if self.results:
            self.export_btn.config(state=tk.NORMAL)

        status_prefix = "Scan cancelled." if was_cancelled else "Scan complete."
        self.status_var.set(
            f"{status_prefix} Checked {scanned_count:,} files — found {len(self.results)} over {self.size_var.get()} MB."
        )

    def _launch_path(self, filepath):
        if not os.path.exists(filepath):
            messagebox.showerror("File Not Found", "The file could not be accessed. It may have been moved or deleted.")
            return
        try:
            if os.name == "nt":
                os.startfile(filepath)
            elif sys.platform == "darwin":
                subprocess.call(("open", filepath))
            else:
                subprocess.call(("xdg-open", filepath))
            self.status_var.set(f"Opened: {os.path.basename(filepath)}")
        except Exception as e:
            messagebox.showerror("Error Opening File", f"Unable to launch this file:\n{e}")

    def open_file(self, event):
        item_id = self.tree.identify_row(event.y)
        if not item_id:
            return
        values = self.tree.item(item_id, "values")
        if values and len(values) >= 3:
            self._launch_path(values[2])

    def open_selected(self):
        _, filepath = self._get_selected_item()
        if filepath:
            self._launch_path(filepath)

    def open_containing_folder(self):
        _, filepath = self._get_selected_item()
        if not filepath or not os.path.exists(filepath):
            messagebox.showerror("File Not Found", "The file no longer exists on disk.")
            return
        if os.name == "nt":
            subprocess.Popen(["explorer", "/select,", os.path.normpath(filepath)])
        else:
            self._launch_path(os.path.dirname(filepath))

    def delete_selected(self):
        item_id, filepath = self._get_selected_item()
        if not item_id or not filepath:
            return

        if not os.path.exists(filepath):
            messagebox.showwarning("Already Missing", "This file no longer exists on disk. Removing it from the list.")
            self._remove_row(item_id, filepath)
            return

        if HAS_SEND2TRASH:
            title = "Move to Recycle Bin"
            prompt = f"Move this file to the Recycle Bin?\n\n{filepath}"
        else:
            title = "Confirm Permanent Delete"
            prompt = (
                "WARNING: This will PERMANENTLY delete the file (it will NOT go to the Recycle Bin).\n\n"
                f"{filepath}\n\nAre you sure you want to continue?"
            )

        if not messagebox.askyesno(title, prompt, icon="warning"):
            return

        try:
            if HAS_SEND2TRASH:
                send2trash(os.path.normpath(filepath))
                action_text = "Moved to Recycle Bin"
            else:
                os.remove(filepath)
                action_text = "Permanently deleted"

            self._remove_row(item_id, filepath)
            self.status_var.set(f"{action_text}: {os.path.basename(filepath)}")
        except PermissionError:
            messagebox.showerror("Permission Denied", f"Cannot delete file (it may be open or locked by Windows):\n\n{filepath}")
        except OSError as e:
            messagebox.showerror("Delete Failed", f"Could not delete file:\n{e}")

    def _remove_row(self, item_id, filepath):
        self.tree.delete(item_id)
        self.thumbnail_refs.pop(filepath, None)
        self.results = [r for r in self.results if r[2] != filepath]
        self.delete_btn.config(state=tk.DISABLED)
        if not self.results:
            self.export_btn.config(state=tk.DISABLED)

    def export_csv(self):
        if not self.results:
            return

        file_path = filedialog.asksaveasfilename(
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")],
            initialfile="LargeFiles.csv",
            title="Save Results as CSV",
        )
        if not file_path:
            return

        try:
            with open(file_path, mode="w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(["Size_MB", "LastModified", "FullName"])
                writer.writerows(self.results)
            messagebox.showinfo("Export Complete", f"Saved {len(self.results)} records to:\n{file_path}")
        except OSError as e:
            messagebox.showerror("Export Failed", f"Could not save CSV file:\n{e}")


if __name__ == "__main__":
    root = tk.Tk()
    app = LargeFileScannerApp(root)
    root.mainloop()