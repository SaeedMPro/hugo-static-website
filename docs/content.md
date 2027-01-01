# Content guide

How to add and change content on the MCTN site. For how the site is built, see the [README](../README.md). The site's admin can make most of these changes in the [admin editor](admin-editor.md) instead, and members through the [profile form](profile-form.md).

## Conventions

- **Both languages.** Every public string has a Persian field (`_fa`) and an English field (`_en`). Change both in the same edit. The content check warns when only one is filled in.
- **Optional means empty.** A heading, button or link appears only when its field has a value. Leave a field empty or delete it. Never type a placeholder such as `[Phone]`.
- **Ids connect records.** A person's, project's, area's, event's or paper's id is its file name (`kaviani.yaml` → `kaviani`). Use ids, never names or URLs, in `authors`, `members`, `advisors`, `areas`, `publications`, `speaker` and `instructors`.
- **Before deleting a record, search the repository for its id** and remove every reference.
- **File paths** point under `static/`: `photo: "people/karimi.jpg"` means `static/people/karimi.jpg`. A leading slash, as the admin editor writes it (`/people/karimi.jpg`), means the same. This applies to `photo`, `cover`, `cv`, `cv_fa`, `cv_en`, `pdf` and `slides`.
- **Keep the tone academic:** plain headings, and link text that names the destination.

### Dates

| Field | Write |
| --- | --- |
| `start_year`, `end_year` on a person | A Jalali year as text, such as `"1403"`. English pages show it plus 621; set `start_year_en` or `end_year_en` when that is wrong |
| `year` on a paper | A Gregorian year as a number, such as `2025` |
| `date` on an event | Gregorian `YYYY-MM-DD`. Persian pages show it in the Jalali calendar |
| `time` on an event | Tehran local time, such as `"14:00–15:30"` (en dash). Omit it for an all-day event |

An event counts as upcoming from its calendar day onwards, in Tehran time.

## People

Members can send their own details through the [profile form](profile-form.md), which opens a pull request. To add someone by hand, copy `data/people/kaviani.yaml` (a full faculty record) or `data/people/ahmadi.yaml` (the smallest record) to `data/people/<id>.yaml`. The file name is the URL: `karimi.yaml` becomes `/people/karimi/`.

Only `name_fa`, `name_en` and `role` are required. A person who sends only a photo and a bio still gets a complete page.

```yaml
name_fa: "…"
name_en: "…"
role: faculty          # faculty | postdoc | phd | msc | bsc | staff
status: current        # current | alumni
weight: 1              # smaller numbers appear first within the role
areas: ["sdn"]         # ids from data/areas/
advisors: ["kaviani"]  # person ids; faculty usually leave this empty
title_fa: ""           # replaces the automatic role line
title_en: ""
interests_fa: []
interests_en: []
email: ""
phone: ""
office_fa: ""
office_en: ""
scholar: ""
orcid: ""              # full URL or the bare id
github: ""
website: ""
photo: ""              # "people/karimi.jpg"
cv_fa: ""              # "cv/karimi-fa.pdf"
cv_en: ""              # "cv/karimi-en.pdf"
cv: ""                 # one CV for both languages, used when cv_fa and cv_en are empty
cv_updated_fa: ""      # "آذر ۱۴۰۵", shown in the CV box
cv_updated_en: ""      # "December 2026"
start_year: "1403"
end_year: ""
position_fa: ""        # alumni: where they are now
position_en: ""
thesis_fa: ""
thesis_en: ""
bio_fa: |
bio_en: |
```

Optional CV sections. Each is a list, and an entry needs at least its `what` (or `text`) in the page's language:

