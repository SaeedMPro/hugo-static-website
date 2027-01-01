# MCTN website

The website of the Computer Networks Research Group (MCTN), Department of Computer Engineering, Bu-Ali Sina University.

It is a static site built with [Hugo](https://gohugo.io). Persian is served at `/` and English at `/en/`. There is no server, database or JavaScript framework: every page is built from YAML and Markdown files in this repository.

> The people, papers and contact details are sample data for now. While `demo = true` in `hugo.toml`, every page shows a banner saying so.

## Quick start

You need [Hugo Extended](https://gohugo.io/installation/) 0.154.5 or newer, and Python 3.11 or newer for the checks.

```bash
hugo server --baseURL http://localhost:1313/        # preview at http://localhost:1313/ and /en/

pip install -r scripts/requirements.txt             # once (or in a virtual environment)
python3 scripts/check_content.py                    # validate content
python3 -m unittest discover -s tests               # test templates and the checker
```

Without `--baseURL`, `hugo server` serves the site under the path in `hugo.toml`. `hugo` alone writes the site to `public/`, which is not committed.

## Architecture

```mermaid
flowchart LR
  subgraph sources["Sources"]
    data["data/<br>YAML records"]
    content["content/fa, content/en<br>Markdown pages"]
    config["hugo.toml, i18n/"]
  end
  schemas["schemas/<br>JSON Schema"] -.-> check["scripts/check_content.py"]
  data -.-> check
  content -.-> check
  data --> adapters["_content.gotmpl<br>adapters"]
  adapters --> build["Hugo<br>layouts/, assets/"]
  content --> build
  config --> build
  build --> public["public/<br>HTML, BibTeX, iCalendar,<br>RSS, search index"]
  public --> pages["GitHub Pages"]
```

### Content model

Content lives in two places. Records about people, papers and projects are YAML in `data/`. Pages with prose are Markdown in `content/`.

| Collection | Source | Rendered as |
| --- | --- | --- |
| People | `data/people/<id>.yaml` | `/people/<id>/`, plus the people list |
| Research areas | `data/areas/<id>.yaml` | `/research/<id>/` |
| Projects | `data/projects/<id>.yaml` | `/projects/<id>/` |
| Events | `data/events/<id>.yaml` | `/events/<id>/` |
| Publications | `data/publications/<id>.yaml` | `/publications/#<id>` and `publications.bib` |
| Courses | `data/courses.yaml` | The teaching page and faculty profiles |
| Resources | `data/resources.yaml` | The resources page |
| News | `content/<lang>/news/<id>.md` | `/news/<id>/` |
| Pages | `content/<lang>/*.md`, `_index.md` | Home, About, Join, Contact, Search and section intros |

A content adapter (`content/<lang>/<section>/_content.gotmpl`) turns each record file into a page, once for each language. The file name is the record's id and its URL.

Records refer to each other by id only, for example in `authors`, `members`, `advisors`, `areas` and `publications`. Relations are worked out at build time, so nothing is stored twice. For example, a profile lists the papers whose `authors` include that person, the projects whose `members` include them, and the students whose `advisors` name them.

### Two languages

- Each record holds both languages in paired fields (`title_fa`, `title_en`). Templates show the field for the page's language and hide a field that is empty.
- Each Markdown page exists in both `content/fa/` and `content/en/`, paired by `translationKey`.
- Interface strings are in `i18n/fa.toml` and `i18n/en.toml`.
- Text direction comes from `languageDirection` in `hugo.toml`. Persian pages show Persian digits and Jalali dates, converted at build time (`layouts/partials/jalali.html`, `digits.html`).

### Templates

- `layouts/_default/baseof.html` is the page shell: head, header, demo banner, footer and scripts.
- Each section has its own `list.html` and `single.html` in `layouts/<section>/`. Shared pieces are in `layouts/partials/`.
- Some partials return a value and are used like functions:
  - `published.html` gives a section's page, or nothing when that section is not built;
  - `photo-url.html` gives a photo's URL, or nothing when the file is missing, so the silhouette is shown;
  - `bibtex.html` gives a paper's BibTeX entry;
  - `jalali.html` gives a date in the Jalali calendar.
- News, Events, Teaching and Resources are in the repository but not published. Their `_index.md` sets `build.render: never` for the whole section. Templates link to a section only through `published.html`, so links to an unpublished section disappear with it.

### Outputs

| Output | Location |
| --- | --- |
| HTML pages | Both languages |
| BibTeX | `/publications/publications.bib`, built from `data/publications/` |
| Search index | `/index.json`, `/en/index.json`, read in the browser by `assets/js/search.js` |
| iCalendar, RSS | `/events/index.ics`, `/news/index.xml`, when those sections are published |
| Sitemap, robots.txt, JSON-LD | Generated for search engines |

### Front end

- **CSS:** `assets/css/main.css` holds the design tokens, the light and dark themes and the base components. `assets/css/sections/*.css` holds the styles for each section. Hugo joins, minifies and fingerprints them into one stylesheet with subresource integrity.
- **JavaScript:**
  - `assets/js/site.js` runs the mobile menu, the list filters, BibTeX copying, Persian-aware text matching and the motion. To animate a new block, put `data-reveal` on it in its template, or `data-reveal="stagger"` on a list whose items should appear one by one.
  - `assets/js/search.js` runs search: a panel that the header's search button opens over any page, and the search page for direct links and visitors without JavaScript.
- **Without JavaScript, or with reduced motion:** every page works without JavaScript. Animation stops for visitors who ask for reduced motion.
- **No third-party requests:** the font (Vazirmatn) is served from `static/fonts/`.

### Quality gates

| Step | Command | Catches |
| --- | --- | --- |
| Content check | `python3 scripts/check_content.py` | Unknown fields or values, ids that do not exist, missing files, text in one language only, inconsistent records |
| Build | `hugo --minify --panicOnWarning` | Template errors and warnings |
| Link check | `python3 scripts/check_content.py --built public --links-only` | Broken internal links and anchors |
| Tests | `python3 -m unittest discover -s tests` | Each checker rule, and a full build with every optional field set (`tests/kitchen-sink/`) |

The schemas in `schemas/` define every field. The checker validates the content against them, and an editor can use them too (see [the content guide](docs/content.md#checking-your-changes)). CI runs all four steps on every pull request (`.github/workflows/ci.yml`).

## Repository layout

```text
content/        Markdown pages, one folder per language
data/           Records: people, areas, projects, events, publications, courses, resources; site.yaml
layouts/        Templates; shared pieces in layouts/partials/
assets/         CSS and JavaScript, processed by Hugo
static/         Files served as they are: font, favicon, photos, CVs, papers
i18n/           Interface strings
schemas/        JSON Schema for every data file
scripts/        Content checker; profile form converter
intake/         Profile form: questions and the Google Apps Script
tests/          Checker tests and the kitchen-sink build
docs/           Content guide; profile form and admin editor setup
.github/        CI, deployment, profile form and admin editor workflows
.pages.yml      The admin editor (Pages CMS): sections, fields and labels
```

## Deployment

`.github/workflows/hugo.yml` builds the site and deploys it to GitHub Pages:

- on every push to `main`;
- every night at 20:30 UTC (midnight in Tehran), so past events leave the upcoming list without a commit;
- on demand.

The workflow sets the base URL from the Pages address. In the repository, set **Settings → Pages → Source** to **GitHub Actions**.

| Environment | Repository | Address |
| --- | --- | --- |
| Staging | `SaeedMPro/hugo-static-website` | https://saeedmpro.github.io/hugo-static-website/ |
| Production | `shohrejf/MTCN-lab` | https://shohrejf.github.io/MTCN-lab/ |

A change is merged on staging and checked there first. It then goes to production as a pull request.

Before launch, replace the sample data and set `demo = false`. From then on, the content check reports any leftover sample value as an error. `python3 scripts/check_content.py --demo` lists them in advance.

## Editing content

There are three ways in, and each one ends in a pull request that CI checks:

| Who | How | Guide |
| --- | --- | --- |
| Members | A Google Form for their own profile | [Profile form](docs/profile-form.md) |
| The site's admin | A web editor ([Pages CMS](https://pagescms.org)) for pages, publications, people, projects, research areas and the group's details | [Admin editor](docs/admin-editor.md) |
| Developers | The files in `data/` and `content/` | [Content guide](docs/content.md) |

For developers, in short:

- Add a person, project, research area or event as a new file in `data/<collection>/`.
- Add a paper, course or resource as a list item in its `data/*.yaml` file.
- Fill in both languages, refer to other records by id, and run the content check before you push.

## Development

To add a field:

1. Use it in a template.
2. Add it to the schema in `schemas/`. The checker rejects fields that are not in the schema, which is how it catches typos. Reuse a type from `common.schema.json#/$defs/`: `x-ref` marks an id that must exist, and `x-file` marks a file that must be in `static/`.
3. Add it to the admin editor in `.pages.yml`, with a Persian label. `tests/test_pages_cms.py` fails until the editor and the schema agree.
4. Set it in a kitchen-sink record and assert it in `tests/test_kitchen_sink.py`.
5. Document it in the [content guide](docs/content.md).

The kitchen-sink records in `tests/kitchen-sink/` set every optional field. A template that breaks on a field the sample data never uses therefore fails in the tests, not on the first real profile. These records are never part of the site.
