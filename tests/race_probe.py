import os, subprocess, sys, tempfile, time
sys.path.insert(0, '.')
from tests import test_host as t
NEW = t.FAKE
OLD = subprocess.run(['git', 'show', 'f7ed89e:tests/test_host.py'], capture_output=True, encoding='utf-8', check=True).stdout.split("FAKE = '''")[1].split("'''")[0].replace('\\\\', '\\')
MARK = "open(os.environ['FAKE_LOG'] + '.pid%d' % os.getpid(), 'w').close()\n"
def rounds(fake, n):
    lost = wrong = 0
    t.FAKE = fake.replace("url = sys.argv[-1]\n", "url = sys.argv[-1]\n" + MARK, 1)
    assert MARK in t.FAKE
    for _ in range(n):
        case = t.HostProcessTest('test_two_at_a_time'); case.setUp()
        try:
            case.send(*['https://x.com/a/status/4%d' % k for k in range(3)])
            pids = lambda: [f for f in os.listdir(case.tmp.name) if f.startswith('log.pid')]
            end = time.time() + 15
            while len(pids()) < 2 and time.time() < end: time.sleep(0.02)
            time.sleep(0.5)
            lines = len(open(case.log).read().split())
            wrong += len(pids()) != 2; lost += lines < len(pids())
        finally:
            case.p.stdin.close(); case.p.wait(); case.p.stdin = open(os.devnull, 'w'); case.tearDown()
    return f'{n} rounds: {wrong} where the helper did not start exactly two, {lost} where the log lost a line'
def writers(code, n=300):
    with tempfile.TemporaryDirectory() as d:
        body = "import os, sys, time\nurl = 'x'\nfor k in range(%d):\n    os.environ['FAKE_LOG'] = log = os.path.join(%r, str(k))\n    while time.time() < %r + k * 0.02: pass\n" % (n, d, time.time() + 2)
        ps = [subprocess.Popen([sys.executable, '-c', code.split('##')[0] + body + '    ' + code.split('##')[1]]) for _ in range(2)]
        for p in ps: p.wait()
        return f'{n} rounds of two writers: {sum(len(open(os.path.join(d, str(k))).read().split()) < 2 for k in range(n))} lost a line'
i = NEW.index('def note('); note = NEW[i:NEW.index("note(url)")]
print('old log,', writers("##open(os.environ['FAKE_LOG'], 'a').write(url + '\\n')"), flush=True)
print('new log,', writers('import os, time\n' + note + '##note(url)'), flush=True)
print('old log, helper,', rounds(OLD, int(sys.argv[1])), flush=True)
print('new log, helper,', rounds(NEW, int(sys.argv[1])), flush=True)
