"""
Werdens Schijf Diagnose — Volledig geïntegreerde HDD/SSD diagnose
S.M.A.R.T. health, snelheidstest en oppervlaktetest in één venster.
Geen externe tools nodig — alles zit in de app.
"""

import os, sys, json, time, random, threading, pathlib, subprocess, platform
import tkinter as tk
from tkinter import ttk, messagebox

if getattr(sys, "frozen", False):
    _BASE = pathlib.Path(sys.executable).parent
else:
    _BASE = pathlib.Path(__file__).parent

IS_WIN = platform.system() == "Windows"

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
WM_RED    = "#dc2626"
WM_YELLOW = "#ca8a04"
WM_SCAN_GOOD   = "#22c55e"
WM_SCAN_SLOW   = "#f59e0b"
WM_SCAN_ERROR  = "#ef4444"
WM_SCAN_UNSEEN = "#e2e8f0"

FONT_HEAD  = ("Segoe UI", 14, "bold")
FONT_TITLE = ("Segoe UI", 11, "bold")
FONT_BODY  = ("Segoe UI", 10)
FONT_SMALL = ("Segoe UI",  9)
FONT_BADGE = ("Segoe UI",  9, "bold")
FONT_BIG   = ("Segoe UI", 20, "bold")

# ---------------------------------------------------------------------------
# Schijf-data via PowerShell (Get-PhysicalDisk + Get-StorageReliabilityCounter)
# ---------------------------------------------------------------------------
_DRIVE_PS = r"""
$disks = Get-PhysicalDisk
$result = @()
foreach ($disk in $disks) {
    try { $rel = $disk | Get-StorageReliabilityCounter } catch { $rel = $null }
    $result += [PSCustomObject]@{
        Index        = [int]$disk.DeviceId
        Name         = $disk.FriendlyName
        Serial       = $disk.SerialNumber
        Type         = "$($disk.MediaType)"
        SizeGB       = [math]::Round($disk.Size/1GB, 0)
        Health       = "$($disk.HealthStatus)"
        Temp         = if($rel -and $rel.Temperature)      { [int]$rel.Temperature }      else { $null }
        TempMax      = if($rel -and $rel.TemperatureMax)   { [int]$rel.TemperatureMax }   else { $null }
        Wear         = if($rel -and $rel.Wear -ne $null)   { [int]$rel.Wear }             else { $null }
        PowerOnHours = if($rel -and $rel.PowerOnHours)     { [int]$rel.PowerOnHours }     else { $null }
        ReadErrors   = if($rel -and $rel.ReadErrorsTotal)  { [int]$rel.ReadErrorsTotal }  else { 0 }
        WriteErrors  = if($rel -and $rel.WriteErrorsTotal) { [int]$rel.WriteErrorsTotal } else { 0 }
        ReadLatMs    = if($rel -and $rel.ReadLatencyMax)   { [int]$rel.ReadLatencyMax }   else { $null }
        WriteLatMs   = if($rel -and $rel.WriteLatencyMax)  { [int]$rel.WriteLatencyMax }  else { $null }
    }
}
$result | ConvertTo-Json -Compress -Depth 3
"""

_MOCK_DRIVES = [
    {"Index": 0, "Name": "Samsung SSD 870 EVO 1TB",   "Serial": "S3EVNX0M123456",
     "Type": "SSD", "SizeGB": 931, "Health": "Healthy",
     "Temp": 32, "TempMax": 55, "Wear": 5, "PowerOnHours": 1234,
     "ReadErrors": 0, "WriteErrors": 0, "ReadLatMs": 2, "WriteLatMs": 1},
    {"Index": 1, "Name": "WDC WD10EZEX-08WN4A0",      "Serial": "WD-WMC1B0123456",
     "Type": "HDD", "SizeGB": 931, "Health": "Healthy",
     "Temp": 38, "TempMax": 60, "Wear": None, "PowerOnHours": 5678,
     "ReadErrors": 0, "WriteErrors": 0, "ReadLatMs": 15, "WriteLatMs": 12},
]


def get_drives():
    if not IS_WIN:
        return _MOCK_DRIVES
    try:
        r = subprocess.run(
            ["powershell", "-NoProfile", "-Command", _DRIVE_PS],
            capture_output=True, text=True, timeout=20, creationflags=0x08000000
        )
        if r.returncode == 0 and r.stdout.strip():
            data = json.loads(r.stdout.strip())
            if isinstance(data, dict):
                data = [data]
            return data
    except Exception:
        pass
    return []


def get_drive_letters():
    if not IS_WIN:
        return [{"Name": "C", "FreeGB": 150.0, "UsedGB": 350.0}]
    try:
        ps = (
            "Get-PSDrive -PSProvider FileSystem | "
            "Select-Object @{N='Name';E={$_.Name}},"
            "@{N='FreeGB';E={[math]::Round($_.Free/1GB,1)}},"
            "@{N='UsedGB';E={[math]::Round($_.Used/1GB,1)}} "
            "| ConvertTo-Json -Compress"
        )
        r = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps],
            capture_output=True, text=True, timeout=10, creationflags=0x08000000
        )
        if r.returncode == 0 and r.stdout.strip():
            data = json.loads(r.stdout.strip())
            if isinstance(data, dict):
                data = [data]
            return [d for d in data if d.get("Name")]
    except Exception:
        pass
    return [{"Name": "C", "FreeGB": 0, "UsedGB": 0}]


