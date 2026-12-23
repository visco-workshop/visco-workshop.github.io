# VisCo website

Website of VisCo, the workshop series on visual coding for 3D, perception and
machines (first edition at CVPR 2027, Seattle). `build.py` turns the YAML data
and the Jinja templates into static pages, and GitHub Actions publishes them on
GitHub Pages at every push.

## Where things are

| To change | Edit |
|---|---|
| dates, tracks, topics, speakers, organizers, program committee, review windows, schedule, FAQ, news, accepted papers | `data/2027.yml` |
| tools, anchors, metrics, test sets | `data/resources.yml` |
| reading list | `data/reading_list.yml` |
| address of the site, contact address, launch switch, accounts, search engine codes | `site.yml` |
| page layout and fixed text | `templates/` |
| colors and layout | `static/css/style.css` |
| icons and the social card | run `python tools/make_images.py` (needs Pillow and Chromium) |

Most changes touch only `data/2027.yml`. On GitHub you can edit it in the
browser and commit: the site rebuilds by itself in about a minute, and a change
that fails a check is not published (see the Actions tab).

Names go into the data only after the person has agreed in writing: a speaker
gets `status: confirmed` after a written yes for in-person attendance, and
program committee members are added once they have accepted.

## Build and preview

With Python 3 (the publishing workflow uses 3.12):

```
pip install -r requirements.txt
python build.py --serve
```

then open http://localhost:8000/. `python build.py --external` also checks
every external link.

The build stops with an error when:

- a page loads anything (font, script, image, style sheet) from another host;
- a link inside the site, or an anchor, is broken;
- a page lacks a single h1, a canonical address or a language, or has an image
  without alt text;
- `launched: true` is set while an item marked [before launch] is still open.

It warns about titles and descriptions of unusual length, and lists the
open items: what is still missing or unconfirmed.

## Publish on GitHub Pages

1. Create the repository, for instance an organization `visco-workshop` with a
   public repository `visco-workshop.github.io`, and push this folder to its
   `main` branch.
2. In the repository, Settings, Pages, Source: GitHub Actions.
3. After the first run of the workflow, the site is at
   https://visco-workshop.github.io/ (with `noindex` until the launch).

### Own domain

Once the series domain is registered:

1. In `site.yml`, set `base_url` to `https://` followed by the domain.
2. At the registrar, add these records:
   - for the domain itself, A records 185.199.108.153, 185.199.109.153,
     185.199.110.153 and 185.199.111.153, and AAAA records 2606:50c0:8000::153,
     2606:50c0:8001::153, 2606:50c0:8002::153 and 2606:50c0:8003::153;
   - for `www`, a CNAME record to `visco-workshop.github.io`.
3. In Settings, Pages, enter the domain, wait for the certificate, then tick
   Enforce HTTPS. No CNAME file is needed when publishing with Actions.
4. Verify the domain in the organization settings (Pages, Add a domain), so
   that nobody else can use it on GitHub Pages.

## Launch checklist

- In `data/2027.yml`: the OpenReview link (`links.openreview`), the final
  archival deadline (`final: true`), the review windows (`reviewing`, then
  `final: true`), the reviewer form (`links.reviewer_form`), and
  `zh_reviewed: true` once the Chinese page has been proofread. Then, in
  `site.yml`, `contact_email` and `launched: true`.
- Google Search Console and Bing Webmaster Tools: add the site (verification
  codes go in `site.yml`) and submit `sitemap.xml` to both. Set an
  `indexnow_key` (any 32 hexadecimal characters, for instance the output of
  `python -c "import secrets; print(secrets.token_hex(16))"`), so that Bing,
  Yandex, Naver and Seznam hear about every update right after it is
  published.
- Baidu: register the site at ziyuan.baidu.com (an account may need a Chinese
  mobile number) and run its fetch test. GitHub Pages has refused Baidu's
  crawler in the past; if the test fails, serve Baidu from the mirror
  described below.
- From mainland China: load the site without a VPN, on a campus network and
  on mobile data, and run a test from several Chinese networks (ITDOG or 17CE).
- Check that the CVPR 2027 workshop list links to the site.
- Share one page on LinkedIn or X to check the social card.

## Readers in mainland China

The pages load nothing from other hosts (the build enforces it), use the
fonts already on the reader's device, and need no JavaScript. github.com is
partly disrupted in China and github.io addresses are often slow there; an own
domain avoids the DNS interference that targets github.io. If the tests from
China are slow:

- copy `_site/` to a static host in Hong Kong, or to a Xidian server (a host
  in mainland China needs an ICP filing), and set `mirror_url` in `site.yml`:
  the footer and the Chinese page then link to it;
- or, with a DNS provider that answers by region (DNSPod, Alibaba Cloud DNS),
  send readers in China to the mirror under the same domain; the mirror then
  needs its own certificate for the domain.

All links inside the built site are relative, so the same `_site/` folder
works on any host.

## What search engines get

Each page has its own title and description (`pages` in `data/2027.yml`), a
canonical address, Open Graph and Twitter card tags with a 1200 x 630 image,
and schema.org structured data: breadcrumbs, FAQPage on the FAQ, WebSite on
the series page, and an Event on the 2027 page once `day` is set. The English
and Chinese pages point to each other with hreflang. The build also writes
`sitemap.xml` and `robots.txt`, the call for papers as plain text for mailing
lists, and the deadlines as an `.ics` calendar.

## When CVPR assigns the day

Set `day`, `session`, `start_time`, `end_time` and `room` in `data/2027.yml`,
shift the times in `schedule` if the session is in the afternoon, and rewrite
`schedule_note`, which says the times are tentative. The pages then show the
date, hours and room, the calendar file gets the workshop at its hours, and the
2027 page gets Event data for search results.

## Next edition

Copy `data/2027.yml` to `data/2028.yml` and `templates/2027/` to
`templates/2028/`, edit them, and set `current_edition: 2028` in `site.yml`.
The 2027 pages stay online as they are.
