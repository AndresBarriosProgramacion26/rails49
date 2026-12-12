"""A local HTTP server that stands in for GitHub's releases: the list of a repository's releases
and each release file."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


class FakeGitHub:
    """Serves ``GET /repos/<owner>/<repo>/releases`` and each file of a release. ``requests``
    holds the path of every request it answered. ``stop`` makes it unreachable."""

    def __init__(self) -> None:
        self.releases: dict[str, list[dict[str, Any]]] = {}
        self.files: dict[str, bytes] = {}
        self.requests: list[str] = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                fake.requests.append(self.path)
                path = self.path.partition("?")[0]
                repo = path.removeprefix("/repos/").removesuffix("/releases")
                if path.endswith("/releases") and repo in fake.releases:
                    body = json.dumps(fake.releases[repo]).encode()
                elif path in fake.files:
                    body = fake.files[path]
                else:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args: Any) -> None:
                pass

        self._http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self._http.server_address[1]}"
        threading.Thread(target=self._http.serve_forever, daemon=True).start()

    def publish(self, repo: str, tag: str, published_at: str, files: dict[str, bytes]) -> None:
        """A release of ``repo`` at ``tag``, published at ``published_at``, holding ``files``.
        The list names releases newest first by creation, as GitHub's does, so a release added
        later comes first whatever its publish time."""
        assets = []
        for name, body in files.items():
            path = f"/{repo}/releases/download/{tag}/{name}"
            self.files[path] = body
            assets.append({"name": name, "browser_download_url": f"{self.url}{path}"})
        release = {"tag_name": tag, "published_at": published_at, "draft": False, "assets": assets}
        self.releases.setdefault(repo, []).insert(0, release)

    def stop(self) -> None:
        self._http.shutdown()
        self._http.server_close()