# ---------------------------------------------------------------------------
# Snelheidstest (pure Python, geen externe tools)
# ---------------------------------------------------------------------------
def run_speed_test(drive_letter, size_mb, progress_cb, done_cb, stop_flag):
    test_file = f"{drive_letter}:\\_wsd_speedtest_{os.getpid()}.tmp"
    block = 1024 * 1024
    results = {}
    try:
        data_block = os.urandom(block)

        # Schrijven
        progress_cb("write", 0, "Schrijven…")
        t0 = time.perf_counter()
        with open(test_file, "wb", buffering=0) as f:
            for i in range(size_mb):
                if stop_flag():
                    done_cb({"error": "Gestopt."}); return
                f.write(data_block)
                pct = int((i + 1) * 100 / size_mb)
                elapsed = time.perf_counter() - t0
                speed = (i + 1) / elapsed if elapsed > 0 else 0
                if i % max(1, size_mb // 20) == 0:
                    progress_cb("write", pct, f"Schrijven: {speed:.0f} MB/s")
            f.flush(); os.fsync(f.fileno())
        results["write_mbs"] = round(size_mb / (time.perf_counter() - t0), 1)

        # Lezen
        progress_cb("read", 0, "Lezen…")
        t0 = time.perf_counter(); n = 0
        with open(test_file, "rb", buffering=0) as f:
            while True:
                if stop_flag():
                    done_cb({"error": "Gestopt."}); return
                buf = f.read(block)
                if not buf: break
                n += 1
                if n % max(1, size_mb // 20) == 0:
                    elapsed = time.perf_counter() - t0
                    progress_cb("read", int(n * 100 / size_mb), f"Lezen: {n/elapsed:.0f} MB/s")
        results["read_mbs"] = round(size_mb / (time.perf_counter() - t0), 1)
        progress_cb("read", 100, f"Lezen: {results['read_mbs']} MB/s")

        # 4K willekeurig
        progress_cb("rand", 0, "4K willekeurig lezen…")
        ops = min(2000, size_mb * 2)
        file_bytes = size_mb * block
        positions = [random.randint(0, file_bytes // 4096 - 1) * 4096 for _ in range(ops)]
        t0 = time.perf_counter()
        with open(test_file, "rb", buffering=0) as f:
            for idx, pos in enumerate(positions):
                if stop_flag():
                    done_cb({"error": "Gestopt."}); return
                f.seek(pos); f.read(4096)
                if idx % max(1, ops // 20) == 0:
                    elapsed = time.perf_counter() - t0
                    iops = idx / elapsed if elapsed > 0 else 0
                    progress_cb("rand", int(idx * 100 / ops), f"4K: {iops:.0f} IOPS")
        rand_s = time.perf_counter() - t0
        results["rand_iops"] = round(ops / rand_s)
        results["rand_mbs"]  = round((ops * 4096) / (rand_s * 1024 * 1024), 2)
        progress_cb("rand", 100, f"4K: {results['rand_iops']} IOPS")

    except Exception as e:
        results["error"] = str(e)
    finally:
        try: os.remove(test_file)
        except Exception: pass
    done_cb(results)


# ---------------------------------------------------------------------------
# Oppervlaktetest (pure Python, raw sector reads)
# ---------------------------------------------------------------------------
def run_surface_scan(disk_index, progress_cb, block_cb, done_cb, stop_flag):
    device = f"\\\\.\\PhysicalDrive{disk_index}"
    read_size = 512 * 1024  # 512 KB per blok
    stats = {"good": 0, "slow": 0, "error": 0, "total": 0}
    try:
        with open(device, "rb") as f:
            try:
                f.seek(0, 2); total_size = f.tell(); f.seek(0)
            except OSError:
                total_size = 0

            offset = 0; block_num = 0
            t_start = time.perf_counter()

            while True:
                if stop_flag(): break
                t0 = time.perf_counter()
                try:
                    buf = f.read(read_size)
                    elapsed_ms = (time.perf_counter() - t0) * 1000
                    if not buf: break
                    if elapsed_ms > 500: status = "error"
                    elif elapsed_ms > 50: status = "slow"
                    else: status = "good"
                except OSError:
                    status = "error"
                    try: f.seek(offset + read_size)
                    except Exception: break

                stats[status] += 1; stats["total"] += 1
                offset += read_size; block_num += 1
                elapsed_tot = time.perf_counter() - t_start
                speed = (offset / 1024 / 1024) / elapsed_tot if elapsed_tot > 0 else 0
                pct = int(offset * 100 / total_size) if total_size else 0
                eta = int((total_size - offset) / (offset / elapsed_tot)) if (offset > 0 and total_size) else 0
                progress_cb(pct, offset, total_size, stats, speed, eta)
                block_cb(block_num, status)

    except PermissionError:
        stats["error_msg"] = "Geen beheerdersrechten. Start de app als beheerder (rechter muisknop → Als administrator uitvoeren)."
    except FileNotFoundError:
        stats["error_msg"] = f"Schijf niet gevonden: PhysicalDrive{disk_index}"
    except Exception as e:
        stats["error_msg"] = str(e)
    done_cb(stats)


# ---------------------------------------------------------------------------
# Logo & header helpers
# ---------------------------------------------------------------------------
def _logo_image(size=38):
    logo = _BASE / "branding" / "werdens-media-logo.png"
    if not logo.exists():
        return None
    try:
        from PIL import Image, ImageTk
        img = Image.open(logo).convert("RGBA").resize((size, size))
        return ImageTk.PhotoImage(img)
    except Exception:
        return None


def draw_header(canvas, logo_cell):
    try:
        if not canvas.winfo_exists():
            return
        canvas.delete("all")
        w = canvas.winfo_width() or 820
        stops = [(0x5f, 0xf0, 0xe8), (0x2e, 0xa3, 0xf2), (0x1e, 0x73, 0xbe)]
        n = 50
        for i in range(n):
            t = i / (n - 1)
            if t <= 0.5:
                t2 = t / 0.5; r1,g1,b1 = stops[0]; r2,g2,b2 = stops[1]
            else:
                t2 = (t-0.5)/0.5; r1,g1,b1 = stops[1]; r2,g2,b2 = stops[2]
            r=int(r1+t2*(r2-r1)); g=int(g1+t2*(g2-g1)); b=int(b1+t2*(b2-b1))
            canvas.create_rectangle(int(w*i/n), 0, int(w*(i+1)/n)+1, 60,
                                    fill=f"#{r:02x}{g:02x}{b:02x}", outline="")
        if logo_cell[0] is None:
            logo_cell[0] = _logo_image(38)
        lx = 14
        if logo_cell[0]:
            canvas.create_image(lx, 30, anchor="w", image=logo_cell[0]); lx += 48
        canvas.create_text(lx, 30, anchor="w", text="Werdens Schijf Diagnose",
                           font=FONT_HEAD, fill="white")
        canvas.create_text(w-14, 30, anchor="e", text="HDD & SSD diagnose toolkit",
                           font=FONT_SMALL, fill="#d0f4ff")
    except tk.TclError:
        pass


# ---------------------------------------------------------------------------
# UI helpers
# ---------------------------------------------------------------------------
def card_frame(parent, **pack_kw):
    f = tk.Frame(parent, bg=WM_CARD, bd=1, relief="solid",
                 highlightbackground=WM_LINE, highlightthickness=1)
    f.pack(**pack_kw)
    return f


def section_title(parent, text):
    row = tk.Frame(parent, bg=WM_BG)
    row.pack(fill="x", padx=16, pady=(14, 4))
    tk.Frame(row, bg=WM_ACCENT, width=4, height=18).pack(side="left", padx=(0, 8))
    tk.Label(row, text=text, bg=WM_BG, fg=WM_TEXT, font=FONT_TITLE).pack(side="left")


def metric_row(parent, label, value, unit="", fg=None):
    row = tk.Frame(parent, bg=WM_CARD)
    row.pack(fill="x", padx=16, pady=3)
    tk.Label(row, text=label, bg=WM_CARD, fg=WM_MUTED, font=FONT_BODY,
             width=22, anchor="w").pack(side="left")
    tk.Label(row, text=f"{value}  {unit}".strip(), bg=WM_CARD,
             fg=fg or WM_TEXT, font=FONT_TITLE).pack(side="left")


def temp_color(t):
    if t is None: return WM_MUTED
    return WM_GREEN if t < 45 else (WM_ORANGE if t < 60 else WM_RED)


# ---------------------------------------------------------------------------
# Tab: Schijfinfo (S.M.A.R.T.)
# ---------------------------------------------------------------------------
class SchijfinfoTab(tk.Frame):
    def __init__(self, master, drives_ref, **kw):
        super().__init__(master, bg=WM_BG, **kw)
        self._drives_ref = drives_ref
        self._content = None
        self._rebuild_empty()

    def _rebuild_empty(self):
        if self._content:
            self._content.destroy()
        self._content = tk.Frame(self, bg=WM_BG)
        self._content.pack(fill="both", expand=True)
        tk.Label(self._content, text="Selecteer een schijf hierboven.",
                 bg=WM_BG, fg=WM_MUTED, font=FONT_BODY, pady=20).pack()

    def show_drive(self, drive):
        # Vernietigt het oude content-frame veilig
        old = self._content
        self._content = None
        if old:
            try:
                old.destroy()
            except tk.TclError:
                pass
        if not drive:
            self._content = tk.Frame(self, bg=WM_BG)
            self._content.pack(fill="both", expand=True)
            tk.Label(self._content, text="Selecteer een schijf hierboven.",
                     bg=WM_BG, fg=WM_MUTED, font=FONT_BODY, pady=20).pack()
            return
        self._content = tk.Frame(self, bg=WM_BG)
        self._content.pack(fill="both", expand=True)
        # Sla het frame op zodat after()-callbacks kunnen checken of het nog bestaat
        _this_content = self._content

        # Scrollbaar — markeer canvas zodat globale scroll-handler hem herkent
        canvas = tk.Canvas(self._content, bg=WM_BG, highlightthickness=0)
        canvas._is_scrollable = True
        sb = ttk.Scrollbar(self._content, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        inner = tk.Frame(canvas, bg=WM_BG)
        win = canvas.create_window((0, 0), window=inner, anchor="nw")
        inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfig(win, width=e.width))

        d = drive
        health = str(d.get("Health", "?"))
        h_lower = health.lower()
        chip_bg = "#dcfce7" if "health" in h_lower else ("#fef2f2" if "unhealthy" in h_lower else "#fef9c3")
        chip_fg = WM_GREEN if "health" in h_lower else (WM_RED if "unhealthy" in h_lower else WM_YELLOW)

        section_title(inner, "Schijf-informatie")
        c1 = card_frame(inner, fill="x", padx=16)
        head = tk.Frame(c1, bg=WM_CARD, padx=12, pady=8)
        head.pack(fill="x")
        tk.Label(head, text=f"● {health}", bg=chip_bg, fg=chip_fg,
                 font=FONT_BADGE, padx=10, pady=4).pack(side="left")
        for lbl, val, unit in [
            ("Model",       d.get("Name", "?"),    ""),
            ("Serienummer", d.get("Serial", "?"),   ""),
            ("Type",        d.get("Type", "?"),     ""),
            ("Capaciteit",  d.get("SizeGB", "?"),   "GB"),
        ]:
            metric_row(c1, lbl, val, unit)
        tk.Frame(c1, bg=WM_LINE, height=1).pack(fill="x", padx=12, pady=4)

        section_title(inner, "S.M.A.R.T. gezondheidsdata")
        c2 = card_frame(inner, fill="x", padx=16)
        temp = d.get("Temp"); temp_max = d.get("TempMax")
        wear = d.get("Wear"); poh = d.get("PowerOnHours")
        rerr = d.get("ReadErrors", 0); werr = d.get("WriteErrors", 0)
        rlat = d.get("ReadLatMs"); wlat = d.get("WriteLatMs")

        t_str = f"{temp} °C  {'(max '+str(temp_max)+' °C)' if temp_max else ''}" if temp is not None else "Niet beschikbaar"
        metric_row(c2, "Temperatuur", t_str, fg=temp_color(temp))
        if wear is not None:
            wear_fg = WM_GREEN if wear < 50 else (WM_ORANGE if wear < 80 else WM_RED)
            metric_row(c2, "SSD-slijtage", f"{wear} %", fg=wear_fg)
        if poh is not None:
            metric_row(c2, "Ingeschakeld", f"{poh:,} uur  ({poh//24:,} dagen)")
        metric_row(c2, "Leesfouten",    rerr, fg=WM_GREEN if rerr == 0 else WM_RED)
        metric_row(c2, "Schrijffouten", werr, fg=WM_GREEN if werr == 0 else WM_RED)
        if rlat is not None: metric_row(c2, "Max. leeslatentie",    f"{rlat} ms")
        if wlat is not None: metric_row(c2, "Max. schrijflatentie", f"{wlat} ms")

        # Temperatuurbalk — gebruik Canvas, nooit Frame-kinderen in <Configure>
        if temp is not None:
            section_title(inner, "Temperatuurindicator")
            c3 = card_frame(inner, fill="x", padx=16)
            max_t = max(temp_max or 70, temp + 5, 70)
            bar_pct = min(1.0, temp / max_t)
            # Canvas: resize triggert geen recursieve layout-events
            temp_cv = tk.Canvas(c3, bg=WM_CARD, height=42, highlightthickness=0)
            temp_cv.pack(fill="x", padx=12, pady=10)

            _drawing = [False]

            def _draw_bar(event=None, _cv=temp_cv, _p=bar_pct, _t=temp, _m=max_t):
                if _drawing[0]:
                    return
                _drawing[0] = True
                try:
                    if not _cv.winfo_exists():
                        return
                    _cv.delete("all")
                    w = _cv.winfo_width() or 400
                    # Achtergrond
                    _cv.create_rectangle(0, 2, w, 22, fill=WM_LINE, outline="")
                    # Vulling
                    _cv.create_rectangle(0, 2, max(2, int(w * _p)), 22,
                                         fill=temp_color(_t), outline="")
                    # Label
                    _cv.create_text(0, 32, anchor="w",
                                    text=f"{_t} °C  /  max {_m} °C",
                                    font=FONT_SMALL, fill=WM_MUTED)
                except tk.TclError:
                    pass
                finally:
                    _drawing[0] = False

            # <Configure> op een Canvas veroorzaakt GEEN recursieve layout-events
            temp_cv.bind("<Configure>", _draw_bar)
            # Eerste tekening na layout-settle
            self.after(80, lambda _cv=temp_cv, _ct=_this_content:
                       _draw_bar() if _cv.winfo_exists() and _ct is self._content else None)

        tk.Frame(inner, bg=WM_BG, height=20).pack()


# ---------------------------------------------------------------------------
# Tab: Snelheidstest
# ---------------------------------------------------------------------------
class SnelheidstestTab(tk.Frame):
    def __init__(self, master, **kw):
        super().__init__(master, bg=WM_BG, **kw)
        self._thread = None
        self._stop = False
        self._letters = []
        self._build()

    def _build(self):
        ctrl = tk.Frame(self, bg=WM_BG, padx=16)
        ctrl.pack(fill="x", pady=(14, 0))

        tk.Label(ctrl, text="Schijf:", bg=WM_BG, fg=WM_TEXT,
                 font=FONT_BODY).grid(row=0, column=0, padx=(0, 8), sticky="w")
        self._letter_var = tk.StringVar()
        self._letter_cb = ttk.Combobox(ctrl, textvariable=self._letter_var,
                                        width=20, state="readonly")
        self._letter_cb.grid(row=0, column=1, padx=(0, 16))

        tk.Label(ctrl, text="Testgrootte:", bg=WM_BG, fg=WM_TEXT,
                 font=FONT_BODY).grid(row=0, column=2, padx=(0, 8), sticky="w")
        self._size_var = tk.StringVar(value="256 MB")
        ttk.Combobox(ctrl, textvariable=self._size_var,
                     values=["64 MB", "256 MB", "512 MB", "1024 MB"],
                     width=10, state="readonly").grid(row=0, column=3, padx=(0, 16))

        self._btn = tk.Button(ctrl, text="▶  Start test", command=self._toggle,
                              bg=WM_ACCENT, fg="white", relief="flat",
                              activebackground=WM_DEEP, activeforeground="white",
                              font=FONT_BODY, cursor="hand2", padx=16, pady=6)
        self._btn.grid(row=0, column=4)

        self._status_var = tk.StringVar(value="Klaar om te beginnen.")
        tk.Label(self, textvariable=self._status_var, bg=WM_BG, fg=WM_MUTED,
                 font=FONT_SMALL, padx=16).pack(anchor="w", pady=(6, 0))

        pf = tk.Frame(self, bg=WM_BG, padx=16)
        pf.pack(fill="x", pady=(4, 0))
        self._pbars = {}; self._plabels = {}
        for key, lbl in [("write", "Seq. schrijven"),
                          ("read",  "Seq. lezen"),
                          ("rand",  "4K willekeurig")]:
            row = tk.Frame(pf, bg=WM_BG)
            row.pack(fill="x", pady=2)
            tk.Label(row, text=lbl, bg=WM_BG, fg=WM_TEXT,
                     font=FONT_BODY, width=16, anchor="w").pack(side="left")
            pb = ttk.Progressbar(row, length=300, mode="determinate")
            pb.pack(side="left", padx=8)
            lv = tk.StringVar(value="")
            tk.Label(row, textvariable=lv, bg=WM_BG, fg=WM_MUTED,
                     font=FONT_SMALL, width=24, anchor="w").pack(side="left")
            self._pbars[key] = pb; self._plabels[key] = lv

        section_title(self, "Resultaten")
        self._res_frame = card_frame(self, fill="x", padx=16)
        self._res_rows = {}
        for key, lbl, unit in [
            ("write_mbs", "Seq. schrijven",        "MB/s"),
            ("read_mbs",  "Seq. lezen",             "MB/s"),
            ("rand_iops", "4K willekeurig (IOPS)",  "IOPS"),
            ("rand_mbs",  "4K willekeurig (MB/s)",  "MB/s"),
        ]:
            row = tk.Frame(self._res_frame, bg=WM_CARD)
            row.pack(fill="x", padx=12, pady=4)
            tk.Label(row, text=lbl, bg=WM_CARD, fg=WM_MUTED,
                     font=FONT_BODY, width=28, anchor="w").pack(side="left")
            lv = tk.StringVar(value="—")
            tk.Label(row, textvariable=lv, bg=WM_CARD, fg=WM_TEXT,
                     font=FONT_TITLE).pack(side="left")
            tk.Label(row, text=f"  {unit}", bg=WM_CARD, fg=WM_MUTED,
                     font=FONT_BODY).pack(side="left")
            self._res_rows[key] = lv

        self.refresh_letters()

    def refresh_letters(self):
        self._letters = get_drive_letters()
        vals = [f"{d['Name']}:   ({d['FreeGB']} GB vrij)" for d in self._letters]
        self._letter_cb["values"] = vals
        if vals: self._letter_cb.current(0)

    def _toggle(self):
        if self._thread and self._thread.is_alive():
            self._stop = True
            self._btn.config(text="▶  Start test", bg=WM_ACCENT)
        else:
            self._start_test()

    def _start_test(self):
        self._stop = False
        try:
            idx = self._letter_cb.current()
            drive_letter = self._letters[idx]["Name"] if idx >= 0 else "C"
        except Exception:
            drive_letter = "C"
        size_mb = int(self._size_var.get().split()[0])
        for pb in self._pbars.values(): pb["value"] = 0
        for lv in self._plabels.values(): lv.set("")
        for lv in self._res_rows.values(): lv.set("—")
        self._btn.config(text="■  Stop", bg=WM_RED)
        self._status_var.set("Test bezig…")

        def _prog(phase, pct, msg):
            def _upd(p=phase, v=pct, m=msg):
                try:
                    self._pbars[p].configure(value=v)
                    self._plabels[p].set(m)
                    self._status_var.set(m)
                except tk.TclError:
                    pass
            self.after(0, _upd)

        def _done(res):
            def _apply():
                try:
                    self._btn.config(text="▶  Start test", bg=WM_ACCENT)
                    if "error" in res:
                        self._status_var.set(f"Fout: {res['error']}"); return
                    self._status_var.set("Test voltooid.")
                    for key, lv in self._res_rows.items():
                        val = res.get(key)
                        if val is not None: lv.set(f"{val:,}")
                except tk.TclError:
                    pass
            self.after(0, _apply)

        self._thread = threading.Thread(
            target=run_speed_test,
            args=(drive_letter, size_mb, _prog, _done, lambda: self._stop),
            daemon=True
        )
        self._thread.start()


# ---------------------------------------------------------------------------
# Tab: Oppervlaktetest
# ---------------------------------------------------------------------------
BSIZE = 10

class OppervlakteTab(tk.Frame):
    def __init__(self, master, drives_ref, **kw):
        super().__init__(master, bg=WM_BG, **kw)
        self._drives_ref = drives_ref
        self._thread = None
        self._stop = False
        self._drives_list = []
        self._build()

    def _build(self):
        ctrl = tk.Frame(self, bg=WM_BG, padx=16)
        ctrl.pack(fill="x", pady=(14, 0))
        tk.Label(ctrl, text="Schijf:", bg=WM_BG, fg=WM_TEXT,
                 font=FONT_BODY).grid(row=0, column=0, padx=(0, 8), sticky="w")
        self._disk_var = tk.StringVar()
        self._disk_cb = ttk.Combobox(ctrl, textvariable=self._disk_var,
                                      width=38, state="readonly")
        self._disk_cb.grid(row=0, column=1, padx=(0, 16))
        self._btn = tk.Button(ctrl, text="▶  Start scan", command=self._toggle,
                              bg=WM_ACCENT, fg="white", relief="flat",
                              activebackground=WM_DEEP, activeforeground="white",
                              font=FONT_BODY, cursor="hand2", padx=16, pady=6)
        self._btn.grid(row=0, column=2)

        self._status_var = tk.StringVar(value="Klaar om te beginnen.")
        tk.Label(self, textvariable=self._status_var, bg=WM_BG, fg=WM_MUTED,
                 font=FONT_SMALL, padx=16).pack(anchor="w", pady=(6, 0))
        self._pbar = ttk.Progressbar(self, mode="determinate", length=500)
        self._pbar.pack(anchor="w", padx=16, pady=4)

        sf = tk.Frame(self, bg=WM_BG, padx=16)
        sf.pack(fill="x", pady=(4, 0))
        self._stat_vars = {}
        for key, lbl, color in [
            ("good",  "Goed",     WM_SCAN_GOOD),
            ("slow",  "Langzaam", WM_SCAN_SLOW),
            ("error", "Fout",     WM_SCAN_ERROR),
            ("total", "Totaal",   WM_MUTED),
        ]:
            col = tk.Frame(sf, bg=WM_BG)
            col.pack(side="left", padx=12)
            sv = tk.StringVar(value="0")
            tk.Label(col, textvariable=sv, bg=WM_BG, fg=color, font=FONT_BIG).pack()
            tk.Label(col, text=lbl, bg=WM_BG, fg=WM_MUTED, font=FONT_SMALL).pack()
            self._stat_vars[key] = sv

        # Legenda
        leg = tk.Frame(self, bg=WM_BG, padx=16)
        leg.pack(anchor="w", pady=(4, 0))
        for col, lbl in [(WM_SCAN_GOOD, "Goed (<50ms)"),
                          (WM_SCAN_SLOW, "Langzaam (50–500ms)"),
                          (WM_SCAN_ERROR, "Fout / onleesbaar")]:
            tk.Frame(leg, bg=col, width=12, height=12).pack(side="left", padx=(0, 4))
            tk.Label(leg, text=lbl, bg=WM_BG, fg=WM_MUTED, font=FONT_SMALL).pack(side="left", padx=(0, 16))

        section_title(self, "Sector-kaart")
        self._map = tk.Canvas(self, bg=WM_CARD, highlightthickness=1,
                               highlightbackground=WM_LINE, height=250)
        self._map.pack(fill="x", padx=16, expand=False, pady=(0, 16))

        self.refresh_disks()

    def refresh_disks(self):
        self._drives_list = self._drives_ref()
        vals = [f"PhysicalDrive{d.get('Index', i)}  —  {d.get('Name','?')} ({d.get('SizeGB','?')} GB)"
                for i, d in enumerate(self._drives_list)]
        self._disk_cb["values"] = vals
        if vals: self._disk_cb.current(0)

    def _toggle(self):
        if self._thread and self._thread.is_alive():
            self._stop = True
            self._btn.config(text="▶  Start scan", bg=WM_ACCENT)
        else:
            self._start_scan()

    def _start_scan(self):
        self._stop = False
        self._map.delete("all")
        for sv in self._stat_vars.values(): sv.set("0")
        self._pbar["value"] = 0
        idx = self._disk_cb.current()
        if idx < 0 or not self._drives_list:
            messagebox.showerror("Fout", "Geen schijf geselecteerd.")
            return
        disk_index = self._drives_list[idx].get("Index", 0)
        self._btn.config(text="■  Stop", bg=WM_RED)
        self._status_var.set("Scan bezig…")

        def _prog(pct, offset, total, stats, speed, eta):
            def _apply():
                try:
                    self._pbar["value"] = pct
                    eta_s = f"  · ETA {eta//60}m{eta%60:02d}s" if eta > 0 else ""
                    self._status_var.set(
                        f"{pct}%  —  {offset//1024//1024:,} MB gescand  ({speed:.0f} MB/s){eta_s}"
                    )
                    for k in ("good","slow","error","total"):
                        self._stat_vars[k].set(f"{stats.get(k,0):,}")
                except tk.TclError:
                    pass
            self.after(0, _apply)

        def _block(bn, status):
            def _do(b=bn, s=status):
                try:
                    self._draw_block(b, s)
                except tk.TclError:
                    pass
            self.after(0, _do)

        def _done(stats):
            def _apply():
                try:
                    self._btn.config(text="▶  Start scan", bg=WM_ACCENT)
                    if "error_msg" in stats:
                        self._status_var.set(f"Fout: {stats['error_msg']}")
                        messagebox.showerror("Scan mislukt", stats["error_msg"])
                    else:
                        self._status_var.set(
                            f"Scan klaar — {stats['good']:,} goed · "
                            f"{stats['slow']:,} langzaam · {stats['error']:,} fouten"
                        )
                        self._pbar["value"] = 100
                except tk.TclError:
                    pass
            self.after(0, _apply)

        self._thread = threading.Thread(
            target=run_surface_scan,
            args=(disk_index, _prog, _block, _done, lambda: self._stop),
            daemon=True
        )
        self._thread.start()

    def _draw_block(self, bn, status):
        c = self._map; w = c.winfo_width()
        if w < 10: return
        gap = 1; cols = max(1, w // (BSIZE + gap))
        col = (bn - 1) % cols; row = (bn - 1) // cols
        x = col * (BSIZE + gap); y = row * (BSIZE + gap)
        color = {"good": WM_SCAN_GOOD, "slow": WM_SCAN_SLOW,
                 "error": WM_SCAN_ERROR}.get(status, WM_MUTED)
        c.create_rectangle(x, y, x+BSIZE, y+BSIZE, fill=color, outline="")
        needed = y + BSIZE + 10
        if needed > c.winfo_height():
            c.configure(height=min(needed, 500))


# ---------------------------------------------------------------------------
# Hoofd-applicatie
# ---------------------------------------------------------------------------
class WerdensSchijfDiagnose(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Werdens Schijf Diagnose")
        self.configure(bg=WM_BG)
        self.resizable(True, True)
        sw = self.winfo_screenwidth(); sh = self.winfo_screenheight()
        w, h = min(900, sw-80), min(700, sh-80)
        self.geometry(f"{w}x{h}+{(sw-w)//2}+{(sh-h)//2}")
        self.minsize(700, 540)
        self._drives = []
        self._logo_cell = [None]
        self._status_var = tk.StringVar(value="Gereed.")
        self._sel_idx = 0
        self._build_ui()
        # Globale muiswieltje-handler: werkt op elk widget in de hele app
        self.bind_all("<MouseWheel>", self._on_global_scroll)
        self.after(200, self._load_drives)

    def _on_global_scroll(self, event):
        """Scrolt het eerste scrollbare canvas boven het widget onder de cursor."""
        widget = event.widget
        while widget is not None:
            if isinstance(widget, tk.Canvas) and getattr(widget, "_is_scrollable", False):
                try:
                    widget.yview_scroll(-1 * (event.delta // 120), "units")
                except tk.TclError:
                    pass
                return
            try:
                parent_name = widget.winfo_parent()
                widget = widget.nametowidget(parent_name) if parent_name else None
            except Exception:
                break

    def _build_ui(self):
        # Header
        hdr = tk.Canvas(self, height=60, highlightthickness=0)
        hdr.pack(fill="x")
        hdr.bind("<Configure>", lambda e: draw_header(hdr, self._logo_cell))
        self.after(50, lambda: draw_header(hdr, self._logo_cell))

        # Schijf-selector balk
        sel = tk.Frame(self, bg=WM_CARD)
        sel.pack(fill="x")
        tk.Frame(sel, bg=WM_LINE, height=1).pack(fill="x")
        inner = tk.Frame(sel, bg=WM_CARD, padx=12, pady=8)
        inner.pack(fill="x")
        tk.Label(inner, text="Geselecteerde schijf:", bg=WM_CARD, fg=WM_TEXT,
                 font=FONT_BODY).pack(side="left", padx=(0, 8))
        self._drive_var = tk.StringVar()
        self._drive_cb = ttk.Combobox(inner, textvariable=self._drive_var,
                                       width=48, state="readonly")
        self._drive_cb.pack(side="left", padx=(0, 12))
        self._drive_cb.bind("<<ComboboxSelected>>", self._on_drive_select)
        tk.Button(inner, text="↻  Vernieuwen", command=self._load_drives,
                  bg=WM_LINE, fg=WM_TEXT, relief="flat",
                  activebackground=WM_ACCENT, activeforeground="white",
                  font=FONT_SMALL, cursor="hand2", padx=10, pady=4).pack(side="left")
        tk.Frame(sel, bg=WM_LINE, height=1).pack(fill="x")

        # Tabs
        style = ttk.Style()
        style.theme_use("default")
        style.configure("WSD.TNotebook", background=WM_BG, tabmargins=[2, 0, 0, 0])
        style.configure("WSD.TNotebook.Tab",
                        background=WM_LINE, foreground=WM_MUTED,
                        padding=[16, 8], font=FONT_BODY)
        style.map("WSD.TNotebook.Tab",
                  background=[("selected", WM_CARD)],
                  foreground=[("selected", WM_DEEP)])
        nb = ttk.Notebook(self, style="WSD.TNotebook")
        nb.pack(fill="both", expand=True)

        self._tab_info    = SchijfinfoTab(nb,   lambda: self._drives)
        self._tab_speed   = SnelheidstestTab(nb)
        self._tab_surface = OppervlakteTab(nb,  lambda: self._drives)
        nb.add(self._tab_info,    text="  Schijfinfo  ")
        nb.add(self._tab_speed,   text="  Snelheidstest  ")
        nb.add(self._tab_surface, text="  Oppervlaktetest  ")

        # Statusbalk
        tk.Frame(self, bg=WM_LINE, height=1).pack(fill="x")
        bar = tk.Frame(self, bg=WM_CARD)
        bar.pack(fill="x", side="bottom")
        tk.Label(bar, textvariable=self._status_var, bg=WM_CARD, fg=WM_MUTED,
                 font=FONT_SMALL, padx=12, pady=6).pack(side="left")
        tk.Label(bar, text="Werdens Media", bg=WM_CARD, fg=WM_LINE,
                 font=FONT_SMALL, padx=12).pack(side="right")

    def _load_drives(self):
        self._status_var.set("Schijven detecteren…")
        def _w():
            d = get_drives()
            self.after(0, lambda: self._apply_drives(d))
        threading.Thread(target=_w, daemon=True).start()

    def _apply_drives(self, drives):
        self._drives = drives
        vals = [f"PhysicalDrive{d.get('Index', i)}  —  "
                f"{d.get('Name','?')}  ({d.get('SizeGB','?')} GB  {d.get('Type','?')})"
                for i, d in enumerate(drives)]
        self._drive_cb["values"] = vals
        if vals:
            self._drive_cb.current(0); self._sel_idx = 0
        self._status_var.set(f"{len(drives)} schijf(ven) gevonden.")
        self._refresh_tabs()

    def _on_drive_select(self, _=None):
        idx = self._drive_cb.current()
        if idx >= 0:
            self._sel_idx = idx; self._refresh_tabs()

    def _refresh_tabs(self):
        drive = self._drives[self._sel_idx] if self._drives else None
        self._tab_info.show_drive(drive)
        self._tab_speed.refresh_letters()
        self._tab_surface.refresh_disks()


# ---------------------------------------------------------------------------
# Selftest (CI)
# ---------------------------------------------------------------------------
def run_selftest(out_path):
    import time as _t
    report = []
    def step(name, ok, detail=""):
        report.append({"step": name, "ok": ok, "detail": detail})
        try: print(f"{'OK' if ok else 'FAIL'}  {name}" + (f": {detail}" if detail else ""), flush=True)
        except Exception: pass

    try: step("drive_detect", True, f"{len(get_drives())}")
    except Exception as e: step("drive_detect", False, str(e))
    try: step("drive_letters", True, str(len(get_drive_letters())))
    except Exception as e: step("drive_letters", False, str(e))
    try:
        app = WerdensSchijfDiagnose()
        app.update(); _t.sleep(0.5); app.update(); app.destroy()
        step("gui_build", True)
    except Exception as e: step("gui_build", False, str(e))

    all_ok = all(r["ok"] for r in report)
    pathlib.Path(out_path).write_text(json.dumps({"ok": all_ok, "steps": report}, indent=2))
    os._exit(0 if all_ok else 1)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    if "--selftest" in sys.argv:
        idx = sys.argv.index("--selftest")
        run_selftest(sys.argv[idx+1] if idx+1 < len(sys.argv) else "selftest_report.json")
    else:
        WerdensSchijfDiagnose().mainloop()
