"""Render only a snapshot of a granted Office file. Never share a desktop profile."""
import base64
import os
from pathlib import Path
import shutil
import signal
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from threading import Lock
from urllib.parse import quote

EXT = {'.docx', '.pptx'}
LIMIT = 16 * 1024 * 1024
_pool = ThreadPoolExecutor(1, thread_name_prefix='office')
_lock = Lock()
_jobs = {}
_profile = None


POWERSHELL = '/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe'


def _windows(root, suffix, profile, target, standard):
    # Use a Windows PID, not the WSL interop proxy. The private profile prevents
    # soffice from handing the request to a Writer the user is editing in.
    def windows_uri(path):
        win = subprocess.check_output(['wslpath', '-w', str(path)], text=True, timeout=5)
        return 'file:' + quote(win.strip().replace('\\', '/'), safe='/:')
    uri = windows_uri(root)
    locate = r"$exe='C:\Program Files\LibreOffice\program\soffice.com'" if standard else r"""
    foreach ($base in 'HKLM:\SOFTWARE','HKLM:\SOFTWARE\WOW6432Node','HKCU:\SOFTWARE') {
        $key=Get-Item -LiteralPath "$base\LibreOffice\UNO\InstallPath" -ErrorAction SilentlyContinue
        if (!$key) { continue }
        $dir=$key.GetValue('')
        if (!$dir) { continue }
        $exe=[IO.Path]::Combine($dir,'soffice.com')
        if ([IO.File]::Exists($exe)) { break }
        $exe=$null
    }
    if (!$exe) { exit 127 }
    """
    script = f"""
    $ErrorActionPreference='Stop'
    {locate}
    $p=Start-Process -FilePath $exe -WindowStyle Hidden -PassThru -ArgumentList '-env:UserInstallation={windows_uri(profile)} --headless --norestore --nodefault --nofirststartwizard --convert-to {target} --outdir {uri}/out {uri}/input{suffix}'
    if (!$p.WaitForExit(45000)) {{ taskkill.exe /PID $p.Id /T /F; exit 124 }}
    exit $p.ExitCode
    """
    encoded = base64.b64encode(script.encode('utf-16-le')).decode()
    return subprocess.call([POWERSHELL,
                            '-NoProfile', '-NonInteractive', '-EncodedCommand', encoded],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def convert(data, suffix):
    # One worker, one private profile for this process. Retry only a reused
    # profile, never double the first-launch wait for OS approval.
    global _profile
    reused = _profile is not None
    if not reused:
        _profile = tempfile.TemporaryDirectory()
    try:
        return _render(data, suffix, Path(_profile.name))
    except ValueError as exc:
        if not reused or str(exc) != 'office_failed':
            raise
        _profile.cleanup()
        _profile = tempfile.TemporaryDirectory()
        return _render(data, suffix, Path(_profile.name))


def _render(data, suffix, profile):
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        source = root / ('input' + suffix)
        source.write_bytes(data)
        target = 'xlsx' if suffix == '.xlsx' else 'pdf'
        dest = root / 'out'
        dest.mkdir()
        standard = Path('/mnt/c/Program Files/LibreOffice/program/soffice.com').is_file()
        tool = None if standard else next((p for p in ('/Applications/LibreOffice.app/Contents/MacOS/soffice',
                        'libreoffice', 'soffice', '/usr/lib/libreoffice/program/soffice') if shutil.which(p)), None)
        if not tool:
            if not standard and not Path(POWERSHELL).is_file():
                raise ValueError('office_missing')
            status = _windows(root, suffix, profile, target, standard)
            if status == 127:
                raise ValueError('office_missing')
        else:
            with subprocess.Popen([tool, '-env:UserInstallation=' + profile.as_uri(),
                    '--headless', '--norestore', '--nodefault', '--nofirststartwizard',
                    '--convert-to', target, '--outdir', str(dest), str(source)], start_new_session=True,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as p:
                try:
                    status = p.wait(timeout=45)
                except subprocess.TimeoutExpired:
                    os.killpg(p.pid, signal.SIGKILL)
                    status = 124
        if status == 124:
            raise ValueError('office_timeout')
        output = dest / ('input.' + target)
        if status or not output.is_file():
            raise ValueError('office_failed')
        if output.stat().st_size > LIMIT:
            raise ValueError('preview_too_large')
        result = output.read_bytes()
        if target == 'pdf' and not result.startswith(b'%PDF-'):
            raise ValueError('office_failed')
        return result


class Projection:
    """Several grants can share a snapshot without pinning a full PDF in RAM."""
    def __init__(self, data, suffix):
        pdf = convert(data, suffix)
        self.size = len(pdf)
        self.file = tempfile.TemporaryFile()
        self.file.write(pdf)
        self.file.flush()

    def read(self, start=0, count=LIMIT):
        return os.pread(self.file.fileno(), count, start)


def job_for(fd, signature, suffix, worker):
    # A short response keeps even the first, cold conversion inside relay limits.
    key = signature, suffix
    with _lock:
        job = _jobs.get(key)
        if job is None:
            if len(_jobs) >= 4:
                oldest = next((k for k, v in _jobs.items() if v.done()), None)
                if oldest is None:
                    raise ValueError('office_pending')
                del _jobs[oldest]
            data = os.pread(fd, signature[2], 0)
            if len(data) != signature[2]:
                raise ValueError('preview_changed')
            job = _jobs[key] = _pool.submit(worker, data, suffix)
        return job


def projection(fd, signature, suffix):
    key = signature, suffix
    job = job_for(fd, signature, suffix, Projection)
    try:
        return job.result(timeout=2)
    except TimeoutError:
        raise ValueError('office_pending') from None
    except Exception:
        with _lock:
            if _jobs.get(key) is job:
                del _jobs[key]
        raise
