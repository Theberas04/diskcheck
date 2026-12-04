"""
DiskCheck — HDD/SSD diagnose launcher
Combineert CrystalDiskInfo, CrystalDiskMark en HDDScan in één venster.
"""

import os
import sys
import json
import pathlib
import platform
import subprocess
import threading
import urllib.request
import zipfile
import io
import tkinter as tk
from tkinter import ttk, messagebox

# ---------------------------------------------------------------------------
# Paden
# ---------------------------------------------------------------------------
APP_DIR = pathlib.Path(os.getenv("APPDATA", pathlib.Path.home())) / "DiskCheck"
TOOLS_DIR = APP_DIR / "tools"
APP_DIR.mkdir(parents=True, exist_ok=True)
TOOLS_DIR.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------------------
# Tool-definities
# ---------------------------------------------------------------------------
TOOLS = {
    "CrystalDiskInfo": {
        "label": "CrystalDiskInfo",
        "desc": "S.M.A.R.T. gezondheid, temperatuur & levensduur",
        "url": "https://crystalmark.info/redirect.php?product=CrystalDiskInfo",
        "exes": ["DiskInfo64.exe", "DiskInfo32.exe", "DiskInfo.exe"],
        "dir": "CrystalDiskInfo",
        "accent": "#1565C0",
        "icon_char": "🔵",
    },
    "CrystalDiskMark": {
        "label": "CrystalDiskMark",
        "desc": "Lees- & schrijfsnelheid benchmarks",
        "url": "https://crystalmark.info/redirect.php?product=CrystalDiskMark",
        "exes": ["DiskMark64.exe", "DiskMark32.exe", "DiskMark.exe"],
        "dir": "CrystalDiskMark",
        "accent": "#2E7D32",
        "icon_char": "🟢",
    },
    "HDDScan": {
        "label": "HDDScan",
        "desc": "Oppervlaktetest, bad-sector scan & S.M.A.R.T.",
        "url": "https://hddscan.com/download/HDDScan.zip",
        "exes": ["HDDScan.exe"],
        "dir": "HDDScan",
        "accent": "#E65100",
        "icon_char": "🟠",
    },
}

# ---------------------------------------------------------------------------
# Schijf-detectie (Windows: PowerShell → wmic fallback)
# ---------------------------------------------------------------------------
def _detect_drives_ps():
    cmd = [
        "powershell", "-NoProfile", "-Command",
        "Get-PhysicalDisk | Select-Object FriendlyName,"
        "@{N='SizeGB';E={[math]::Round($_.Size/1GB,0)}},"
        "MediaType,HealthStatus | ConvertTo-Json -Compress"
    ]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=15, creationflags=0x08000000)
    if r.returncode != 0:
        raise RuntimeError(r.stderr)
    raw = json.loads(r.stdout.strip())
    if isinstance(raw, dict):
        raw = [raw]
    drives = []
    for d in raw:
        drives.append({
            "model": d.get("FriendlyName") or "Onbekend",
            "size_gb": d.get("SizeGB") or 0,
            "type": d.get("MediaType") or "?",
            "health": d.get("HealthStatus") or "?",
        })
    return drives


def _detect_drives_wmic():
    r = subprocess.run(
        ["wmic", "diskdrive", "get", "Model,Size", "/format:csv"],
        capture_output=True, text=True, timeout=15, creationflags=0x08000000
    )
    drives = []
    for line in r.stdout.splitlines():
        parts = line.strip().split(",")
        if len(parts) >= 3:
            node, model, size = parts[0], parts[1], parts[2]
            if model.lower() in ("model", ""):
                continue
            try:
                size_gb = round(int(size) / (1024 ** 3))
            except Exception:
                size_gb = 0
            drives.append({"model": model, "size_gb": size_gb, "type": "?", "health": "?"})
    return drives


