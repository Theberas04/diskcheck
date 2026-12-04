"""
Werdens Schijf Diagnose
HDD/SSD diagnose launcher — combineert CrystalDiskInfo, CrystalDiskMark en HDDScan.
Werdens Media huisstijl.
"""

import os
import sys
import json
import pathlib
import platform
import subprocess
import threading
import tkinter as tk
from tkinter import ttk, messagebox

# ---------------------------------------------------------------------------
# Paden
# ---------------------------------------------------------------------------
if getattr(sys, "frozen", False):
    _BASE = pathlib.Path(sys.executable).parent
else:
    _BASE = pathlib.Path(__file__).parent

VENDOR_DIR = _BASE / "vendor"       # gebundelde tools (meegeleverd in ZIP)

TOOLS = {
    "CrystalDiskInfo": {
        "label": "CrystalDiskInfo",
        "desc": "S.M.A.R.T. gezondheid, temperatuur & levensduur",
        "exes": ["DiskInfo64.exe", "DiskInfo32.exe", "DiskInfo.exe"],
        "dir": "CrystalDiskInfo",
        "accent": "#2ea3f2",
    },
    "CrystalDiskMark": {
        "label": "CrystalDiskMark",
        "desc": "Lees- & schrijfsnelheid benchmarks",
        "exes": ["DiskMark64.exe", "DiskMark32.exe", "DiskMark.exe"],
        "dir": "CrystalDiskMark",
        "accent": "#1e73be",
    },
    "HDDScan": {
        "label": "HDDScan",
        "desc": "Oppervlaktetest & bad-sector scan",
        "exes": ["HDDScan.exe"],
        "dir": "HDDScan",
        "accent": "#5bafd6",
    },
}

# ---------------------------------------------------------------------------
# Schijf-detectie (Windows: PowerShell → wmic)
# ---------------------------------------------------------------------------
def _detect_drives_ps():
    cmd = [
        "powershell", "-NoProfile", "-Command",
        "Get-PhysicalDisk | Select-Object FriendlyName,"
        "@{N='SizeGB';E={[math]::Round($_.Size/1GB,0)}},"
        "MediaType,HealthStatus | ConvertTo-Json -Compress",
    ]
    r = subprocess.run(
        cmd, capture_output=True, text=True, timeout=15, creationflags=0x08000000
    )
    if r.returncode != 0:
        raise RuntimeError(r.stderr)
    raw = json.loads(r.stdout.strip())
    if isinstance(raw, dict):
        raw = [raw]
    return [
        {
            "model":   d.get("FriendlyName") or "Onbekend",
            "size_gb": d.get("SizeGB") or 0,
            "type":    str(d.get("MediaType")    or "?"),
            "health":  str(d.get("HealthStatus") or "?"),
        }
        for d in raw
    ]


def _detect_drives_wmic():
    r = subprocess.run(
        ["wmic", "diskdrive", "get", "Model,Size", "/format:csv"],
        capture_output=True, text=True, timeout=15, creationflags=0x08000000,
    )
    drives = []
    for line in r.stdout.splitlines():
        parts = line.strip().split(",")
        if len(parts) >= 3 and parts[1].lower() not in ("model", ""):
            try:
                size_gb = round(int(parts[2]) / (1024 ** 3))
            except Exception:
                size_gb = 0
            drives.append({"model": parts[1], "size_gb": size_gb, "type": "?", "health": "?"})
    return drives


def detect_drives():
    if platform.system() != "Windows":
        return [
            {"model": "Samsung SSD 870 EVO 1TB", "size_gb": 931,  "type": "SSD", "health": "Healthy"},
            {"model": "WDC WD10EZEX-08WN4A0",    "size_gb": 931,  "type": "HDD", "health": "Healthy"},
        ]
    for fn in (_detect_drives_ps, _detect_drives_wmic):
        try:
            result = fn()
            if result:
                return result
        except Exception:
            pass
    return []


# ---------------------------------------------------------------------------
# Tool helpers
# ---------------------------------------------------------------------------
def tool_exe(key):
    base = VENDOR_DIR / TOOLS[key]["dir"]
    for exe in TOOLS[key]["exes"]:
        p = base / exe
        if p.exists():
            return p
        found = list(base.glob(f"**/{exe}"))
        if found:
            return found[0]
    return None


