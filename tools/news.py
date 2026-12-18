# SPDX-License-Identifier: LGPL-3.0-or-later
"""The news on the website: articles in tools/site/news/*.md.

An article starts with a title and a date, then a blank line and the text
in a small subset of Markdown (see markdown())::

    title: wasp-os 0.5
    date: 2026-12-18

    Wasp-os is ...

Each article gets its own page under news/<name>/, named after the file,
and news/feed.xml lists them all as an RSS feed.
"""

import datetime
import email.utils
import glob
import html
import os
import re

ISSUES_URL = 'https://github.com/wasp-os/wasp-os/issues/'

_INLINE = re.compile(
    r'`(?P<code>[^`]+)`'
    r'|\*\*(?P<bold>.+?)\*\*'
    r'|\[(?P<text>[^\]]+)\]\((?P<href>[^)\s]+)\)'
    r'|(?P<url>https?://[^\s<>()]*[^\s<>().,;:!?\'"])'
    r'|(?<![\w&/])#(?P<issue>\d+)\b')


def inline(text):
    """Code, bold, links, bare URLs and #123 issue references as HTML."""
    out, pos = [], 0
    for m in _INLINE.finditer(text):
        out.append(html.escape(text[pos:m.start()], quote=False))
        pos = m.end()
        if m['code']:
            out.append(f'<code>{html.escape(m["code"], quote=False)}</code>')
        elif m['bold']:
            out.append(f'<strong>{inline(m["bold"])}</strong>')
        elif m['href']:
            out.append(f'<a href="{html.escape(m["href"])}">'
                       f'{inline(m["text"])}</a>')
        elif m['url']:
            out.append(f'<a href="{html.escape(m["url"])}">'
                       f'{html.escape(m["url"], quote=False)}</a>')
        else:
            out.append(f'<a href="{ISSUES_URL}{m["issue"]}">#{m["issue"]}</a>')
    out.append(html.escape(text[pos:], quote=False))
    return ''.join(out)


def markdown(text, level=0):
    """Paragraphs, ## headings, "- " lists and indented code as HTML.

    Lines of a paragraph or a list item are joined. Headings are moved
    down by level, so that "## Thanks" can sit under a page's own <h2>.
    """
    out, para, items, code = [], [], [], []

    def flush():
        if para:
            out.append(f'<p>{inline(" ".join(para))}</p>')
            para.clear()
        if items:
            out.append('<ul>' + ''.join(
                f'<li>{inline(" ".join(i))}</li>' for i in items) + '</ul>')
            items.clear()
        if code:
            while code and not code[-1].strip():
                code.pop()
            out.append('<pre><code>' + html.escape(
                '\n'.join(code), quote=False) + '</code></pre>')
            code.clear()

    for line in text.splitlines():
        if line.startswith('    ') and not para and not items or \
                code and not line.strip():
            if not code:
                flush()
            code.append(line[4:])
            continue
        if code:
            flush()
        heading = re.match(r'(#{1,6}) +(.*)', line)
        if heading:
            flush()
            n = min(len(heading[1]) + level, 6)
            out.append(f'<h{n}>{inline(heading[2].strip())}</h{n}>')
        elif line.startswith('- '):
            if para:
                flush()
            items.append([line[2:].strip()])
        elif not line.strip():
            flush()
        elif items:
            items[-1].append(line.strip())
        else:
            para.append(line.strip())
    flush()
    return '\n'.join(out)


def split(text):
    """The front matter as a dict, and the text after it."""
    fields = {}
    lines = text.splitlines()
    while lines and re.match(r'\w+:', lines[0]):
        key, _, value = lines.pop(0).partition(':')
        fields[key.strip()] = value.strip()
    return fields, '\n'.join(lines).strip()


