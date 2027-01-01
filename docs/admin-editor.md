# Admin editor

The site's admin edits pages, publications, people, projects, research areas and the group's details in a web editor, [Pages CMS](https://pagescms.org). No Git, Hugo or YAML is needed. Saves collect into one pull request, and nothing goes live until it is merged.

## راهنمای سریع (برای مدیر سایت)

۱. ایمیل دعوت Pages CMS را باز کنید و با همان ایمیل وارد شوید.
۲. پروژهٔ سایت را باز کنید. در منوی شاخه (branch) بالای صفحه، **content** را انتخاب کنید. همیشه روی همین شاخه کار کنید، نه **main**.
۳. از فهرست کنار صفحه بخش موردنظر را باز کنید: صفحه‌ها، تنظیمات سایت، اعضا، انتشارات، پروژه‌ها یا حوزه‌های پژوهشی.
۴. متن را تغییر دهید و **Save** را بزنید. برای افزودن مورد تازه **Add** و برای حذف، نماد سطل زباله را بزنید.
۵. همهٔ ذخیره‌ها در یک درخواست تغییر با عنوان «Site content updates» جمع می‌شوند. تا وقتی مسئول سایت آن را تأیید نکند، چیزی روی سایت تغییر نمی‌کند.
۶. عکس‌ها را با فرمت JPG یا PNG و رزومه‌ها را با فرمت PDF بارگذاری کنید.

نکته‌ها:
- هر صفحه دو نسخه دارد، فارسی و انگلیسی. هر دو را به‌روز کنید.
- حوزه‌های پژوهشی، استاد راهنما، اعضای پروژه و مقاله‌های پروژه را از فهرست انتخاب کنید؛ با تایپ چند حرف از نام جستجو می‌شود.
- فقط در «نویسندگان» مقاله، برای عضو گروه شناسهٔ او را بنویسید (مثلاً `kaviani`، همان نام فایل او در «اعضا») و برای نویسندهٔ بیرونی نام کامل (مثلاً «A. Smith»).
- مقالهٔ تازه را با **افزودن مقاله** در «انتشارات» بسازید. نام فایل را کوتاه بگذارید، مثل `karimi2026edge`؛ بعداً قابل تغییر نیست.
- عکس تا ۲ مگابایت و رزومه تا ۵ مگابایت. نام فایل‌ها خودکار یکتا می‌شود.
- پیوند **Open page** صفحهٔ همان مورد را روی سایت باز می‌کند. تغییرها فقط بعد از تأیید درخواست تغییر آنجا دیده می‌شوند.
- اگر هنگام ذخیره خطایی دیدید یا مطمئن نبودید، به مسئول سایت خبر دهید.

## How it works

```text
Admin → Pages CMS (branch: content) ── one commit per save ──> branch content
  .github/workflows/content-pr.yml ──> one pull request "Site content updates" (label: content)
  ci.yml checks it ──> the owner reviews and merges ──> hugo.yml deploys staging
  after the merge, the workflow brings content level with main, ready for the next edits
```

| Part | File |
| --- | --- |
| What the editor shows: sections, fields, labels, choices, upload folders | `.pages.yml` |
| Pull request from the `content` branch, and keeping it level with `main` | `.github/workflows/content-pr.yml` |
| Keeps `.pages.yml` in step with `schemas/` | `tests/test_pages_cms.py` |
| The group's name, university, address, email, phone and map link | `data/site.yaml` |

**Rules:**
- Every save is a commit on `content`. Later saves are added to the open pull request, so review the whole diff before merging.
- The editor rewrites the file it saves. Unknown keys are kept, but comments in that file are dropped. The meaning of each field is in its help text in `.pages.yml` and in the [content guide](content.md).
- Photos go to `static/people/` (up to 2 MB), CVs to `static/cv/` (5 MB) and project images to `static/projects/` (3 MB). Each upload gets a unique random name, so two files called `photo.jpg` never replace each other. The saved value has a leading slash, such as `/people/x7f2k9.jpg`, which the site accepts.
- References to other records (research areas, advisors, project members, papers) are picked from a searchable list of names, and the id is saved. Publication authors stay as typed text, because outside authors are written as names.
- Each paper is its own file, `data/publications/<id>.yaml`. When adding one, the editor suggests the file name from the title; a shorter id such as `karimi2026edge` is better, because it becomes the paper's anchor. It cannot be changed after the first save.
- Each member, project, research area, paper and page has an **Open page** link to the live site (production).

## Set up (owner, once per repository)

Do this on staging (`SaeedMPro/hugo-static-website`) first. When the trial works, repeat it on production (`shohrejf/MTCN-lab`).

1. **Token.** The workflow uses the `INTAKE_TOKEN` secret, the same one as the [profile form](profile-form.md). On a new repository, create a fine-grained token for that repository only (Contents and Pull requests, read and write) and add it as the `INTAKE_TOKEN` secret.
2. **The `content` branch.** On GitHub, open the branch menu, type `content` and choose **Create branch: content from main**.
3. **Protect `main`.** In **Settings → Branches → Add branch ruleset** (or **Add rule**), target `main`:
   - **Require a pull request before merging**;
   - **Require status checks to pass**, with the check `build` from CI.

   A save on `main` in the editor is then refused, so every change goes through a pull request.
4. **Install Pages CMS.** Sign in at [app.pagescms.org](https://app.pagescms.org) with GitHub. Install the Pages CMS GitHub App on **this repository only** and open the project. The editor reads `.pages.yml` from the branch you pick.
5. **Invite the admin.** In the project's **Collaborators** settings, invite the admin's email. They need no GitHub account.
6. **Trial.**
   1. On branch `content`, change a publication's title and upload a photo for a member.
   2. A "Site content updates" pull request should appear within a minute or two, and CI should pass.
   3. Merge it, then check the change on the site. The `content` branch should be level with `main` again.
   4. Switch to `main` in the editor and try a save: it should be refused.

## When something goes wrong

- **No pull request appeared.** Open **Actions → Admin editor**. The usual cause is an expired `INTAKE_TOKEN`: create a new token and update the secret, then save again in the editor.
- **"The INTAKE_TOKEN secret is missing".** The repository has a `content` branch but no token yet. Add the secret (set up step 1), then save again in the editor, or rerun the failed job in **Actions → Admin editor**. Until `content` exists, the workflow needs no token and only notes that there is nothing to do.
- **CI fails on the pull request.** The check's summary names the file, the line and the problem, for example an id that does not exist. Fix it in the editor (on `content`) and save. The pull request updates.
- **"content and main change the same lines".** Someone changed the same text through another pull request, such as the profile form. Resolve the conflict in the "Site content updates" pull request on GitHub (**Resolve conflicts**), or ask a developer.
- **A field is missing from the editor.** Add it to `.pages.yml` next to its schema. `tests/test_pages_cms.py` lists schema fields the editor does not offer.

## Cost and dependencies

Pages CMS's hosted version is free, and it needs no server of our own. It only reads and commits through the GitHub App. If it ever goes away, nothing on the site breaks: the content stays in the repository, and files can be edited on GitHub directly, or Pages CMS (open source) can be run by ourselves.