def launch_tool(key):
    exe = tool_exe(key)
    if exe is None:
        raise FileNotFoundError(
            f"{TOOLS[key]['label']} niet gevonden in {VENDOR_DIR / TOOLS[key]['dir']}"
        )
    subprocess.Popen([str(exe)], cwd=str(exe.parent))


# ---------------------------------------------------------------------------
# Werdens Media kleurpalet
# ---------------------------------------------------------------------------
WM_BG     = "#f4f7fb"
WM_CARD   = "#ffffff"
WM_LINE   = "#e3eaf4"
WM_TEXT   = "#0f172a"
WM_MUTED  = "#64748b"
WM_ACCENT = "#2ea3f2"
WM_DEEP   = "#1e73be"
WM_GREEN  = "#16a34a"
WM_ORANGE = "#ea580c"

FONT_HEAD  = ("Segoe UI", 14, "bold")
FONT_TITLE = ("Segoe UI", 11, "bold")
FONT_BODY  = ("Segoe UI", 10)
FONT_SMALL = ("Segoe UI",  9)
FONT_BADGE = ("Segoe UI",  9, "bold")


def _logo_image(size=38):
    logo_path = _BASE / "branding" / "werdens-media-logo.png"
    if not logo_path.exists():
        return None
    try:
        from PIL import Image, ImageTk
        img = Image.open(logo_path).convert("RGBA")
        img = img.resize((size, size), Image.LANCZOS)
        return ImageTk.PhotoImage(img)
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Hoofd-applicatie
# ---------------------------------------------------------------------------
class WerdensSchijfDiagnose(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Werdens Schijf Diagnose")
        self.configure(bg=WM_BG)
        self.resizable(True, True)

        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        w, h = min(820, sw - 80), min(640, sh - 80)
        self.geometry(f"{w}x{h}+{(sw-w)//2}+{(sh-h)//2}")
        self.minsize(640, 480)

        self._status_var = tk.StringVar(value="Gereed.")
        self._logo_ref   = None

        self._build_ui()
        self._load_drives()

    # -----------------------------------------------------------------------
    def _build_ui(self):
        self._build_header()
        self._build_scroll_area()
        self._build_statusbar()

    def _build_header(self):
        hdr = tk.Canvas(self, height=60, highlightthickness=0)
        hdr.pack(fill="x")

        def _draw(evt=None):
            hdr.delete("all")
            w = hdr.winfo_width() or 820
            # Gradient #5ff0e8 → #2ea3f2 → #1e73be
            steps = 50
            stops = [
                (0.0,  0x5f, 0xf0, 0xe8),
                (0.5,  0x2e, 0xa3, 0xf2),
                (1.0,  0x1e, 0x73, 0xbe),
            ]
            for i in range(steps):
                t = i / (steps - 1)
                if t <= 0.5:
                    t2 = t / 0.5
                    r1, g1, b1 = stops[0][1], stops[0][2], stops[0][3]
                    r2, g2, b2 = stops[1][1], stops[1][2], stops[1][3]
                else:
                    t2 = (t - 0.5) / 0.5
                    r1, g1, b1 = stops[1][1], stops[1][2], stops[1][3]
                    r2, g2, b2 = stops[2][1], stops[2][2], stops[2][3]
                r = int(r1 + t2 * (r2 - r1))
                g = int(g1 + t2 * (g2 - g1))
                b = int(b1 + t2 * (b2 - b1))
                x0 = int(w * i / steps)
                x1 = int(w * (i + 1) / steps) + 1
                hdr.create_rectangle(x0, 0, x1, 60, fill=f"#{r:02x}{g:02x}{b:02x}", outline="")

            if self._logo_ref is None:
                self._logo_ref = _logo_image(38)
            lx = 14
            if self._logo_ref:
                hdr.create_image(lx, 30, anchor="w", image=self._logo_ref)
                lx += 48
            hdr.create_text(lx, 30, anchor="w", text="Werdens Schijf Diagnose",
                            font=FONT_HEAD, fill="white")
            hdr.create_text(w - 14, 30, anchor="e",
                            text="HDD & SSD diagnose toolkit",
                            font=FONT_SMALL, fill="#d0f4ff")

        hdr.bind("<Configure>", _draw)
        self.after(50, _draw)

    def _build_scroll_area(self):
        wrap = tk.Frame(self, bg=WM_BG)
        wrap.pack(fill="both", expand=True)

        canvas = tk.Canvas(wrap, bg=WM_BG, highlightthickness=0)
        sb     = ttk.Scrollbar(wrap, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)

        inner = tk.Frame(canvas, bg=WM_BG)
        win   = canvas.create_window((0, 0), window=inner, anchor="nw")
        inner.bind("<Configure>",
                   lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>",
                    lambda e: canvas.itemconfig(win, width=e.width))
        for wid in (canvas, inner):
            wid.bind("<MouseWheel>",
                     lambda e: canvas.yview_scroll(-1 * (e.delta // 120), "units"))

        # Schijven-sectie
        drv_card = self._section(inner, "Gedetecteerde schijven")
        self._drives_body = tk.Frame(drv_card, bg=WM_CARD)
        self._drives_body.pack(fill="x")
        tk.Label(self._drives_body, text="Schijven laden…",
                 bg=WM_CARD, fg=WM_MUTED, font=FONT_BODY, pady=12).pack()

        # Tools-sectie
        tools_card = self._section(inner, "Diagnose tools")
        for key in TOOLS:
            self._build_tool_card(tools_card, key)

        # Vernieuwen
        btn_row = tk.Frame(inner, bg=WM_BG)
        btn_row.pack(fill="x", padx=16, pady=(0, 16))
        tk.Button(
            btn_row, text="↻  Schijven vernieuwen",
            command=self._load_drives,
            bg=WM_LINE, fg=WM_TEXT, relief="flat",
            activebackground=WM_ACCENT, activeforeground="white",
            font=FONT_BODY, cursor="hand2", padx=16, pady=7,
        ).pack(side="left")

    def _section(self, parent, title):
        wrapper = tk.Frame(parent, bg=WM_BG)
        wrapper.pack(fill="x", padx=16, pady=(14, 0))
        head = tk.Frame(wrapper, bg=WM_BG)
        head.pack(fill="x", pady=(0, 6))
        tk.Frame(head, bg=WM_ACCENT, width=4, height=18).pack(side="left", padx=(0, 8))
        tk.Label(head, text=title, bg=WM_BG, fg=WM_TEXT, font=FONT_TITLE).pack(side="left")
        card = tk.Frame(wrapper, bg=WM_CARD, bd=1, relief="solid",
                        highlightbackground=WM_LINE, highlightthickness=1)
        card.pack(fill="x")
        return card

    def _build_tool_card(self, parent, key):
        info   = TOOLS[key]
        accent = info["accent"]

        card = tk.Frame(parent, bg=WM_CARD)
        card.pack(fill="x")
        if key != list(TOOLS.keys())[0]:
            tk.Frame(card, bg=WM_LINE, height=1).pack(fill="x")

        body = tk.Frame(card, bg=WM_CARD, padx=16, pady=12)
        body.pack(fill="x")

        bar = tk.Frame(body, bg=accent, width=4)
        bar.pack(side="left", fill="y", padx=(0, 14))

        content = tk.Frame(body, bg=WM_CARD)
        content.pack(side="left", fill="both", expand=True)

        head = tk.Frame(content, bg=WM_CARD)
        head.pack(fill="x")
        tk.Label(head, text=info["label"], bg=WM_CARD, fg=WM_TEXT,
                 font=FONT_TITLE).pack(side="left")

        ok       = tool_exe(key) is not None
        chip_bg  = "#dcfce7" if ok else "#fef2f2"
        chip_fg  = WM_GREEN  if ok else WM_ORANGE
        chip_txt = "✓ Meegeleverd" if ok else "Niet gevonden"
        tk.Label(head, text=chip_txt, bg=chip_bg, fg=chip_fg,
                 font=FONT_BADGE, padx=8, pady=2).pack(side="left", padx=(10, 0))

        tk.Label(content, text=info["desc"], bg=WM_CARD, fg=WM_MUTED,
                 font=FONT_BODY).pack(anchor="w", pady=(3, 10))

        tk.Button(
            content, text="▶  Starten",
            command=lambda k=key: self._launch(k),
            bg=accent, fg="white", relief="flat",
            activebackground=WM_DEEP, activeforeground="white",
            font=FONT_BODY, cursor="hand2", padx=18, pady=7,
            state="normal" if ok else "disabled",
        ).pack(side="left")

    def _build_statusbar(self):
        tk.Frame(self, bg=WM_LINE, height=1).pack(fill="x")
        bar = tk.Frame(self, bg=WM_CARD)
        bar.pack(fill="x", side="bottom")
        tk.Label(bar, textvariable=self._status_var,
                 bg=WM_CARD, fg=WM_MUTED, font=FONT_SMALL, padx=12, pady=6).pack(side="left")
        tk.Label(bar, text="Werdens Media", bg=WM_CARD, fg=WM_LINE,
                 font=FONT_SMALL, padx=12).pack(side="right")

    # -----------------------------------------------------------------------
    def _load_drives(self):
        for wid in self._drives_body.winfo_children():
            wid.destroy()
        tk.Label(self._drives_body, text="Schijven detecteren…",
                 bg=WM_CARD, fg=WM_MUTED, font=FONT_BODY, pady=10).pack()

        def _worker():
            drives = detect_drives()
            self.after(0, lambda: self._show_drives(drives))
        threading.Thread(target=_worker, daemon=True).start()

    def _show_drives(self, drives):
        for wid in self._drives_body.winfo_children():
            wid.destroy()

        if not drives:
            tk.Label(self._drives_body, text="Geen schijven gevonden.",
                     bg=WM_CARD, fg=WM_MUTED, font=FONT_BODY, pady=12).pack()
            self._status_var.set("Geen schijven gevonden.")
            return

        hdr = tk.Frame(self._drives_body, bg="#f8fafc")
        hdr.pack(fill="x")
        for txt, exp in [("Model", True), ("Grootte", False), ("Type", False), ("Status", False)]:
            tk.Label(hdr, text=txt, bg="#f8fafc", fg=WM_MUTED,
                     font=FONT_BADGE, padx=14, pady=6,
                     anchor="w" if exp else "center",
                     width=0 if exp else 10).pack(
                side="left", fill="x" if exp else None, expand=exp)

        for i, d in enumerate(drives):
            bg = WM_CARD if i % 2 == 0 else "#fafcff"
            row = tk.Frame(self._drives_body, bg=bg)
            row.pack(fill="x")
            tk.Frame(row, bg=WM_LINE, height=1).pack(fill="x")
            inner = tk.Frame(row, bg=bg)
            inner.pack(fill="x")

            health = str(d.get("health", "?"))
            hcolor = WM_GREEN if "healthy" in health.lower() else WM_ORANGE
            dtype  = str(d.get("type", "?"))
            tcolor = WM_ACCENT if dtype.upper() == "SSD" else (WM_DEEP if dtype.upper() == "HDD" else WM_MUTED)
            size_s = f"{d.get('size_gb', 0)} GB" if d.get("size_gb") else "?"

            tk.Label(inner, text=d.get("model", "?"), bg=bg, fg=WM_TEXT,
                     font=FONT_BODY, padx=14, pady=8, anchor="w").pack(side="left", fill="x", expand=True)
            for txt, fg in [(size_s, WM_MUTED), (dtype, tcolor), (health, hcolor)]:
                tk.Label(inner, text=txt, bg=bg, fg=fg,
                         font=FONT_BODY, padx=14, pady=8, anchor="center", width=10).pack(side="left")

        self._status_var.set(f"{len(drives)} schijf(ven) gevonden.")

    def _launch(self, key):
        if platform.system() != "Windows":
            messagebox.showinfo("Alleen Windows",
                                "Deze tools werken uitsluitend op Windows.\n"
                                "Open DiskCheck.exe op uw Windows-pc.")
            return
        try:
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

    for key in TOOLS:
        step(f"tooldef_{key}", bool(TOOLS[key]["exes"]))

    for key in TOOLS:
        ok = tool_exe(key) is not None
        step(f"vendor_{key}", ok, str(VENDOR_DIR / TOOLS[key]["dir"]))

    try:
        drives = detect_drives()
        step("drive_detect", True, f"{len(drives)} schijf(ven)")
    except Exception as e:
        step("drive_detect", False, str(e))

    try:
        app = WerdensSchijfDiagnose()
        app.update()
        time.sleep(0.5)
        app.update()
        app.destroy()
        step("gui_build", True)
    except Exception as e:
        step("gui_build", False, str(e))

    all_ok = all(r["ok"] for r in report)
    pathlib.Path(out_path).write_text(json.dumps({"ok": all_ok, "steps": report}, indent=2))
    os._exit(0 if all_ok else 1)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    if "--selftest" in sys.argv:
        idx = sys.argv.index("--selftest")
        out = sys.argv[idx + 1] if idx + 1 < len(sys.argv) else "selftest_report.json"
        run_selftest(out)
    else:
        app = WerdensSchijfDiagnose()
        app.mainloop()
