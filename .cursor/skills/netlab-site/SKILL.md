---
name: netlab-site
description: Use when adding, editing or removing content on the MCTN Hugo site in this repo, such as a person, paper or publication, project, research area, course, event, news item, resource, or the Home, About, Join or Contact pages. Keeps edits inside the existing data and content model.
---

# Editing MCTN site content

Bilingual Hugo site: Persian at `/` (`content/fa`), English at `/en/` (`content/en`), shared records in `data/`. Full field lists are in `README.md`. Read the relevant section there before adding a record. Do not add a database, a framework or new page types.

## Rules that are easy to get wrong

- **One YAML file per person, project, research area and event**: `data/people/<id>.yaml`, `data/projects/<id>.yaml`, `data/areas/<id>.yaml`, `data/events/<id>.yaml`. The filename is the id and the URL. Do not add Markdown pages beside the `_content.gotmpl` adapters.
- **Publications, courses and resources are lists**, in `data/publications.yaml`, `data/courses.yaml` and `data/resources.yaml`. A paper is `/publications/#<id>`, never its own page.
- **Every public string has both `_fa` and `_en`.** Change both languages in the same edit. News is a pair of Markdown files, `content/fa/news/<id>.md` and `content/en/news/<id>.md`, with the same `translationKey`.
- **Cross-links use ids only**, never names or URLs: `authors`, `members`, `advisors`, `areas`, `publications`, `speaker`, `instructors`.
- **Before deleting a record, search the repo for its id** and remove every reference.
- **`photo`, `cv`, `cv_fa`, `cv_en`, `pdf`, `slides` paths have no leading slash** and point at files under `static/` (`people/karimi.jpg` means `static/people/karimi.jpg`).
- **Every person field except `name_fa`, `name_en` and `role` is optional.** Leave a field empty rather than writing placeholder text: the page hides headings, buttons and links that have no data, and a missing photo shows the default silhouette. `data/people/ahmadi.yaml` is the smallest valid record.
- **News, Events, Teaching and Resources are unpublished on purpose** (`build.render: never` and `list: never`, cascaded, in their `_index.md`). Their files and data stay in the repo. Do not add them back to `nav` in `hugo.toml`, the footer, the home page or any public link unless asked. In templates, link to a section by name only through `partial "published.html" "<name>"`, never through `site.GetPage` directly.
- Keep the tone academic: plain, factual headings and link text that name the content or destination. No slogans or marketing adjectives. Sample data stays fictional while `demo = true`.

## Check your change

```bash
hugo server --baseURL http://localhost:1313/
```

Open the Persian (`/`) and English (`/en/`) versions of every page you touched.