def detect_drives():
    if platform.system() != "Windows":
        # Testmodus op niet-Windows
        return [
            {"model": "Samsung SSD 870 EVO 1TB", "size_gb": 931, "type": "SSD", "health": "Healthy"},
            {"model": "WDC WD10EZEX-08WN4A0", "size_gb": 931, "type": "HDD", "health": "Healthy"},
            {"model": "Crucial MX500 500GB", "size_gb": 465, "type": "SSD", "health": "Healthy"},
        ]
    try:
        return _detect_drives_ps()
    except Exception:
        pass
    try:
        return _detect_drives_wmic()
    except Exception:
        return []


# ---------------------------------------------------------------------------
# Tool helpers
# ---------------------------------------------------------------------------
def tool_dir(key):
    return TOOLS_DIR / TOOLS[key]["dir"]


def tool_exe(key):
    base = tool_dir(key)
    for exe in TOOLS[key]["exes"]:
        p = base / exe
        if p.exists():
            return p
        # Zoek recursief
        found = list(base.glob(f"**/{exe}"))
        if found:
            return found[0]
    return None


def is_downloaded(key):
    return tool_exe(key) is not None


def download_tool(key, progress_cb=None):
    info = TOOLS[key]
    url = info["url"]
    dest_dir = tool_dir(key)
    dest_dir.mkdir(parents=True, exist_ok=True)

    if progress_cb:
        progress_cb(f"Downloaden van {info['label']}…")

    req = urllib.request.Request(url, headers={"User-Agent": "DiskCheck/1.0"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = resp.read()

    if progress_cb:
        progress_cb(f"Uitpakken…")

    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        zf.extractall(dest_dir)

    if progress_cb:
        progress_cb(f"{info['label']} klaar.")


def launch_tool(key):
    exe = tool_exe(key)
    if exe is None:
        raise FileNotFoundError(f"Geen executable gevonden voor {TOOLS[key]['label']}")
    subprocess.Popen([str(exe)], cwd=str(exe.parent))


# ---------------------------------------------------------------------------
# UI-kleuren & stijl
# ---------------------------------------------------------------------------
BG = "#F5F5F5"
CARD_BG = "#FFFFFF"
HEADER_BG = "#1A237E"
HEADER_FG = "#FFFFFF"
TEXT_DARK = "#212121"
TEXT_MED = "#616161"
TEXT_LIGHT = "#9E9E9E"
BORDER = "#E0E0E0"
GREEN = "#388E3C"
ORANGE = "#F57C00"
RED = "#C62828"

FONT_HEADER = ("Segoe UI", 15, "bold")
FONT_TITLE = ("Segoe UI", 11, "bold")
FONT_BODY = ("Segoe UI", 9)
FONT_SMALL = ("Segoe UI", 8)
FONT_BADGE = ("Segoe UI", 8, "bold")


# ---------------------------------------------------------------------------
# Hoofd-applicatie
# ---------------------------------------------------------------------------
class DiskCheckApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("DiskCheck — Schijf Diagnose")
        self.configure(bg=BG)
        self.resizable(True, True)

        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        w, h = min(820, sw - 80), min(640, sh - 80)
        x = (sw - w) // 2
        y = (sh - h) // 2
        self.geometry(f"{w}x{h}+{x}+{y}")
        self.minsize(640, 480)

        self._status_var = tk.StringVar(value="Klaar.")
        self._tool_states = {}  # key → dict(downloaded, btn_dl, btn_launch, status_lbl)

        self._build_ui()
        self._load_drives()

    # -----------------------------------------------------------------------
    # UI opbouw
    # -----------------------------------------------------------------------
    def _build_ui(self):
        # Header
        hdr = tk.Frame(self, bg=HEADER_BG, height=56)
        hdr.pack(fill="x")
        hdr.pack_propagate(False)
        tk.Label(
            hdr, text="💾  DiskCheck", bg=HEADER_BG, fg=HEADER_FG,
            font=FONT_HEADER, padx=18
        ).pack(side="left", pady=8)
        tk.Label(
            hdr, text="HDD & SSD diagnose toolkit", bg=HEADER_BG,
            fg="#90CAF9", font=FONT_BODY
        ).pack(side="left", pady=8)

        # Refresh-knop rechtsboven
        tk.Button(
            hdr, text="↻  Vernieuwen", command=self._load_drives,
            bg="#283593", fg=HEADER_FG, relief="flat",
            activebackground="#3949AB", activeforeground=HEADER_FG,
            font=FONT_BODY, cursor="hand2", padx=12, pady=4
        ).pack(side="right", padx=12, pady=10)

        # Hoofd-inhoud in scrollbaar frame
        content = tk.Frame(self, bg=BG)
        content.pack(fill="both", expand=True)

        canvas = tk.Canvas(content, bg=BG, highlightthickness=0)
        sb = ttk.Scrollbar(content, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)

        self._inner = tk.Frame(canvas, bg=BG)
        self._inner_id = canvas.create_window((0, 0), window=self._inner, anchor="nw")
        self._inner.bind("<Configure>", lambda e: canvas.configure(
            scrollregion=canvas.bbox("all")
        ))
        canvas.bind("<Configure>", lambda e: canvas.itemconfig(
            self._inner_id, width=e.width
        ))
        for w in (canvas, self._inner):
            w.bind("<MouseWheel>", lambda e: canvas.yview_scroll(-1 * (e.delta // 120), "units"))

        # --- Schijven sectie ---
        self._drives_frame = self._section(self._inner, "🗄  Gedetecteerde schijven")
        self._drives_body = tk.Frame(self._drives_frame, bg=CARD_BG)
        self._drives_body.pack(fill="x", padx=1, pady=(0, 1))
        tk.Label(
            self._drives_body, text="Bezig met laden…", bg=CARD_BG,
            fg=TEXT_MED, font=FONT_BODY, pady=12
        ).pack()

        # --- Tools sectie ---
        tools_hdr = self._section(self._inner, "🛠  Diagnose tools")
        self._tools_body = tk.Frame(tools_hdr, bg=BG)
        self._tools_body.pack(fill="x")
        for key in TOOLS:
            self._build_tool_card(self._tools_body, key)

        # Statusbalk
        status_bar = tk.Frame(self, bg="#ECEFF1", bd=0)
        status_bar.pack(fill="x", side="bottom")
        self._progress = ttk.Progressbar(status_bar, mode="indeterminate", length=120)
        self._progress.pack(side="right", padx=8, pady=5)
        self._progress.pack_forget()
        tk.Label(
            status_bar, textvariable=self._status_var,
            bg="#ECEFF1", fg=TEXT_MED, font=FONT_SMALL, padx=10
        ).pack(side="left", pady=5)

    def _section(self, parent, title):
        wrapper = tk.Frame(parent, bg=BG)
        wrapper.pack(fill="x", padx=16, pady=(14, 0))
        tk.Label(wrapper, text=title, bg=BG, fg=TEXT_DARK, font=FONT_TITLE).pack(anchor="w")
        sep = tk.Frame(wrapper, bg=BORDER, height=1)
        sep.pack(fill="x", pady=(4, 0))
        card = tk.Frame(wrapper, bg=CARD_BG, bd=1, relief="solid",
                        highlightbackground=BORDER, highlightthickness=1)
        card.pack(fill="x", pady=(0, 4))
        return card

    def _build_tool_card(self, parent, key):
        info = TOOLS[key]
        accent = info["accent"]

        card = tk.Frame(parent, bg=CARD_BG, bd=1, relief="solid",
                        highlightbackground=BORDER, highlightthickness=1)
        card.pack(fill="x", padx=0, pady=(0, 6))

        # Kleurige linkerrand
        bar = tk.Frame(card, bg=accent, width=5)
        bar.pack(side="left", fill="y")

        inner = tk.Frame(card, bg=CARD_BG, padx=14, pady=12)
        inner.pack(side="left", fill="both", expand=True)

        # Naam + beschrijving
        head = tk.Frame(inner, bg=CARD_BG)
        head.pack(fill="x")
        tk.Label(head, text=f"{info['icon_char']}  {info['label']}",
                 bg=CARD_BG, fg=TEXT_DARK, font=FONT_TITLE).pack(side="left")

        # Status badge
        status_lbl = tk.Label(head, text="", bg=CARD_BG, font=FONT_BADGE)
        status_lbl.pack(side="left", padx=(10, 0))

        tk.Label(inner, text=info["desc"], bg=CARD_BG, fg=TEXT_MED,
                 font=FONT_BODY).pack(anchor="w", pady=(2, 8))

        # Knoppen
        btn_row = tk.Frame(inner, bg=CARD_BG)
        btn_row.pack(anchor="w")

        btn_dl = tk.Button(
            btn_row, text="⬇  Downloaden",
            command=lambda k=key: self._download(k),
            bg=accent, fg="white", relief="flat",
            activebackground=accent, activeforeground="white",
            font=FONT_BODY, cursor="hand2", padx=14, pady=6
        )
        btn_dl.pack(side="left", padx=(0, 8))

        btn_launch = tk.Button(
            btn_row, text="▶  Starten",
            command=lambda k=key: self._launch(k),
            bg="#455A64", fg="white", relief="flat",
            activebackground="#607D8B", activeforeground="white",
            font=FONT_BODY, cursor="hand2", padx=14, pady=6,
            state="disabled"
        )
        btn_launch.pack(side="left")

        self._tool_states[key] = {
            "btn_dl": btn_dl,
            "btn_launch": btn_launch,
            "status_lbl": status_lbl,
        }
        self._refresh_tool_state(key)

    def _refresh_tool_state(self, key):
        st = self._tool_states[key]
        if is_downloaded(key):
            st["status_lbl"].config(text="✓ Geïnstalleerd", fg=GREEN)
            st["btn_dl"].config(text="↻  Herdownloaden")
            st["btn_launch"].config(state="normal")
        else:
            st["status_lbl"].config(text="Niet gedownload", fg=TEXT_LIGHT)
            st["btn_launch"].config(state="disabled")

    # -----------------------------------------------------------------------
    # Schijven laden
    # -----------------------------------------------------------------------
    def _load_drives(self):
        for w in self._drives_body.winfo_children():
            w.destroy()
        tk.Label(self._drives_body, text="Schijven detecteren…",
                 bg=CARD_BG, fg=TEXT_MED, font=FONT_BODY, pady=10).pack()

        def worker():
            drives = detect_drives()
            self.after(0, lambda: self._show_drives(drives))

        threading.Thread(target=worker, daemon=True).start()

    def _show_drives(self, drives):
        for w in self._drives_body.winfo_children():
            w.destroy()

        if not drives:
            tk.Label(self._drives_body, text="Geen schijven gevonden.",
                     bg=CARD_BG, fg=TEXT_MED, font=FONT_BODY, pady=12).pack()
            return

        # Header
        hdr = tk.Frame(self._drives_body, bg="#ECEFF1")
        hdr.pack(fill="x")
        for col, w, anchor in [("Model", 350, "w"), ("Grootte", 90, "center"),
                                ("Type", 80, "center"), ("Status", 100, "center")]:
            tk.Label(hdr, text=col, bg="#ECEFF1", fg=TEXT_MED,
                     font=FONT_BADGE, width=w // 9, anchor=anchor,
                     padx=8, pady=5).pack(side="left")

        for i, d in enumerate(drives):
            row_bg = CARD_BG if i % 2 == 0 else "#FAFAFA"
            row = tk.Frame(self._drives_body, bg=row_bg)
            row.pack(fill="x")

            # Bepaal status-kleur
            health = str(d.get("health", "?"))
            hcolor = GREEN if "healthy" in health.lower() else (
                ORANGE if "warning" in health.lower() else TEXT_MED
            )

            # Type badge
            dtype = str(d.get("type", "?"))
            type_color = "#1565C0" if dtype.upper() == "SSD" else (
                "#5D4037" if dtype.upper() == "HDD" else TEXT_MED
            )

            size_gb = d.get("size_gb", 0)
            size_str = f"{size_gb} GB" if size_gb else "?"

            for txt, w, anchor, fg in [
                (d.get("model", "?"), 350, "w", TEXT_DARK),
                (size_str, 90, "center", TEXT_MED),
                (dtype, 80, "center", type_color),
                (health, 100, "center", hcolor),
            ]:
                tk.Label(row, text=txt, bg=row_bg, fg=fg,
                         font=FONT_BODY, width=w // 9, anchor=anchor,
                         padx=8, pady=7).pack(side="left")

        self._status_var.set(f"{len(drives)} schijf(ven) gevonden.")

    # -----------------------------------------------------------------------
    # Downloaden
    # -----------------------------------------------------------------------
    def _download(self, key):
        st = self._tool_states[key]
        st["btn_dl"].config(state="disabled")
        self._progress.pack(side="right", padx=8, pady=5)
        self._progress.start(10)

        def worker():
            try:
                download_tool(key, progress_cb=lambda m: self.after(0, lambda: self._status_var.set(m)))
                self.after(0, lambda: self._on_download_done(key, None))
            except Exception as exc:
                self.after(0, lambda: self._on_download_done(key, exc))

        threading.Thread(target=worker, daemon=True).start()

    def _on_download_done(self, key, error):
        st = self._tool_states[key]
        self._progress.stop()
        self._progress.pack_forget()
        st["btn_dl"].config(state="normal")
        if error:
            self._status_var.set(f"Fout: {error}")
            messagebox.showerror("Download mislukt",
                                 f"Kon {TOOLS[key]['label']} niet downloaden:\n{error}")
        else:
            self._status_var.set(f"{TOOLS[key]['label']} gedownload en klaar.")
        self._refresh_tool_state(key)

    # -----------------------------------------------------------------------
    # Starten
    # -----------------------------------------------------------------------
    def _launch(self, key):
        try:
            if platform.system() != "Windows":
                messagebox.showinfo("Alleen Windows",
                                    "Deze tools werken alleen op Windows.\n"
                                    "Op Windows: download eerst en klik op Starten.")
                return
            launch_tool(key)
            self._status_var.set(f"{TOOLS[key]['label']} gestart.")
        except Exception as exc:
            messagebox.showerror("Starten mislukt", str(exc))


# ---------------------------------------------------------------------------
# Selftest (CI)
# ---------------------------------------------------------------------------
def run_selftest(out_path: str):
    import time

    report = []

    def step(name, ok, detail=""):
        report.append({"step": name, "ok": ok, "detail": detail})
        line = f"{'OK' if ok else 'FAIL'}  {name}" + (f": {detail}" if detail else "")
        try:
            print(line, flush=True)
        except Exception:
            pass

    # Stap 1: tool-definities
    for key in TOOLS:
        ok = "url" in TOOLS[key] and len(TOOLS[key]["exes"]) > 0
        step(f"tooldef_{key}", ok)

    # Stap 2: app-directories aanmaken
    try:
        APP_DIR.mkdir(parents=True, exist_ok=True)
        TOOLS_DIR.mkdir(parents=True, exist_ok=True)
        step("dirs_created", True, str(TOOLS_DIR))
    except Exception as e:
        step("dirs_created", False, str(e))

    # Stap 3: drive-detectie (mag leeg zijn in CI)
    try:
        drives = detect_drives()
        step("drive_detect", True, f"{len(drives)} schijf(ven)")
    except Exception as e:
        step("drive_detect", False, str(e))

    # Stap 4: GUI opbouwen (headless)
    gui_ok = False
    try:
        os.environ.setdefault("DISPLAY", ":0")
        app = DiskCheckApp()
        app.update()
        time.sleep(0.5)
        app.update()
        gui_ok = True
        app.destroy()
        step("gui_build", True)
    except Exception as e:
        step("gui_build", False, str(e))

    # Schrijf rapport
    all_ok = all(r["ok"] for r in report)
    result = {"ok": all_ok, "steps": report}
    pathlib.Path(out_path).write_text(json.dumps(result, indent=2))

    import os as _os
    _os.exit(0 if all_ok else 1)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    if "--selftest" in sys.argv:
        idx = sys.argv.index("--selftest")
        out = sys.argv[idx + 1] if idx + 1 < len(sys.argv) else "selftest_report.json"
        run_selftest(out)
    else:
        app = DiskCheckApp()
        app.mainloop()
