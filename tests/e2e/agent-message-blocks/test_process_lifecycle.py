"""Real local subprocess checks for shutdown, early parent exit and hard termination."""
from __future__ import annotations

import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import unittest

from process_lifecycle import PreviewControl, ServiceProcesses, stop_preview

HERE = Path(__file__).parent
# The command launched through the venv shim immediately exits, leaving a real
# listening grandchild. This reproduces the lifecycle that taskkill missed.
CHILD = '''import json,os,socket,sys,time
from pathlib import Path
s=socket.socket(); s.bind(('127.0.0.1',0)); s.listen()
Path(sys.argv[1]).write_text(json.dumps({'port':s.getsockname()[1],'pid':os.getpid()}))
time.sleep(90)
'''
PARENT = f'import subprocess,sys; subprocess.Popen([sys.executable,"-c",{CHILD!r},sys.argv[1]])'


def listening(port):
    with socket.socket() as probe:
        probe.settimeout(0.3)
        return probe.connect_ex(('127.0.0.1', port)) == 0


def wait_for(predicate, timeout=10):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.05)
    raise AssertionError('Subprocess did not reach the expected lifecycle state')


@unittest.skipUnless(os.name == 'nt', 'Windows Job Object/preview control regression checks')
class ProcessLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.directory = Path(tempfile.mkdtemp(prefix='shenzhi-block-lifecycle-'))
        self.ready = self.directory / 'ready.json'
        self.output = (self.directory / 'process.log').open('w', encoding='utf-8')
        self.addCleanup(self.output.close)

    def wait_child(self):
        def ready():
            try:
                self.child = json.loads(self.ready.read_text())
                return listening(self.child['port'])
            except (OSError, ValueError):
                return False
        wait_for(ready)

    def test_close_kills_grandchild_after_launcher_exits_and_preserves_unrelated_socket(self):
        services = ServiceProcesses()
        self.addCleanup(services.close)
        parent = services.spawn([sys.executable, '-c', PARENT, str(self.ready)],
                                cwd=HERE, env=os.environ.copy(), output=self.output)
        self.wait_child()
        self.assertEqual(parent.wait(timeout=10), 0)
        with socket.socket() as unrelated:
            unrelated.bind(('127.0.0.1', 0))
            unrelated.listen()
            services.close()
            wait_for(lambda: not listening(self.child['port']))
            self.assertTrue(listening(unrelated.getsockname()[1]))

    def driver(self, controlled):
        code = f'''import os,sys,time
sys.path.insert(0,{str(HERE)!r})
from process_lifecycle import PreviewControl,ServiceProcesses
control=PreviewControl({str(self.directory)!r}) if {controlled!r} else None
services=ServiceProcesses()
try:
    services.spawn([sys.argv[1],'-c',{PARENT!r},sys.argv[2]],cwd={str(HERE)!r},env=os.environ.copy(),output=None)
    while not (control and control.wait(0.1)): time.sleep(0.05)
finally:
    services.close()
    if control: control.__exit__(None,None,None)
'''
        process = subprocess.Popen([sys._base_executable, '-c', code, sys.executable, str(self.ready)],
                                   stdout=self.output, stderr=subprocess.STDOUT,
                                   creationflags=subprocess.CREATE_NO_WINDOW)
        self.addCleanup(self.stop_driver, process)
        self.wait_child()
        return process

    @staticmethod
    def stop_driver(process):
        if process.poll() is None:
            process.terminate()
        process.wait(timeout=10)

    def test_hard_termination_of_owner_kills_descendants(self):
        driver = self.driver(controlled=False)
        driver.terminate()  # Simulate editor task termination; no Python finally runs.
        driver.wait(timeout=10)
        wait_for(lambda: not listening(self.child['port']))

    def test_stop_shortcut_waits_for_cleanup_and_allows_restart(self):
        driver = self.driver(controlled=True)
        self.assertFalse(stop_preview(self.directory / 'another-workspace'))
        self.assertIsNone(driver.poll())
        with self.assertRaisesRegex(RuntimeError, 'already running'):
            PreviewControl(self.directory)
        self.assertTrue(stop_preview(self.directory, timeout=10))
        self.assertEqual(driver.wait(timeout=10), 0)
        self.assertFalse(listening(self.child['port']))
        self.assertFalse(stop_preview(self.directory))
        with PreviewControl(self.directory) as restarted:
            self.assertFalse(restarted.requested())

    def test_occupied_port_fails_before_launching_any_service(self):
        from fixtures import Stack
        with socket.socket() as existing:
            existing.bind(('127.0.0.1', 0))
            existing.listen()
            stack = Stack(mock_port=existing.getsockname()[1], web=False)
            with self.assertRaisesRegex(RuntimeError, 'Port .* is occupied'):
                stack.__enter__()
            self.assertEqual(stack.processes, [])
            self.assertTrue(listening(existing.getsockname()[1]))


if __name__ == '__main__':
    unittest.main()
