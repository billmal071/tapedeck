import ctypes, os, subprocess, sys, tempfile, time
sys.path.insert(0, 'helper')
import xvs_host
d = tempfile.mkdtemp(prefix='Tape Deck ')
xvs_host.end_downloads_with_us()
k = ctypes.WinDLL('kernel32')
def members():
    buf = (ctypes.c_size_t * 200)(); ctypes.memset(buf, 0, ctypes.sizeof(buf))
    # no handle kept: None asks about the innermost job this process is in
    ok = k.QueryInformationJobObject(None, 3, buf, ctypes.sizeof(buf), None)
    n = ctypes.cast(buf, ctypes.POINTER(ctypes.c_uint32))[1]
    return ok, [buf[1 + i] for i in range(n)]
print('us', os.getpid(), 'before', members())
xvs_host.open_folder(d)
for _ in range(5):
    time.sleep(1); print('after', members())
print(subprocess.run(['powershell', '-NoProfile', '-Command', "Get-CimInstance Win32_Process -Filter \"Name='explorer.exe'\" | Select-Object ProcessId,ParentProcessId,CommandLine | Format-List; (New-Object -ComObject Shell.Application).Windows() | ForEach-Object { $_.LocationURL }"], capture_output=True, text=True).stdout)
