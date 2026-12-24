# VisCo website

Website of VisCo, the workshop series on visual coding for 3D, perception and
machines (first edition at CVPR 2027, Seattle), published at
https://visco-workshop.github.io/. `build.py` turns the YAML data and the
Jinja templates into static pages, and GitHub Actions publishes them on GitHub
Pages at every push to `main`.

## Editing in the browser

Most changes are a few lines in one YAML file. On GitHub, open the file, click
the pencil icon, edit, and commit to `main`. The site is rebuilt and online
again about a minute later. If the new version fails a check, it is not
published: the previous version stays online, and the Actions tab says what
to fix. For a larger change, commit to a new branch and open a pull request:
the checks then run on it before anything is published.

Each data file starts with a comment that explains its fields. Text fields,
affiliations and biographies included, accept links written as
`[text](https://...)`, or `[text](page:2027/faq/)` for a page of this site,
with `#anchor` at the end for a section. A value that starts with a link must
be put in double quotes, as in `affiliation: "[Purdue University](https://www.purdue.edu/)"`.

| To change | Edit |
|---|---|
| news on the home page | [data/2027/news.yml](https://github.com/visco-workshop/visco-workshop.github.io/edit/main/data/2027/news.yml) |
| dates and deadlines | [data/2027/dates.yml](https://github.com/visco-workshop/visco-workshop.github.io/edit/main/data/2027/dates.yml) |
| speakers, organizers, program committee | [data/2027/people.yml](https://github.com/visco-workshop/visco-workshop.github.io/edit/main/data/2027/people.yml) |
| photos of people | the `photos/` folder (see below) |
| schedule, panel, demos | [data/2027/program.yml](https://github.com/visco-workshop/visco-workshop.github.io/edit/main/data/2027/program.yml) |
| topics, tracks, reporting rules, policies, review windows | [data/2027/call.yml](https://github.com/visco-workshop/visco-workshop.github.io/edit/main/data/2027/call.yml) |
| questions and answers | [data/2027/faq.yml](https://github.com/visco-workshop/visco-workshop.github.io/edit/main/data/2027/faq.yml) |
| accepted papers | [data/2027/papers.yml](https://github.com/visco-workshop/visco-workshop.github.io/edit/main/data/2027/papers.yml) |
| OpenReview link, reviewer form, day and room, special issue, sponsors | [data/2027/edition.yml](https://github.com/visco-workshop/visco-workshop.github.io/edit/main/data/2027/edition.yml) |
| page titles and descriptions shown by search engines | [data/2027/pages.yml](https://github.com/visco-workshop/visco-workshop.github.io/edit/main/data/2027/pages.yml) |
| tools, anchors, metrics, test sets | [data/resources.yml](https://github.com/visco-workshop/visco-workshop.github.io/edit/main/data/resources.yml) |
| reading list | [data/reading_list.yml](https://github.com/visco-workshop/visco-workshop.github.io/edit/main/data/reading_list.yml) |
| contact address, indexing switch, accounts, search engine codes | [site.yml](https://github.com/visco-workshop/visco-workshop.github.io/edit/main/site.yml) |
| page layout and fixed text | `templates/` |
| colors and spacing | `static/css/style.css` |
| hero image, social card, icons | `tools/make_images.py` (see below) |

Names go into the data only after the person has agreed in writing: a speaker
gets `confirmed: true` after a written yes for in-person attendance, and
program committee members are added once they have accepted.

### Common changes

- News: add an item at the top of `news.yml` with its date and one sentence.
  The home page shows the four most recent.
- A date moves: change it in `dates.yml`. A date still marked `final: false`
  is shown with a "tentative" tag; set `final: true` once it is fixed. The
  home page always shows the next deadline that has not passed, the calendar
  file follows, and dates already past are greyed out.
- Submissions open: put the OpenReview address in `links.openreview` in
  `edition.yml`. Buttons to it then appear on the home page and the call.
- A speaker sends a title or a biography: in `people.yml`, fill in
  `talk_title` or `bio`, and set `title_final: true` or `bio_final: true`.
- A photo: put a JPEG, PNG or WebP file in `photos/`, named after the
  person's `id` in `people.yml` (for instance `photos/ivan-v-bajic.jpg`),
  square or portrait, at least 400 pixels wide. On GitHub, open the folder
  and use Add file, Upload files. The build crops it to a square around the
  face, shown as a circle; if the face is cut, set `photo_focus` for that
  person (0 for the top of the photo, 1 for the bottom, 0.42 by default).
  Without a photo, the initials are shown.

## Build and preview

With Python 3 (the publishing workflow uses 3.12):

```
pip install -r requirements.txt
python build.py --serve
```

then open http://localhost:8000/. `python build.py --external` also checks
every external link.

The build stops with an error, and nothing is published, when:

- a page loads anything (font, script, image, style sheet) from another host;
- a link inside the site, or an anchor, is broken;
- a page lacks a single h1, a canonical address or a language, or has an image
  without alt text, or its structured data is not valid JSON;
- a review window does not fall between its deadline and its decisions;
- the word TODO is left in a page while indexing is on;
- two files of `data/2027/` define the same field.

It warns about titles and descriptions of unusual length and about small
photos, and lists the open items: what is still missing or unconfirmed.

## Publishing

The workflow in `.github/workflows/deploy.yml` builds and publishes the site
at every push to `main`, builds pull requests without publishing them, and
rebuilds the site every day at 12:07 UTC, just after midnight anywhere on
Earth, so that the next deadline and the greyed-out dates follow the calendar
even when nobody commits. GitHub turns scheduled runs off in a public
repository without activity for 60 days; the Actions tab has a button to
[turn them back on](https://docs.github.com/en/actions/managing-workflow-runs-and-deployments/managing-workflow-runs/disabling-and-enabling-a-workflow).

The first time, Settings, Pages, Source must be set to GitHub Actions.

## Search engines

Each page has its own title and description (`pages.yml`), a canonical
address, [Open Graph](https://ogp.me/) and Twitter card tags with a
1200 x 630 image, and [schema.org](https://schema.org/) structured data:
WebSite and breadcrumbs, FAQPage on the FAQ, and an
[Event](https://schema.org/Event) once `day` is set. The English and Chinese pages point to each other
with hreflang once the Chinese page is proofread. The build writes
`sitemap.xml` with the date each page last changed (taken from the git
history), and `robots.txt`. After each push, the pages are sent to
[IndexNow](https://www.indexnow.org/), which reaches Bing (also behind
cn.bing.com), Yandex, Naver and Seznam.

`indexing: true` in `site.yml` lets search engines index the pages; with
`false`, every page carries noindex. The Chinese page carries noindex until
`zh_reviewed: true` in `edition.yml`.

What the organizers can do beyond the site itself:

- [Google Search Console](https://search.google.com/search-console) and
  [Bing Webmaster Tools](https://www.bing.com/webmasters): add the site, put
  the verification codes in `site.yml`, and submit
  https://visco-workshop.github.io/sitemap.xml to both.
- Check that the CVPR 2027 workshop list links to the site, and give the site
  address in the OpenReview venue.
- Link the site from the organizers' and speakers' home pages and from
  related workshops and groups: search engines find a new site, and judge
  it, mostly through links from pages they already know.
- Post the call on computer vision and image coding mailing lists, on
  [WikiCFP](http://www.wikicfp.com/cfp/) and on social media. `/2027/call-for-papers.txt` holds the call as
  plain text for mailing lists, and `/2027/visco-2027-dates.ics` the
  deadlines.
- Baidu: register the site at [ziyuan.baidu.com](https://ziyuan.baidu.com/)
  (an account may need a Chinese mobile number) and run its fetch test. GitHub Pages has refused Baidu's
  crawler in the past; if the test fails, serve Baidu from the mirror
  described below.

## Readers in mainland China

The pages load nothing from other hosts (the build enforces it), use the
fonts already on the reader's device, and work without JavaScript (one small
script of the site animates the hero of the home page). github.com is
partly disrupted in China and github.io addresses are often slow there; an own
domain avoids the DNS interference that targets github.io. To test, load the
site without a VPN, on a campus network and on mobile data, and run a test
from several Chinese networks ([ITDOG](https://www.itdog.cn/) or
[17CE](https://www.17ce.com/)). If it is slow:

- copy `_site/` to a static host in Hong Kong, or to a Xidian server (a host
  in mainland China needs an ICP filing), and set `mirror_url` in `site.yml`:
  the footer and the Chinese page then link to it;
- or, with a DNS provider that answers by region (DNSPod, Alibaba Cloud DNS),
  send readers in China to the mirror under the same domain; the mirror then
  needs its own certificate for the domain.

All links inside the built site are relative, so the same `_site/` folder
works on any host.

## Own domain

Once the series domain is registered:

1. In `site.yml`, set `base_url` to `https://` followed by the domain.
2. At the registrar, add these records:
   - for the domain itself, A records 185.199.108.153, 185.199.109.153,
     185.199.110.153 and 185.199.111.153, and AAAA records 2606:50c0:8000::153,
     2606:50c0:8001::153, 2606:50c0:8002::153 and 2606:50c0:8003::153;
   - for `www`, a CNAME record to `visco-workshop.github.io`.
3. In Settings, Pages, enter the domain, wait for the certificate, then tick
   Enforce HTTPS. No CNAME file is needed when publishing with Actions (see
   [GitHub's guide](https://docs.github.com/en/pages/configuring-a-custom-domain-for-your-github-pages-site/managing-a-custom-domain-for-your-github-pages-site)).
4. [Verify the domain](https://docs.github.com/en/pages/configuring-a-custom-domain-for-your-github-pages-site/verifying-your-custom-domain-for-github-pages)
   in the organization settings (Pages, Add a domain), so that nobody else can
   use it on GitHub Pages.

## When CVPR assigns the day

Set `day`, `start_time`, `end_time` and `room` in `edition.yml`, shift the
times in `schedule` in `program.yml` if the session is in the afternoon, and
rewrite `schedule_note`, which says the times are tentative. The pages then
show the date, hours and room, the calendar file gets the workshop at its
hours, and the home page gets Event data for search results.

## Images

The hero image, the social card (`static/img/og-2027.jpg`) and the icons are
drawn by `tools/make_images.py`, which needs numpy, Pillow and the Inter and
DejaVu Sans Mono fonts; it takes a few minutes. The site does not need it to
build, since the images are kept in the repository.

On the home page, `static/js/hero.js` draws the hero live with WebGL 2 from
the 3D Gaussian splats in `static/img/hero-2027-splats.bin` (about 95 kB,
written by the same script): a field of Gaussians drifts while the camera
orbits, and every 24 seconds the Gaussians of the logo gather into it, tile
after tile, and scatter again. A button pauses it. Readers who ask for
reduced motion or save data, and browsers without WebGL 2, see the still
image.

## Next edition

Copy `data/2027/` to `data/2028/` and `templates/2027/` to `templates/2028/`,
edit them, run `python tools/make_images.py 2028`, and set
`current_edition: 2028` in `site.yml`. The home page then shows 2028, and the
2027 pages stay online under `/2027/`.
