---
name: netlab-site
description: Use when adding, editing or removing content on the MCTN Hugo site in this repo, such as a person, paper or publication, project, research area, course, event, news item, resource, or the Home, About, Join or Contact pages. Keeps edits inside the existing data and content model.
---

# Editing MCTN site content

Bilingual Hugo site: Persian at `/` (`content/fa`), English at `/en/` (`content/en`), shared records in `data/`. Full field lists are in `docs/content.md`, and the architecture is in `README.md`. Pull requests labelled `profile` come from the profile form (`docs/profile-form.md`, `scripts/intake.py`): review them like any content change. Read the relevant section before adding a record. Do not add a database, a framework or new page types.

## Rules that are easy to get wrong

- **One YAML file per person, project, research area, event and paper**: `data/people/<id>.yaml`, `data/projects/<id>.yaml`, `data/areas/<id>.yaml`, `data/events/<id>.yaml`, `data/publications/<id>.yaml`. The filename is the id and the URL. Do not add Markdown pages beside the `_content.gotmpl` adapters.
- **Courses and resources are lists**, in `data/courses.yaml` and `data/resources.yaml`. A paper is `/publications/#<id>`, never its own page. Templates read papers through `partials/pubs.html`, which adds each file name as `id`.
- **Every public string has both `_fa` and `_en`.** Change both languages in the same edit. News is a pair of Markdown files, `content/fa/news/<id>.md` and `content/en/news/<id>.md`, with the same `translationKey`.
- **Cross-links use ids only**, never names or URLs: `authors`, `members`, `advisors`, `areas`, `publications`, `speaker`, `instructors`. In `authors`, an outside author is a name with a capital letter, a space or Persian letters (`"A. External"`); a lower-case single word must be a person id.
- **A new field goes in the schema too** (`schemas/*.schema.json`), or the content check rejects it as unknown. See "Development" in `README.md`.
- **Before deleting a record, search the repo for its id** and remove every reference.
- **`photo`, `cv`, `cv_fa`, `cv_en`, `pdf`, `slides` paths have no leading slash** and point at files under `static/` (`people/karimi.jpg` means `static/people/karimi.jpg`).
- **Every person field except `name_fa`, `name_en` and `role` is optional.** Leave a field empty rather than writing placeholder text: the page hides headings, buttons and links that have no data, and a missing photo shows the default silhouette. `data/people/ahmadi.yaml` is the smallest valid record.
- **News, Events, Teaching and Resources are unpublished on purpose** (`build.render: never` and `list: never`, cascaded, in their `_index.md`). Their files and data stay in the repo. Do not add them back to `nav` in `hugo.toml`, the footer, the home page or any public link unless asked. In templates, link to a section by name only through `partial "published.html" "<name>"`, never through `site.GetPage` directly.
- Keep the tone academic: plain, factual headings and link text that name the content or destination. No slogans or marketing adjectives. Sample data stays fictional while `demo = true`.

## Check your change

```bash
python3 scripts/check_content.py     # must end with 0 errors; fix warnings unless they are intended
hugo server --baseURL http://localhost:1313/
```

Open the Persian (`/`) and English (`/en/`) versions of every page you touched. After changing a template, also run `python3 -m unittest discover -s tests`.
