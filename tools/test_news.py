# SPDX-License-Identifier: LGPL-3.0-or-later
import datetime
import os
import xml.etree.ElementTree as ET

import news


def test_markdown():
    text = '''## Updating

Run this,
on two lines:

    uvx wasptool update

- one **bold** item
  that goes on
- see [the docs](https://docs.wasp-os.org/) and #386
Then a paragraph: https://wasp-os.org/.'''
    assert news.markdown(text, level=1) == (
        '<h3>Updating</h3>\n'
        '<p>Run this, on two lines:</p>\n'
        '<pre><code>uvx wasptool update</code></pre>\n'
        '<ul><li>one <strong>bold</strong> item that goes on</li>'
        '<li>see <a href="https://docs.wasp-os.org/">the docs</a> and '
        '<a href="https://github.com/wasp-os/wasp-os/issues/386">#386</a>'
        ' Then a paragraph: <a href="https://wasp-os.org/">'
        'https://wasp-os.org/</a>.</li></ul>')


def test_escapes():
    assert news.inline('a < b & `<c>`') == 'a &lt; b &amp; <code>&lt;c&gt;</code>'


def test_site(tmp_path):
    src = tmp_path / 'news'
    src.mkdir()
    (src / 'old.md').write_text('title: Old\ndate: 2026-01-02\n\nFirst.\n')
    (src / 'new.md').write_text('title: New & shiny\ndate: 2026-12-18\n\n'
                                'Some *news*.\n\nMore.\n')
    articles = news.write(src, tmp_path / 'site', 'https://wasp-os.org/')
    assert [a['name'] for a in articles] == ['new', 'old']
    assert news.summary(articles[0]) == 'Some *news*.'
    page = (tmp_path / 'site/news/new/index.html').read_text()
    assert '<h1>New &amp; shiny</h1>' in page
    assert 'href="../../style.css"' in page
    feed = ET.parse(tmp_path / 'site/news/feed.xml').getroot()
    items = feed.findall('channel/item')
    assert [i.findtext('link') for i in items] == [
        'https://wasp-os.org/news/new/', 'https://wasp-os.org/news/old/']
    assert items[0].findtext('description') == \
        '<p>Some *news*.</p>\n<p>More.</p>'
    assert items[0].findtext('pubDate') == 'Fri, 18 Dec 2026 12:00:00 +0000'


def test_articles_in_the_tree_parse():
    here = os.path.join(os.path.dirname(__file__), 'site', 'news')
    for a in news.read(here):
        assert isinstance(a['date'], datetime.date)
        assert news.markdown(a['body'])
