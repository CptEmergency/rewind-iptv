import contextlib
import io
import json
import os
import signal
import sys
import tempfile
import unittest
from pathlib import Path

from rewind.diagnostics import configure_playback, safe_state, show_report, supervise


class PlaybackModeTests(unittest.TestCase):
    def test_linux_defaults_to_software_without_changing_windows(self):
        linux, windows = {}, {}
        configure_playback(linux, linux=True)
        configure_playback(windows, linux=False)
        self.assertEqual(linux['QT_FFMPEG_DECODING_HW_DEVICE_TYPES'], '')
        self.assertNotIn('QT_FFMPEG_DECODING_HW_DEVICE_TYPES', windows)

    def test_explicit_hardware_and_existing_environment_are_respected(self):
        environment = {}
        configure_playback(environment, linux=True, hardware=True)
        self.assertNotIn('QT_FFMPEG_DECODING_HW_DEVICE_TYPES', environment)
        environment['QT_FFMPEG_DECODING_HW_DEVICE_TYPES'] = 'vaapi'
        configure_playback(environment, linux=True)
        self.assertEqual(environment['QT_FFMPEG_DECODING_HW_DEVICE_TYPES'], 'vaapi')
        configure_playback(environment, linux=True, safe=True)
        self.assertEqual(environment['QT_FFMPEG_DECODING_HW_DEVICE_TYPES'], '')
        self.assertEqual(environment['LIBGL_ALWAYS_SOFTWARE'], '1')

    def test_report_filters_urls_and_unknown_fields_from_state(self):
        value = safe_state({'source_kind': 'https://private.example/password', 'section': 'live',
                            'qt_version': '6.12.0', 'decoded_frames': 12, 'position_ms': 'SECRET',
                            'password': 'SECRET', 'hardware_decoding_disabled': True})
        self.assertEqual(value, {'section': 'live', 'qt_version': '6.12.0', 'decoded_frames': 12,
                                 'hardware_decoding_disabled': True})
        self.assertEqual(safe_state([]), {})


@unittest.skipUnless(sys.platform.startswith('linux'), 'Linux process exit reporting')
class ExitReportingTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)

    def run_child(self, code):
        with contextlib.redirect_stderr(io.StringIO()):
            return supervise([sys.executable, '-c', code], self.directory)

    def report(self):
        return json.loads((self.directory / 'diagnostics/latest-report.json').read_text())

    def test_native_abort_is_detected_without_retaining_stderr_credentials(self):
        code = '''import os, signal, resource, sys
from rewind.diagnostics import SessionRecorder
resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
with SessionRecorder():
    print('decoder error https://private.example/live/USER/SECRET.ts', file=sys.stderr, flush=True)
    os.kill(os.getpid(), signal.SIGABRT)
'''
        self.assertEqual(self.run_child(code), 128 + signal.SIGABRT)
        report = self.report()
        self.assertEqual(report['signal'], 'SIGABRT')
        self.assertTrue(report['native_stack_available'])
        self.assertIn('decoder', report['stderr_error_categories'])
        text = json.dumps(report)
        for private in ('USER', 'SECRET', 'private.example'):
            self.assertNotIn(private, text)
        directory = self.directory / 'diagnostics'
        self.assertEqual(directory.stat().st_mode & 0o777, 0o700)
        self.assertEqual((directory / 'latest-report.json').stat().st_mode & 0o777, 0o600)
        self.assertTrue(all(path.stat().st_mode & 0o777 == 0o600 for path in directory.glob('session-*')))

    def test_normal_exit_and_nonzero_exit_are_distinguished_and_history_bounded(self):
        for _ in range(6):
            self.assertEqual(self.run_child('from rewind.diagnostics import SessionRecorder\nwith SessionRecorder(): pass'), 0)
        self.assertEqual(self.report()['exit_reason'], 'normal')
        self.assertLessEqual(len(list((self.directory / 'diagnostics').glob('session-*.stack'))), 5)
        self.assertEqual(self.run_child('raise SystemExit(7)'), 7)
        self.assertEqual(self.report()['exit_code'], 7)
        self.assertEqual(self.report()['exit_reason'], 'error')

    def test_diagnostics_command_prints_only_the_summary(self):
        self.run_child('raise SystemExit(0)')
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            self.assertEqual(show_report(self.directory), 0)
        self.assertEqual(json.loads(stream.getvalue()), self.report())


if __name__ == '__main__':
    unittest.main()
