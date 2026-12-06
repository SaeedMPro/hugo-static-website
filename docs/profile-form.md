# Profile form

Members keep their own profile up to date through one Persian Google Form: photo, bio, CVs, thesis, links and publications. Each answer becomes a pull request on the staging repository. The content check runs on it, and the admin reviews and merges it.

```text
Google Form ── on submit ──> Apps Script ── bundle on branch intake/<id> ──> intake.yml ── scripts/intake.py ──> pull request
                              └─ "Export for the site" ──> zip ──> python3 scripts/intake.py export.zip   (manual path)
```

| Part | File |
| --- | --- |
| Questions, help text and choices | `intake/form.json` |
| Google side: builds the form, sends each answer to GitHub | `intake/apps-script/Code.gs` |
| Turns an answer into content | `scripts/intake.py` |
| Runs the converter and opens the pull request | `.github/workflows/intake.yml` |

**Rules the converter follows:**
- A blank answer never deletes or overwrites anything. A filled answer replaces the field.
- An existing file keeps every line the answer does not change, comments included.
- Photos are resized to at most 1200 px, and their metadata, such as location, is removed.
- DOIs are looked up on doi.org.

## Set up (once)

1. **Token.** In GitHub, go to **Settings → Developer settings → Fine-grained tokens → Generate new token**.
   - Repository access: only `SaeedMPro/hugo-static-website`.
   - Permissions: **Contents** read and write, and **Pull requests** read and write.
   - Set an expiry date and put a reminder in your calendar.
2. **Repository secret.** In the staging repository, go to **Settings → Secrets and variables → Actions → New repository secret**. Name it `INTAKE_TOKEN` and paste the token as its value.
3. **Apps Script.**
   1. Create a new project at [script.google.com](https://script.google.com) and paste in `intake/apps-script/Code.gs`.
   2. In **Project Settings → Script Properties**, add:
      - `GITHUB_TOKEN`: the same token;
      - `ADMINS`: your Google email;
      - `MODE`: `dry-run`.
4. **Build the form.** Choose `setup` in the toolbar, press **Run** and allow the permissions it asks for. The execution log shows three links: the form to edit, the form to share and the responses sheet.
5. **Add the upload questions by hand.** Google does not let a script create them. In the form editor, add these four **File upload** questions. Give each one exactly this title and put it in this section, and set the maximum file size to 10 MB:

   | Section | Title | Files |
   | --- | --- | --- |
   | اطلاعات عضو هیئت علمی | تصویر جلد کتاب‌ها | Images, up to 10 |
   | معرفی و رزومه | عکس | Images, 1 |
   | معرفی و رزومه | رزومه فارسی (PDF) | PDF, 1 |
   | معرفی و رزومه | رزومه انگلیسی (PDF) | PDF, 1 |

6. **Test.**
   1. Submit a test answer and check the `log` tab in the responses sheet: it shows what would be sent.
   2. Set `MODE` to `auto` and submit again.
   3. A pull request titled "Profile: …" should appear on staging, and CI should run on it.
   4. Close the pull request and delete its branch.
7. **Share** the "form to share" link with the group.

## Day to day

- **Each answer** becomes a pull request titled "Profile: name (id)", with the label `profile`, and also `new-member` for someone not on the site yet. Its description lists:
  - every field that changes;
  - the files;
  - the publications added or skipped;
  - anything to check;
  - the content check result.

  Review the diff and merge. The usual staging check and sync to production follow.
- **When a member edits their answer,** the same pull request is replaced with the new version. If nothing differs from the site, no pull request is opened.
- **Ids.** The converter finds the member's page through the `people` tab (Google email → page id), then by their English name. Otherwise it creates a new page id from their family name. If someone who already has a page gets a new one by mistake, add their email and page id to the `people` tab, close the pull request, and use **Site → Send again to GitHub** on their row.
- **Answering for someone else.** As an admin, fill in «برای چه کسی؟ (فقط مدیر سایت)» with their page id, for example `karimi`. The answer is ignored from anyone not listed in `ADMINS`.
- **Removing a field.** Edit the YAML file by hand, because a blank answer never deletes anything.

## When something goes wrong

- **A submission was not sent.** The `log` tab says why, and the script owner gets an email. The usual cause is an expired token: create a new one, update both `INTAKE_TOKEN` and `GITHUB_TOKEN`, then use **Site → Send again to GitHub** on the row.
- **Two profile pull requests conflict.** This happens when both added publications. Merge one, then send the other row again: its branch starts again from the current `main`.
- **The workflow failed.** Open the run: its summary has the converter's report, for example "no consent" or a missing name.
- **Manual path.** Use this when the automation is down or switched off (`MODE` = `manual`):
  1. Choose **Site → Export for the site** in the responses sheet. It saves a zip with the latest answer of each member to Drive.
  2. Download the zip, then run:
     ```bash
     python3 scripts/intake.py ~/Downloads/profile-form-<date>.zip
     ```
  3. Read the report it prints and review `git diff`.
  4. Commit on a branch and open a pull request.

  Resizing photos needs Pillow (`python3-pil` on Debian or Ubuntu, or `pip install Pillow`).

## Changing the form

- Questions, help text and choices live in `intake/form.json`. The converter matches answers by question title, so after changing a title in `form.json`, change it the same way in the Google Form.
- A new field also has to go in the schema and a template: see "Development" in the [README](../README.md).
- To rebuild the form from scratch, delete the `FORM_ID` property and run `setup()` again. This gives a new form link and a new responses sheet.

## Privacy

- **What reaches the repository:** only the answers, and only after the member ticks the consent box.
- **Google account emails** stay in the private responses sheet and never reach the repository. The email shown on the site is the one the member types into the form.
- **Staging pull requests are public,** so an answer can be seen in its pull request before it is merged.
