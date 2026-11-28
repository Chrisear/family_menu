import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen


class StartupTest(unittest.TestCase):
    def test_repeated_start_reuses_same_service_and_rejects_other_data_dir(self):
        with tempfile.TemporaryDirectory() as directory, socket.socket() as probe:
            probe.bind(('127.0.0.1', 0))
            port = probe.getsockname()[1]
            probe.close()
            env = {**os.environ, 'MENU_DATA_DIR': directory, 'MENU_PORT': str(port), 'MENU_HOST': '127.0.0.1',
                   'PYTHONUTF8': '1'}
            # On Windows a venv executable starts a child Python process.
            # Use the base executable with the current imports so terminating
            # the server also releases the listening socket.
            executable = sys.executable
            if os.name == 'nt':
                executable = sys._base_executable
                env['PYTHONPATH'] = os.pathsep.join(sys.path)
            command = [executable, '-m', 'menu']
            with subprocess.Popen(command, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as server:
                try:
                    for _ in range(60):
                        try:
                            with urlopen(f'http://127.0.0.1:{port}/api/health', timeout=1):
                                break
                        except URLError:
                            time.sleep(0.1)
                    else:
                        self.fail('The menu server did not start')
                    repeated = subprocess.run(command, env=env, capture_output=True, timeout=4)
                    self.assertEqual(repeated.returncode, 0, repeated.stderr)
                    self.assertIn('已在运行', repeated.stdout.decode())
                    other = Path(directory) / 'another'
                    result = subprocess.run(command, env={**env, 'MENU_DATA_DIR': str(other)},
                                            capture_output=True, timeout=4)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn('端口', result.stderr.decode())
                    self.assertFalse(other.exists())
                finally:
                    server.terminate()