def read(directory):
    """The articles in the directory, newest first."""
    articles = []
    for path in glob.glob(os.path.join(directory, '*.md')):
        with open(path, encoding='utf-8') as f:
            fields, body = split(f.read())
        name = os.path.splitext(os.path.basename(path))[0]
        if 'title' not in fields or 'date' not in fields:
            raise ValueError(f'{path}: needs a title: and a date: line')
        articles.append({
            'name': name,
            'title': fields['title'],
            'date': datetime.date.fromisoformat(fields['date']),
            'body': body,
        })
    articles.sort(key=lambda a: (a['date'], a['name']), reverse=True)
    return articles


def summary(article):
    """The first paragraph, as plain text."""
    first = article['body'].split('\n\n', 1)[0]
    return ' '.join(first.split())


def _page(title, body, root='../'):
    return f'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
<link rel="icon" href="{root}logo.png" type="image/png">
<link rel="stylesheet" href="{root}style.css">
<link rel="alternate" type="application/rss+xml" title="wasp-os news" href="{root}news/feed.xml">
</head>
<body>
<main>
{body}
</main>
</body>
</html>
'''


def render_article(article):
    date = article['date'].isoformat()
    return _page(f'{article["title"]} - wasp-os', f'''<p class="crumb"><a href="../../">wasp-os</a> &middot; <a href="../">News</a></p>
<article class="news">
<h1>{html.escape(article["title"])}</h1>
<p class="meta"><time datetime="{date}">{date}</time></p>
{markdown(article["body"])}
</article>''', root='../../')


def render_list(articles, limit=None, root=''):
    """A list of the articles, linked from root, as on the landing page."""
    return '<ul class="news-list">' + ''.join(
        f'<li><a href="{root}{a["name"]}/">{html.escape(a["title"])}</a> '
        f'<span class="date">{a["date"].isoformat()}</span><br>'
        f'{inline(summary(a))}</li>'
        for a in articles[:limit]) + '</ul>'


def render_index(articles):
    return _page('wasp-os news', f'''<p class="crumb"><a href="../">wasp-os</a></p>
<h1>News</h1>
<p class="lede">Releases and other news about wasp-os. Follow it in a feed
reader: <a href="feed.xml">RSS feed</a>.</p>
{render_list(articles) if articles else '<p>No news yet.</p>'}''')


def render_feed(articles, site_url):
    """An RSS 2.0 feed with the whole text of each article."""
    def rfc822(date):
        return email.utils.format_datetime(datetime.datetime.combine(
            date, datetime.time(12), datetime.timezone.utc))

    items = ''.join(f'''
<item>
<title>{html.escape(a["title"])}</title>
<link>{site_url}news/{a["name"]}/</link>
<guid>{site_url}news/{a["name"]}/</guid>
<pubDate>{rfc822(a["date"])}</pubDate>
<description>{html.escape(markdown(a["body"]))}</description>
</item>''' for a in articles)
    updated = rfc822(articles[0]['date']) if articles else ''
    return f'''<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">
<channel>
<title>wasp-os news</title>
<link>{site_url}news/</link>
<atom:link href="{site_url}news/feed.xml" rel="self" type="application/rss+xml"/>
<description>Releases and other news about wasp-os, the MicroPython smart watch OS</description>
<language>en</language>
{f"<lastBuildDate>{updated}</lastBuildDate>" if updated else ""}{items}
</channel>
</rss>
'''


def write(directory, site, site_url):
    """Write the news pages and the feed into the site; the articles."""
    articles = read(directory)
    news = os.path.join(site, 'news')
    os.makedirs(news, exist_ok=True)
    for a in articles:
        os.makedirs(os.path.join(news, a['name']), exist_ok=True)
        with open(os.path.join(news, a['name'], 'index.html'), 'w',
                  encoding='utf-8') as f:
            f.write(render_article(a))
    with open(os.path.join(news, 'index.html'), 'w', encoding='utf-8') as f:
        f.write(render_index(articles))
    with open(os.path.join(news, 'feed.xml'), 'w', encoding='utf-8') as f:
        f.write(render_feed(articles, site_url))
    return articles