```yaml
education:             # positions takes the same fields
  - when_fa: "۱۳۸۸ تا ۱۳۹۳"
    when_en: "2009–2014"
    what_fa: "دکتری، مهندسی کامپیوتر"
    what_en: "PhD, Computer Engineering"
    where_fa: "…"
    where_en: "…"
skills:                # student pages
  - label_fa: "برنامه‌نویسی و ابزارها"
    label_en: "Programming and tools"
    items_fa: ["Python", "Mininet"]
    items_en: ["Python", "Mininet"]
books:                 # faculty pages
  - title_fa: "…"
    title_en: "…"
    kind_fa: "تألیف"   # or ترجمه
    kind_en: "Author"  # or Translator
    publisher_fa: "…"
    publisher_en: "…"
    year: "1401"       # a Jalali year is shown as Gregorian on English pages
    url: ""
    cover: ""          # "people/karimi-book.jpg"; without a cover the book is a text row
awards:                # faculty pages
  - when: "1402"
    text_fa: "…"
    text_en: "…"
```

A faculty page also lists the person's courses (through `instructors` in `data/courses.yaml`), their papers, and the students who name them in `advisors`. A student page shows a thesis card from `thesis_fa` and `thesis_en`, and the other current students with the same supervisor.

**Photos.** Without a `photo`, or when the file is missing, the page shows the default silhouette. A missing file also triggers a build warning. Save photos in `static/people/` rather than linking to another site: a linked image breaks when that site changes, and the content check warns about it. Portraits are cropped to 4:5 for faculty and 1:1 for students. A head-and-shoulders photo at least 800 px on its short side works best.

**Graduation.** Set `status: alumni`, `end_year`, and `position_fa` and `position_en`. Then add the thesis to the publications (see below).

**Removal.** Delete the file, then remove the id from papers, projects, events, courses and other people's `advisors`.

## Publications

One file per paper: `data/publications/<id>.yaml`. The file name is the paper's id and its anchor, `/publications/#<id>`. The convention is the first author's family name, the year and one word (`karimi2026p4.yaml`). Hugo builds `publications.bib` from these files, so you never write BibTeX. Papers are listed by year, newest first, and by file name within a year.

```yaml
# data/publications/karimi2026p4.yaml
year: 2026
type: conference       # journal | conference | thesis | preprint
areas: ["sdn"]
title: "…"             # in the paper's own language, on both sites
authors: [karimi, kaviani, "A. External"]
venue: "…"
pdf: ""                # "papers/karimi2026.pdf"
doi: ""                # the DOI only, without https://doi.org/
url: ""                # the paper's page, when it has no DOI
code: ""
slides: ""
lang: en               # fa for a Persian citation (right to left, Persian names)
```

An `authors` entry that matches a file in `data/people/` becomes a link. Write an outside author as a name with a capital letter, a space or Persian letters (`"A. External"`, `"علی بیرونی"`). A lower-case single word is read as a person id, and the content check reports it if no such person exists, so a typo such as `karimy` is caught.

A thesis uses `type: thesis` and may set `degree: phd` or `degree: msc`, and `school`. Without `degree`, the BibTeX entry is a master's thesis. The content check warns about a graduate whose thesis has no entry.

To remove a paper, delete its file and remove its id from project `publications` lists and from news or event front matter.

## Projects

Add `data/projects/<id>.yaml`:

```yaml
title_fa: "…"
title_en: "…"
status: active           # active | done; active projects appear on the home page
weight: 1
areas: ["sdn", "te"]
members: [kaviani, tavakoli]
publications: [tavakoli2024lb]
code: ""
tools: ["Mininet", "ONOS"]
summary_fa: "…"
summary_en: "…"
body_fa: |
body_en: |
start_year: "1402"       # Jalali
end_year: ""
funding_fa: ""
funding_en: ""
```

To remove a project, delete the file, then remove its id from events, resources and the Join page topics.

## Research areas

Add `data/areas/<id>.yaml`. The current ids are `sdn`, `iot`, `sec`, `te` and `edge`.

