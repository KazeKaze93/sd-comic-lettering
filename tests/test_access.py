"""Who the editor's addresses answer: the host's login, and what only the page on this computer may ask."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from comic_lettering import web  # noqa: E402

try:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
except (ImportError, RuntimeError):  # RuntimeError: no httpx
    FastAPI = None

HOME = {"host": "127.0.0.1:7860", "sec-fetch-site": "same-origin"}
ELSEWHERE = [("192.168.1.20", {"host": "192.168.1.5:7860"}), ("127.0.0.1", {"host": "abc.gradio.live"}),
             ("127.0.0.1", {"host": "evil.example:7860"}), ("127.0.0.1", {"host": "127.0.0.1:7860", "x-forwarded-for": "9.9.9.9"}),
             ("127.0.0.1", {"host": "127.0.0.1:7860", "origin": "http://evil.example"}),
             ("127.0.0.1", {"host": "127.0.0.1:7860", "sec-fetch-site": "cross-site"})]


def picture(path):
    from PIL import Image
    os.makedirs(os.path.dirname(path), exist_ok=True)
    Image.new("RGB", (64, 64), (200, 200, 200)).save(path)


@unittest.skipIf(FastAPI is None, "no FastAPI here")
class AccessTest(unittest.TestCase):
    def setUp(self):
        self.box = tempfile.TemporaryDirectory()
        self.addCleanup(self.box.cleanup)
        self.root = os.path.realpath(self.box.name)
        self.app = FastAPI()
        self.outputs = os.path.join(self.root, "outputs")
        picture(os.path.join(self.outputs, "day", "a.png"))
        picture(os.path.join(self.root, "private", "b.png"))
        with open(os.path.join(self.root, "private", "notes.txt"), "w") as handle:
            handle.write("MY PASSWORD IS 42\n")
        web.register(self.app, lambda image, parameters, tab: os.path.join(self.outputs, "saved.png"), self.outputs)

    def ask(self, method, address, headers, client="127.0.0.1", **given):
        async def app(scope, receive, send):
            await self.app(dict(scope, client=(client, 5000)), receive, send)
        return TestClient(app, base_url="http://127.0.0.1:7860").request(method, address, headers=headers, **given)

    def test_the_host_login_is_asked_for(self):
        self.assertEqual(self.ask("GET", "/comic_lettering/options", HOME).status_code, 200)
        self.app.auth, self.app.tokens = {"me": "x"}, {"good": "me"}
        self.assertEqual(self.ask("GET", "/comic_lettering/options", HOME).status_code, 401)
        self.assertEqual(self.ask("GET", "/comic_lettering/options", dict(HOME, cookie="access-token-unsecure=bad")).status_code, 401)
        self.assertEqual(self.ask("GET", "/comic_lettering/options", dict(HOME, cookie="access-token-unsecure=good")).status_code, 200)

    def test_only_the_page_here_is_told_the_folder_of_a_saved_picture(self):
        picture(os.path.join(self.root, "a.png"))
        with open(os.path.join(self.root, "a.png"), "rb") as handle:
            session = self.ask("POST", "/comic_lettering/session", HOME, content=handle.read()).json()["session"]
        saved = self.ask("POST", "/comic_lettering/save", HOME, json={"session": session}).json()["path"]
        self.assertTrue(os.path.isabs(saved))
        for client, headers in ELSEWHERE:
            told = self.ask("POST", "/comic_lettering/save", headers, client, json={"session": session}).json()["path"]
            self.assertEqual(told, os.path.basename(told), headers)

    def test_spec_files_are_read_only_for_the_page_here(self):
        folder = os.path.join(self.root, "private")
        for client, headers in ELSEWHERE:
            listed = self.ask("GET", "/comic_lettering/page/specs", headers, client, params={"folder": folder})
            opened = self.ask("POST", "/comic_lettering/page/import", headers, client,
                              json={"path": os.path.join(folder, "notes.txt")})
            for answer in (listed, opened):
                self.assertEqual(answer.status_code, 403, headers)
                self.assertNotIn("PASSWORD", answer.text)
        self.assertEqual(self.ask("GET", "/comic_lettering/page/specs", HOME, params={"folder": folder}).status_code, 200)

    def test_recent_outputs_go_by_a_handle_that_opens_them(self):
        for client, headers in [("127.0.0.1", HOME)] + ELSEWHERE:
            listed = self.ask("GET", "/comic_lettering/page/recent", headers, client)
            self.assertNotIn(os.path.basename(self.root), listed.text)
            path = listed.json()["images"][0]["path"]
            thumb = self.ask("GET", "/comic_lettering/page/thumb", headers, client, params={"path": path})
            self.assertEqual(thumb.headers["content-type"], "image/jpeg")
            opened = self.ask("POST", "/comic_lettering/page/open", headers, client, json={"path": path})
            self.assertEqual((opened.status_code, opened.json()["path"]), (200, path))
        # a page kept in the browser before still names the whole path
        whole = os.path.join(self.outputs, "day", "a.png")
        self.assertEqual(self.ask("POST", "/comic_lettering/page/open", HOME, json={"path": whole}).status_code, 200)

    def test_nothing_outside_the_image_folders_is_touched(self):
        mark = web.output_handle([self.outputs], os.path.join(self.outputs, "day", "a.png")).split("/")[0]
        looked = []
        real, web.os.path.isfile = os.path.isfile, lambda path: looked.append(str(path)) or real(path)
        try:
            for bad in (os.path.join(self.root, "private", "b.png"), mark + "/../private/b.png", mark + "/" + self.root + "/private/b.png",
                        os.path.join(self.outputs, "..", "private", "b.png"), "//server/share/b.png", "00000000/day/a.png"):
                self.assertIsNone(web._output_path([self.outputs], bad), bad)
        finally:
            web.os.path.isfile = real
        self.assertEqual(looked, [])

    def test_a_spec_from_elsewhere_does_not_reach_for_the_network(self):
        from comic_lettering import page
        with self.assertRaises(page.SpecError):
            page._source({"base_dir": self.root}, "//server/share/b.png")
        with self.assertRaises(page.SpecError):
            page._source({"base_dir": self.root}, "\\\\server\\share\\b.png")


if __name__ == "__main__":
    unittest.main()
