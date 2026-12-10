"""Self-update from the app's own GitHub releases.

check()    one small HTTPS request to GitHub for the latest release.
install()  downloads the release zip, checks it against the SHA-256 digest GitHub
           publishes for the asset, unpacks it next to the app, and hands over to a
           small script that waits for every AC310 Studio process to exit, copies the
           new files over the app folder and starts the new version.

Only the repository's own release download is ever fetched, and a file that fails the
check is deleted before anything is replaced.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import zipfile

import config

API = "https://api.github.com/repos/{repo}/releases/latest"
UA = "AC310-Studio-updater"


def vtuple(v):
    nums = [int(x) for x in re.findall(r"\d+", str(v))[:3]]
    return tuple(nums + [0] * (3 - len(nums)))


def frozen():
    return bool(getattr(sys, "frozen", False))


class UpdateError(Exception):
    pass


class Updater:
    def __init__(self, repo=config.REPO, asset=config.RELEASE_ASSET, version=config.VERSION):
        self.repo, self.asset, self.version = repo, asset, version
        self.latest = None        # {"version", "url", "digest", "size", "notes", "page"}
        self.status = "idle"      # idle checking uptodate available downloading installing error
        self.error = None
        self.progress = 0.0
        self.checked = 0.0
        self._lock = threading.Lock()

    @property
    def page(self):
        return (self.latest or {}).get("page") or f"https://github.com/{self.repo}/releases/latest"

    def state(self):
        return {"current": self.version, "latest": self.latest and self.latest["version"],
                "notes": self.latest and self.latest["notes"], "status": self.status, "error": self.error,
                "progress": round(self.progress, 3), "checked": self.checked, "can_install": frozen(),
                "page": self.page}

    def check(self):
        with self._lock:
            if self.status in ("downloading", "installing", "checking"):
                return self.state()
            self.status, self.error = "checking", None
        try:
            req = urllib.request.Request(API.format(repo=self.repo),
                                         headers={"User-Agent": UA, "Accept": "application/vnd.github+json"})
            with urllib.request.urlopen(req, timeout=15) as r:
                rel = json.load(r)
            asset = next((a for a in rel.get("assets", []) if a.get("name") == self.asset), None)
            if not asset:
                raise UpdateError("The latest release has no download for this app yet.")
            tag = rel.get("tag_name", "")
            self.latest = {"version": tag.lstrip("vV"), "url": asset.get("browser_download_url", ""),
                           "digest": asset.get("digest") or "", "size": int(asset.get("size") or 0),
                           "notes": (rel.get("body") or "")[:4000], "page": rel.get("html_url") or ""}
            self.status = "available" if vtuple(tag) > vtuple(self.version) else "uptodate"
        except UpdateError as e:
            self.status, self.error = "error", str(e)
        except Exception:
            self.status, self.error = "error", "Couldn't reach GitHub. Check your internet connection."
        self.checked = time.time()
        return self.state()

    def available(self):
        return self.status == "available"

    def install(self):
        """Download, verify and unpack; then start the hand-over script.
        Returns True when the caller must quit everything right away."""
        try:
            return self._install()
        except UpdateError as e:
            self.status, self.error = "error", str(e)
        except Exception as e:
            self.status, self.error = "error", f"Update failed: {e}"
        return False

    def _install(self):
        if not frozen():
            raise UpdateError("Updates install only in the packaged app. Download it from GitHub.")
        if not self.available():
            self.check()
            if not self.available():
                return False
        lt = self.latest
        if not lt["url"].startswith(f"https://github.com/{self.repo}/releases/download/"):
            raise UpdateError("The download isn't from this app's own GitHub releases, so it was not used.")
        m = re.fullmatch(r"sha256:([0-9a-fA-F]{64})", lt["digest"])
        if not m:
            raise UpdateError("GitHub didn't publish a checksum for this download, so it was not used.")
        want = m.group(1).lower()
        app_dir = os.path.dirname(sys.executable)
        work = os.path.join(tempfile.gettempdir(), "AC310Studio-update")
        _rmtree(work)
        os.makedirs(work, exist_ok=True)
        zpath = os.path.join(work, "update.zip")
        with self._lock:
            self.status, self.error, self.progress = "downloading", None, 0.0
        hsh, got = hashlib.sha256(), 0
        try:
            req = urllib.request.Request(lt["url"], headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r, open(zpath, "wb") as f:
                total = int(r.headers.get("Content-Length") or lt["size"] or 0)
                while True:
                    chunk = r.read(256 * 1024)
                    if not chunk:
                        break
                    f.write(chunk)
                    hsh.update(chunk)
                    got += len(chunk)
                    if total:
                        self.progress = min(1.0, got / total)
        except Exception:
            _rmtree(work)
            raise UpdateError("The download was interrupted. Try again in a moment.")
        if hsh.hexdigest() != want or (lt["size"] and got != lt["size"]):
            _rmtree(work)
            raise UpdateError("The download didn't match GitHub's checksum, so it was thrown away.")
        self.status = "installing"
        new = os.path.join(work, "new")
        with zipfile.ZipFile(zpath) as z:
            for n in z.namelist():                       # no absolute paths or ".." in the archive
                if n.startswith(("/", "\\")) or ".." in n.replace("\\", "/").split("/"):
                    _rmtree(work)
                    raise UpdateError("The download contains unexpected paths, so it was not used.")
            z.extractall(new)
        src = new
        exe_name = os.path.basename(sys.executable)
        if not os.path.exists(os.path.join(src, exe_name)):
            subs = [os.path.join(new, d) for d in os.listdir(new) if os.path.isdir(os.path.join(new, d))]
            src = next((d for d in subs if os.path.exists(os.path.join(d, exe_name))), None)
            if not src:
                _rmtree(work)
                raise UpdateError("The download doesn't contain the app, so it was not used.")
        if not _writable(app_dir):
            _rmtree(work)
            raise UpdateError("This folder can't be written to. Move the app to a folder of your own "
                              "(for example Documents) or download the update from GitHub.")
        _launch_handover(app_dir, src, exe_name, work)
        return True


def _writable(d):
    try:
        p = os.path.join(d, ".write-test")
        with open(p, "w") as f:
            f.write("x")
        os.remove(p)
        return True
    except OSError:
        return False


def _rmtree(p):
    import shutil
    shutil.rmtree(p, ignore_errors=True)


def _ps_quote(s):
    return "'" + s.replace("'", "''") + "'"


def _launch_handover(app_dir, src, exe_name, work):
    """A hidden PowerShell script: wait until no process runs from the app folder, copy the new
    files over it, start the new version, delete the download."""
    script = os.path.join(work, "handover.ps1")
    body = f"""$ErrorActionPreference = 'SilentlyContinue'