```yaml
weight: 1
icon: "sdn"              # sdn | iot | sec | te; a new icon goes in layouts/partials/icon.html
short_fa: "SDN"
short_en: "SDN"
title_fa: "…"
title_en: "…"
summary_fa: "…"
summary_en: "…"
topics_fa: ["…"]
topics_en: ["…"]
body_fa: |               # an extra paragraph after the summary, if any
body_en: |
tools:
  - name: "Mininet"
    url: "https://mininet.org/"
```

People, projects and papers join an area through their own `areas` lists, and the counts on the research page come from those lists. Delete an area only when nothing still lists its id.

## Events

Add `data/events/<id>.yaml`:

```yaml
type: "seminar"          # seminar | defense | workshop | talk
date: "2026-11-11"
time: "14:00–15:30"
title_fa: "…"
title_en: "…"
speaker: "sadri"         # person id
speaker_fa: ""           # for a speaker who is not a member
speaker_en: ""
supervisor: "kaviani"
location_fa: "…"
location_en: "…"
summary_fa: "…"
summary_en: "…"
body_fa: |
body_en: |
slides: ""
video: ""
online: ""               # shown only while the event is upcoming
news: ""                 # translationKey of a related news story
publications: []
projects: []
```

The weekly seminar line on the events page is not an event file. It is `seminar` under `[languages.fa.params]` and `[languages.en.params]` in `hugo.toml`, with the time and the place separated by ` · `.

## News

Create the same file name in both languages, with the same `translationKey`: `content/fa/news/<id>.md` and `content/en/news/<id>.md`.

```yaml
---
title: "…"
date: 2026-03-01
translationKey: "new-paper"
summary: "…"             # the card text
people: ["sadri", "kaviani"]
publications: ["sadri2025telemetry"]
---
```

The Markdown below the front matter is the article. `people` and `publications` add optional related blocks. The list shows 10 stories per page (`pagerSize` in `hugo.toml`). Delete both language files together.

## Home, About, Join and Contact

These pages exist in both `content/fa/` and `content/en/`. Change both, and keep `translationKey` and `layout`.

- **Home** (`_index.md`): `description` (the footer text and default meta description), `hero_title`, `hero_lead`, `place` (the line above the title), `about_title` and `about_text` (the About summary) and `join_text` (the Join band). Empty ones fall back to the i18n text. The rest of the page is filled from data: labs, research areas, current people, the newest papers and active projects.
- **About** (`layout: about`): `lead`, the introduction as the Markdown body, `facts` and `labs`.
  - A `facts` row has a `label` and a `value`, or `from` to take the value from the site: `department` or `faculty` (from `data/site.yaml`), `faculty_count` or `areas_count`. With `from`, any `value` is added after it. A row with no value is left out.
  - A `labs` entry has `title`, `text`, `short` (the one-line home page version), `remote: true` for a lab used remotely, `url` and `tools` (shown as tags). Labs have no photos.
- **Join** (`layout: join`): `lead`, `requirements` (a list of strings), `topics` (`title`, `areas`, `project`), `faq` (`q`, `a`) and `apply`, the text of the closing "How to apply" section, shown with the group email.
- **Contact** (`layout: contact`): `lead`, `office_hours` (also shown on About) and optional `directions` (Markdown). The address, email and map link come from `data/site.yaml`, and the faculty list from `data/people/`.

Section list pages need only `title` and `lead` in `content/<lang>/<section>/_index.md`. Teaching also has `supervision_title` and `supervision_text`. Keep the `outputs` line on news, events and publications.

## Courses and resources

In `data/courses.yaml`, `level` is `msc`, `phd` or `bsc`, and `msc` and `phd` are shown as graduate courses. `instructors` are person ids. `url`, `term_fa`, `term_en`, `location_fa` and `location_en` are optional.

In `data/resources.yaml`, `category` is `code`, `data`, `guide` or `software`. `project` and `publication` are optional ids. `access_fa` and `access_en` are a note for a file that is not public.

