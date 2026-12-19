import contextlib
import io
import os
import tempfile
import unittest

import check_links


def run(files, ignore=None):
    """Build a fake site, run the checker on it, return (exit code, output)."""
    with tempfile.TemporaryDirectory() as root:
        site = os.path.join(root, "_site")
        os.mkdir(site)
        for name, text in files.items():
            path = os.path.join(site, name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(text)
        args = [site]
        if ignore is not None:
            listed = os.path.join(root, "ignore.txt")
            with open(listed, "w", encoding="utf-8") as handle:
                handle.write(ignore)
            args += ["--ignore", listed]
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = check_links.main(args)
        return code, output.getvalue()


def a(link):
    return f'<a href="{link}">x</a>'


class CheckLinksTest(unittest.TestCase):
    def test_links_that_resolve(self):
        links = [
            "/about/", "/about", "about/", "/cv", "/cv.html", "#top", "",
            "https://www.stelliott.online/about/?a=1#b", "http://stelliott.online/cv",
            "//one-2.github.io/about/", "/files/a%20b.pdf", "/../about/",
        ]
        code, output = run({
            "index.html": "".join(map(a, links)),
            "CNAME": "www.stelliott.online\n",
            "about/index.html": a("../cv.html"),
            "cv.html": "",
            "files/a b.pdf": "",
        })
        self.assertEqual(code, 0, output)

    def test_external_links_are_not_checked(self):
        code, output = run({"index.html": "".join(map(a, [
            "https://example.com/missing", "mailto:a@b.c", "javascript:void(0)",
            "data:text/plain,x", "http://[unclosed",
        ]))})
        self.assertEqual(code, 0, output)
        self.assertIn("Checked 0 internal links", output)

    def test_broken_links_fail(self):
        for tag in [
            a("/missing/"), a("/About/"), '<img src="/missing.png">',
            '<img srcset="/index.html 1x, /missing.png 2x">', '<script src="/missing.js"></script>',
            '<link rel="stylesheet" href="/missing.css">', a("/index.html/"),
        ]:
            code, output = run({"index.html": tag, "about/index.html": ""})
            self.assertEqual(code, 1, tag)
            self.assertIn("new broken internal links (1)", output)

    def test_known_broken_link_passes_and_new_one_fails(self):
        code, output = run({"index.html": a("/old")}, ignore="# comment\n\n/old\n")
        self.assertEqual(code, 0, output)
        self.assertIn("Known broken links (1)", output)
        code, output = run({"index.html": a("/old") + a("/new")}, ignore="/old\n")
        self.assertEqual(code, 1)
        self.assertIn("/new  <- index.html", output)

    def test_other_site_prefix(self):
        links = a("/glassbay") + a("/glassbay/") + a("/glassbay/x/y.html")
        code, output = run({"index.html": links}, ignore="/glassbay/*\n")
        self.assertEqual(code, 0, output)
        code, output = run({"index.html": a("/glassbayx")}, ignore="/glassbay/*\n")
        self.assertEqual(code, 1, output)

    def test_fixed_entry_is_reported(self):
        code, output = run({"index.html": ""}, ignore="/gone\n")
        self.assertEqual(code, 0, output)
        self.assertIn("no longer broken (1)", output)

    def test_empty_site_fails(self):
        code, output = run({})
        self.assertEqual(code, 1, output)

    def test_zero_links_passes_and_missing_index_fails(self):
        self.assertEqual(run({"index.html": ""})[0], 0)
        self.assertEqual(run({"other.html": ""})[0], 1)

    def test_malformed_and_unclosed_html(self):
        code, output = run({"index.html": '<div><a href="/missing"><p <<>> <a href='})
        self.assertEqual(code, 1, output)
        self.assertIn("/missing", output)

    def test_special_characters_cannot_start_a_log_line(self):
        code, output = run({"index.html": a("/x%0A::error::y%00")})
        self.assertEqual(code, 1)
        self.assertNotIn("\n::", output)


if __name__ == "__main__":
    unittest.main()
