import os
import sys
import subprocess
import threading
from pathlib import Path
from tkinter import filedialog, messagebox
import customtkinter as ctk

ctk.set_appearance_mode("System")
ctk.set_default_color_theme("blue")


def get_tool_path(tool_name: str) -> str:
    """Szuka ffmpeg/ffprobe obok pliku .exe (Windows), a jeśli nie ma — w PATH."""
    if getattr(sys, "frozen", False):
        base_dir = Path(sys.executable).resolve().parent
    else:
        base_dir = Path(__file__).resolve().parent

    exe_name = f"{tool_name}.exe" if os.name == "nt" else tool_name
    local_bin = base_dir / exe_name
    if local_bin.is_file():
        return str(local_bin)
    return tool_name


def get_duration_seconds(ffprobe_bin: str, file_path: Path) -> float | None:
    cmd = [
        ffprobe_bin,
        "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(file_path),
    ]
    creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=True,
            creationflags=creationflags,
        )
        return float(result.stdout.strip())
    except (subprocess.SubprocessError, ValueError, FileNotFoundError):
        return None


def format_duration(seconds: float) -> str:
    total = int(round(seconds))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h > 0:
        return f"{h}h {m:02d}m {s:02d}s"
    return f"{m}m {s:02d}s"


class VideoSplitterApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("Video Splitter")
        self.geometry("620x460")
        self.minsize(560, 420)

        self.selected_files: list[Path] = []
        self.is_running = False

        self.build_ui()

    def build_ui(self):
        pad = {"padx": 20, "pady": 8}

        header = ctk.CTkLabel(
            self,
            text="Dzielenie plików wideo i audio",
            font=ctk.CTkFont(size=20, weight="bold"),
        )
        header.pack(pady=(20, 4))

        sub = ctk.CTkLabel(
            self,
            text="Bezstratne cięcie (-c copy) do podfolderu „pociete” obok pliku źródłowego.",
            text_color="gray",
        )
        sub.pack(pady=(0, 12))

        # Wybór plików
        btn_frame = ctk.CTkFrame(self, fg_color="transparent")
        btn_frame.pack(fill="x", **pad)

        self.btn_add = ctk.CTkButton(
            btn_frame,
            text="Wybierz pliki...",
            command=self.choose_files,
            width=160,
        )
        self.btn_add.pack(side="left")

        self.btn_clear = ctk.CTkButton(
            btn_frame,
            text="Wyczyść listę",
            command=self.clear_files,
            fg_color="gray40",
            hover_color="gray30",
            width=120,
        )
        self.btn_clear.pack(side="left", padx=(10, 0))

        # Długość segmentu
        seg_frame = ctk.CTkFrame(btn_frame, fg_color="transparent")
        seg_frame.pack(side="right")

        ctk.CTkLabel(seg_frame, text="Limit części (min):").pack(side="left", padx=(0, 6))
        self.entry_minutes = ctk.CTkEntry(seg_frame, width=60, justify="center")
        self.entry_minutes.insert(0, "59")
        self.entry_minutes.pack(side="left")

        # Pole listy / logu
        self.textbox = ctk.CTkTextbox(self, height=200, state="disabled")
        self.textbox.pack(fill="both", expand=True, **pad)

        # Pasek postępu i status
        self.progressbar = ctk.CTkProgressBar(self)
        self.progressbar.pack(fill="x", padx=20, pady=(4, 4))
        self.progressbar.set(0)

        self.status_label = ctk.CTkLabel(self, text="Gotowy.")
        self.status_label.pack(pady=(0, 6))

        # Start
        self.btn_start = ctk.CTkButton(
            self,
            text="Rozpocznij cięcie",
            command=self.start_processing,
            height=40,
            font=ctk.CTkFont(size=14, weight="bold"),
        )
        self.btn_start.pack(fill="x", padx=20, pady=(4, 20))

    def log(self, text: str):
        self.textbox.configure(state="normal")
        self.textbox.insert("end", text + "\n")
        self.textbox.see("end")
        self.textbox.configure(state="disabled")

    def choose_files(self):
        if self.is_running:
            return
        paths = filedialog.askopenfilenames(
            title="Wybierz pliki wideo lub audio",
            filetypes=[
                ("Wideo i audio", "*.mp4 *.mkv *.mov *.avi *.m4v *.mp3 *.m4a"),
                ("Wszystkie pliki", "*.*"),
            ],
        )
        if not paths:
            return
        for p in paths:
            path_obj = Path(p)
            if path_obj not in self.selected_files:
                self.selected_files.append(path_obj)
                self.log(f"+ {path_obj.name}")
        self.status_label.configure(text=f"Wybrano plików: {len(self.selected_files)}")

    def clear_files(self):
        if self.is_running:
            return
        self.selected_files.clear()
        self.textbox.configure(state="normal")
        self.textbox.delete("1.0", "end")
        self.textbox.configure(state="disabled")
        self.progressbar.set(0)
        self.status_label.configure(text="Gotowy.")

    def start_processing(self):
        if self.is_running:
            return
        if not self.selected_files:
            messagebox.showwarning("Brak plików", "Najpierw wybierz przynajmniej jeden plik.")
            return

        try:
            minutes = int(self.entry_minutes.get().strip())
            if minutes < 1:
                raise ValueError
        except ValueError:
            messagebox.showerror("Błędna wartość", "Limit części musi być dodatnią liczbą minut (np. 59).")
            return

        segment_seconds = minutes * 60
        self.is_running = True
        self.btn_start.configure(state="disabled")
        self.btn_add.configure(state="disabled")
        self.btn_clear.configure(state="disabled")
        self.progressbar.set(0)

        thread = threading.Thread(
            target=self.process_files,
            args=(list(self.selected_files), segment_seconds),
            daemon=True,
        )
        thread.start()

    def process_files(self, files: list[Path], segment_seconds: int):
        ffmpeg_bin = get_tool_path("ffmpeg")
        ffprobe_bin = get_tool_path("ffprobe")
        creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        total = len(files)
        errors = 0

        for idx, src in enumerate(files, start=1):
            self.after(0, lambda i=idx, t=total, n=src.name: self.status_label.configure(
                text=f"Przetwarzanie {i}/{t}: {n}"
            ))
            self.after(0, lambda n=src.name: self.log(f"\n--- [{idx}/{total}] {n} ---"))

            if not src.is_file():
                self.after(0, lambda: self.log("Błąd: plik nie istnieje."))
                errors += 1
                continue

            duration = get_duration_seconds(ffprobe_bin, src)
            if duration is not None:
                self.after(0, lambda d=duration: self.log(f"Czas trwania: {format_duration(d)}"))
                if duration <= segment_seconds:
                    self.after(0, lambda: self.log("Plik jest krótszy niż limit — pomijam cięcie."))
                    self.after(0, lambda v=idx / total: self.progressbar.set(v))
                    continue

            out_dir = src.parent / "pociete"
            out_dir.mkdir(exist_ok=True)
            out_pattern = str(out_dir / f"{src.stem}_cz%02d{src.suffix}")

            cmd = [
                ffmpeg_bin,
                "-hide_banner",
                "-loglevel", "error",
                "-i", str(src),
                "-c", "copy",
                "-map", "0",
                "-segment_time", str(segment_seconds),
                "-f", "segment",
                "-reset_timestamps", "1",
                out_pattern,
            ]

            try:
                subprocess.run(cmd, check=True, creationflags=creationflags)
                self.after(0, lambda d=out_dir: self.log(f"OK → zapisano w: {d}"))
            except FileNotFoundError:
                self.after(0, lambda: self.log("Błąd: nie znaleziono ffmpeg.exe!"))
                errors += 1
            except subprocess.CalledProcessError as e:
                self.after(0, lambda err=e: self.log(f"Błąd FFmpeg (kod {err.returncode})."))
                errors += 1

            self.after(0, lambda v=idx / total: self.progressbar.set(v))

        self.after(0, lambda e=errors: self.finish_processing(e))

    def finish_processing(self, errors: int):
        self.is_running = False
        self.btn_start.configure(state="normal")
        self.btn_add.configure(state="normal")
        self.btn_clear.configure(state="normal")
        if errors == 0:
            self.status_label.configure(text="Zakończono pomyślnie.")
            messagebox.showinfo("Gotowe", "Wszystkie pliki zostały przetworzone.")
        else:
            self.status_label.configure(text=f"Zakończono z błędami ({errors}).")
            messagebox.showwarning("Uwaga", f"Przetwarzanie zakończone, ale wystąpiło błędów: {errors}.")


if __name__ == "__main__":
    app = VideoSplitterApp()
    app.mainloop()