## Site settings

The group's details are in `data/site.yaml` (in the admin editor: "Site settings"):

| Field | Effect |
| --- | --- |
| `group_fa`, `group_en`, `university_fa`, `university_en` | Header, footer, page titles and structured data. Required |
| `department_*`, `faculty_*`, `address_*` | Home place line, About facts, Contact, footer and faculty profiles |
| `email`, `phone`, `map` | Contact page, footer and Join buttons. An empty value is hidden |

Layouts read them through `layouts/partials/site-param.html`: `<key>_<lang>`, then `<key>`. A field set to `""` stays empty.

In `hugo.toml`:

| Setting | Effect |
| --- | --- |
| `demo` | `true` shows the sample-data banner, and the content check counts sample values instead of failing on them |
| `github` | The group's GitHub link |
| `nav` | Header menu, in order. Each name is a page or section |
| `credit`, `credit_url` | The footer credit and its link. Empty hides it |
| `languages.*.params.seminar` | The weekly seminar line |

Labels for buttons, roles and empty states are in `i18n/fa.toml` and `i18n/en.toml`. Add a new key to both files.

### Publishing a hidden section

News, Events, Teaching and Resources are unpublished on purpose. To publish one, remove `build` and `cascade` from its `_index.md` in both languages, and add its name to `nav`.

## Checking your changes

```bash
python3 scripts/check_content.py
hugo server --baseURL http://localhost:1313/
```

Open the Persian and English versions of every page you changed. If the checker reports a missing module, install its packages once, in a virtual environment if needed:

```bash
python3 -m venv .venv && .venv/bin/pip install -r scripts/requirements.txt
.venv/bin/python scripts/check_content.py
```

Each problem is reported on one line, with the file and line number:

```text
data/people/karimi.yaml:8: error: unknown field 'adviser' (did you mean 'advisors'?); it is ignored by the site
data/publications/karimi2026edge.yaml:3: error: authors[0]: no person with id 'karimy' (did you mean 'karimi'?). Write an outside author as a name, such as "A. External"
data/areas/iot.yaml:9: warning: summary: has summary_fa but no summary_en, so the English page leaves it out
```

| Level | Meaning | On a pull request |
| --- | --- | --- |
| error | Broken or invalid: an unknown field or id, a missing file, a value that is not allowed, a duplicate id or key, a broken link | Fails the check |
| warning | Probably a mistake: one language only, a paper with no venue or no member author, a graduate with no thesis entry, a photo linked from another site | Shown on the line; does not fail |
| demo | Sample data, counted while `demo = true` | Becomes an error when `demo = false` |

Options:

- `--gaps` lists what each person, paper and project is still missing, such as a photo, bio, CV, supervisor, venue or DOI. Use it to ask members for exactly what is needed.
- `--demo` lists every sample value.
- `--built public` also checks every internal link and anchor in a built site (run `hugo -d public` first). Add `--links-only` to skip the content checks.
- `--strict` fails on warnings too.

On a pull request, problems appear as annotations on the changed lines. GitHub shows only a limited number of annotations per step, so the job summary lists every problem, together with what is still missing.

**Editor support.** In VS Code or Cursor, install the YAML extension (`redhat.vscode-yaml`) and add this to your workspace settings. You then get field names as you type, each field's description on hover, and a red underline under an unknown field or a value that is not allowed.

```json
"yaml.schemas": {
  "./schemas/person.schema.json": "/data/people/*.yaml",
  "./schemas/project.schema.json": "/data/projects/*.yaml",
  "./schemas/area.schema.json": "/data/areas/*.yaml",
  "./schemas/event.schema.json": "/data/events/*.yaml",
  "./schemas/publications.schema.json": "/data/publications/*.yaml",
  "./schemas/courses.schema.json": "/data/courses.yaml",
  "./schemas/resources.schema.json": "/data/resources.yaml"
}
```