$app = {_ps_quote(app_dir)}
$src = {_ps_quote(src)}
$exe = Join-Path $app {_ps_quote(exe_name)}
function Running {{ Get-Process | Where-Object {{ $_.Path -and $_.Path.StartsWith($app + '\\', [StringComparison]::OrdinalIgnoreCase) }} }}
for ($i = 0; $i -lt 80 -and (Running); $i++) {{ Start-Sleep -Milliseconds 250 }}
Running | Stop-Process -Force
Start-Sleep -Milliseconds 300
robocopy $src $app /E /IS /IT /R:5 /W:1 /NFL /NDL /NJH /NJS /NP | Out-Null
Start-Process -FilePath $exe -ArgumentList '--after-update' -WorkingDirectory $app
Start-Sleep -Seconds 2
Remove-Item -LiteralPath {_ps_quote(work)} -Recurse -Force
"""
    with open(script, "w", encoding="utf-8-sig") as f:
        f.write(body)
    cmd = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
           "-WindowStyle", "Hidden", "-File", script]
    base = 0x08000000 | 0x00000200                 # CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP
    try:    # outlive this app even if it runs inside a job object that kills its children
        subprocess.Popen(cmd, creationflags=base | 0x01000000, close_fds=True, cwd=tempfile.gettempdir())
    except OSError:
        subprocess.Popen(cmd, creationflags=base, close_fds=True, cwd=tempfile.gettempdir())
