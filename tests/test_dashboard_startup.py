"""Starting the dashboard twice must leave the existing server alone."""

import errno
import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from lab import dashboard


class DashboardStartupTests(unittest.TestCase):
    def setUp(self):
        server = patch("lab.dashboard.ThreadingHTTPServer")
        self.server = server.start()
        self.addCleanup(server.stop)
        self.server.side_effect = OSError(errno.EADDRINUSE, "address in use")
        connection = patch("lab.dashboard.HTTPConnection")
        self.client = connection.start()
        self.addCleanup(connection.stop)
        self.response = self.client.return_value.getresponse.return_value.__enter__.return_value
        self.response.status = 200
        self.response.getheader.return_value = None

    def test_running_dashboard(self):
        for workspace in (dashboard.WORKSPACE_ID, None):
            with self.subTest(workspace=workspace), redirect_stdout(io.StringIO()) as output:
                self.response.getheader.return_value = workspace
                self.response.read.return_value = dashboard.page().encode()
                dashboard.serve(8765)
                self.assertIn("http://127.0.0.1:8765/", output.getvalue())
                self.server.return_value.serve_forever.assert_not_called()

    def test_unrelated_server_or_different_workspace(self):
        for workspace, content in ((None, b"other"), ("different", dashboard.page().encode())):
            with self.subTest(workspace=workspace):
                self.response.getheader.return_value = workspace
                self.response.read.return_value = content
                with self.assertRaisesRegex(ValueError, "--port 0"):
                    dashboard.serve(8765)

    def test_probe_timeout(self):
        self.client.return_value.request.side_effect = TimeoutError()
        with self.assertRaisesRegex(ValueError, "--port 0"):
            dashboard.serve(8765)

    def test_other_bind_errors_propagate(self):
        self.server.side_effect = PermissionError(errno.EACCES, "permission denied")
        with self.assertRaises(PermissionError):
            dashboard.serve(8765)
        self.client.assert_not_called()
