#!/usr/bin/env python3
"""Check that internal links in a built Jekyll site resolve to a file.

External links are not requested. Anchors (#...) are not checked.
The ignore file lists paths that do not fail the check:
  /path      a link that is already broken on master
  /name/*    a site that another repository publishes under this domain
"""
import argparse
import os
import posixpath
import sys
from html.parser import HTMLParser
from urllib.parse import unquote, urljoin, urlsplit

# The default GitHub Pages host of this repository. The custom domain comes from CNAME.
PAGES_HOST = "one-2.github.io"

LINK_ATTRS = {
    "a": ("href",),
    "area": ("href",),
    "audio": ("src",),
    "embed": ("src",),
    "iframe": ("src",),
    "img": ("src", "srcset"),
    "input": ("src",),
    "link": ("href",),
    "object": ("data",),
    "script": ("src",),
    "source": ("src", "srcset"),
    "track": ("src",),
    "video": ("src", "poster"),
}


class LinkCollector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        wanted = LINK_ATTRS.get(tag, ())
        values = dict(attrs)
        # preconnect and dns-prefetch name a host, not a page.
        if tag == "link" and {"preconnect", "dns-prefetch"} & set((values.get("rel") or "").split()):
            return
        for name in wanted:
            value = values.get(name)
            if value is None:
                continue
            if name == "srcset":
                if "data:" not in value:
                    self.links.extend(part.split()[0] for part in value.split(",") if part.split())
            else:
                self.links.append(value)


def site_hosts(site):
    hosts = {PAGES_HOST}
    cname = os.path.join(site, "CNAME")
    if os.path.isfile(cname):
        with open(cname, encoding="utf-8", errors="replace") as handle:
            domain = handle.read().strip().lower()
        if domain:
            apex = domain[4:] if domain.startswith("www.") else domain
            hosts.update({apex, "www." + apex})
    return hosts


def internal_path(page, link, hosts):
    """Return the decoded site path for an internal link, or None for any other link."""
    try:
        base = "https://" + PAGES_HOST + "/" + page
        target = urlsplit(urljoin(base, link.strip()))
        if target.scheme not in ("http", "https") or (target.hostname or "") not in hosts:
            return None
    except ValueError:
        return None
    path = unquote(target.path) or "/"
    clean = posixpath.normpath("/" + path.lstrip("/"))
    if path.endswith("/") and clean != "/":
        clean += "/"
    return clean


def resolves(site, path):
    """Apply the GitHub Pages rules for turning a URL path into a file."""
    local = os.path.join(site, path.lstrip("/"))
    if path.endswith("/"):
        return os.path.isfile(os.path.join(local, "index.html"))
    return (
        os.path.isfile(local)
        or os.path.isfile(local + ".html")
        or os.path.isfile(os.path.join(local, "index.html"))
    )


def find_broken(site):
    """Return (page count, link count, {broken path: set of pages that link to it})."""
    hosts = site_hosts(site)
    pages = links = 0
    broken = {}
    for folder, _, names in os.walk(site):
        for name in names:
            if not name.endswith(".html"):
                continue
            full = os.path.join(folder, name)
            page = os.path.relpath(full, site).replace(os.sep, "/")
            collector = LinkCollector()
            with open(full, encoding="utf-8", errors="replace") as handle:
                collector.feed(handle.read())
            collector.close()
            pages += 1
            for link in collector.links:
                path = internal_path(page, link, hosts)
                if path is None:
                    continue
                links += 1
                if not resolves(site, path):
                    broken.setdefault(path, set()).add(page)
    return pages, links, broken


def read_ignore(filename):
    """Return (other-site prefixes, known broken paths)."""
    other_sites, known = set(), set()
    if filename:
        with open(filename, encoding="utf-8") as handle:
            for line in (line.strip() for line in handle):
                if not line or line.startswith("#"):
                    continue
                if line.endswith("/*"):
                    other_sites.add(line[:-2])
                else:
                    known.add(line)
    return other_sites, known


def under(path, prefix):
    return path == prefix or path.startswith(prefix + "/")


def printable(text):
    """Keep a link from starting a new log line, which Actions could read as a command."""
    return "".join(char if char.isprintable() else repr(char)[1:-1] for char in text)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("site", help="directory of the built site")
    parser.add_argument("--ignore", help="file of paths that do not fail the check, one per line")
    args = parser.parse_args(argv)

    pages, links, broken = find_broken(args.site)
    if pages == 0 or not os.path.isfile(os.path.join(args.site, "index.html")):
        print(f"FAIL: {printable(args.site)} has {pages} HTML pages and needs an index.html")
        return 1
    other_sites, known = read_ignore(args.ignore)
    elsewhere = sorted(path for path in broken if any(under(path, prefix) for prefix in other_sites))
    unresolved = set(broken) - set(elsewhere)
    new = sorted(unresolved - known)
    old = sorted(unresolved & known)
    fixed = sorted(known - unresolved)

    print(f"Checked {links} internal links on {pages} pages.")
    if elsewhere:
        print(f"\nNot checked, another repository publishes these paths ({len(elsewhere)}):")
        for path in elsewhere:
            print(f"  {printable(path)}")
    if old:
        print(f"\nKnown broken links ({len(old)}), listed in the ignore file, not a failure:")
        for path in old:
            print(f"  {printable(path)}  ({len(broken[path])} pages)")
    if fixed:
        print(f"\nIgnore entries that are no longer broken ({len(fixed)}). Remove them:")
        for path in fixed:
            print(f"  {printable(path)}")
    if new:
        print(f"\nFAIL: new broken internal links ({len(new)}):")
        for path in new:
            sources = sorted(broken[path])
            more = f" and {len(sources) - 5} more" if len(sources) > 5 else ""
            print(f"  {printable(path)}  <- {printable(', '.join(sources[:5]))}{more}")
        return 1
    print("\nOK: no new broken internal links.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
