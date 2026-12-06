/**
 * MCTN profile form → pull request.
 *
 * Paste this file into a new Apps Script project (script.google.com), set the Script Properties below, then run
 * setup() once. Setup steps and troubleshooting: docs/profile-form.md in the site repository.
 *
 * This script stays small on purpose: it builds the form from intake/form.json, turns each response into a bundle
 * (submission.json + the uploaded files) and hands it to GitHub, where scripts/intake.py does the real work.
 *
 * Script Properties (Project Settings → Script Properties):
 *   GITHUB_TOKEN  fine-grained token for the staging repository only: Contents and Pull requests, read and write
 *   GITHUB_REPO   owner/name, default SaeedMPro/hugo-static-website
 *   GITHUB_BASE   branch to start from, default main
 *   ADMINS        comma-separated Google emails allowed to submit for another member
 *   MODE          dry-run (default: only logs), auto (sends to GitHub) or manual (only "Export for the site")
 *   FORM_SPEC_URL default: intake/form.json on GITHUB_BASE
 * Set by setup(): FORM_ID, SHEET_ID, ADMIN_TITLE.
 */

var PROPS = PropertiesService.getScriptProperties();

function cfg_() {
  var p = PROPS.getProperties();
  var repo = p.GITHUB_REPO || 'SaeedMPro/hugo-static-website';
  var base = p.GITHUB_BASE || 'main';
  return {
    token: p.GITHUB_TOKEN || '',
    repo: repo,
    base: base,
    admins: (p.ADMINS || '').toLowerCase().split(',').map(function (s) { return s.trim(); }).filter(String),
    mode: p.MODE || 'dry-run',
    specUrl: p.FORM_SPEC_URL || 'https://raw.githubusercontent.com/' + repo + '/' + base + '/intake/form.json',
    formId: p.FORM_ID,
    sheetId: p.SHEET_ID,
    adminTitle: p.ADMIN_TITLE || ''
  };
}

// ---------------------------------------------------------------------------------------------------------------------
// Setup: build the form, the responses sheet and the triggers.

function setup() {
  var c = cfg_();
  if (c.formId) throw new Error('Setup has already run (FORM_ID is set). Delete FORM_ID to build a new form.');
  var spec = JSON.parse(UrlFetchApp.fetch(c.specUrl).getContentText('UTF-8'));
  var form = FormApp.create(spec.title).setDescription(spec.description);
  try {
    form.setEmailCollectionType(FormApp.EmailCollectionType.VERIFIED);
  } catch (e) {
    form.setCollectEmail(true);
  }
  form.setAllowResponseEdits(true).setProgressBar(true)
    .setConfirmationMessage('ممنون. پس از بررسی، صفحه شما در سایت به‌روز می‌شود. برای تغییر بعدی، همین پاسخ را ویرایش کنید.');

  var pages = {}, roleItems = [], uploads = [], adminTitle = '';
  spec.sections.forEach(function (section, i) {
    if (i > 0) pages[section.id] = form.addPageBreakItem().setTitle(section.title);
    section.questions.forEach(function (q) {
      var item;
      if (q.type === 'file') {
        uploads.push(section.title + ' → ' + q.title + (q.accept ? ' (' + q.accept + ', up to ' + (q.max_files || 1) +
          ' file' + ((q.max_files || 1) > 1 ? 's' : '') + ')' : ''));
        return;  // Google cannot create upload questions from a script; added by hand (see the log)
      } else if (q.type === 'paragraph') {
        item = form.addParagraphTextItem();
      } else if (q.type === 'choice') {
        item = form.addMultipleChoiceItem();
        roleItems.push({item: item, q: q});
      } else if (q.type === 'checkbox') {
        item = form.addCheckboxItem().setChoiceValues(q.choices.map(function (ch) { return ch.label; }));
      } else {
        item = form.addTextItem();
        var v = textValidation_(q.kind);
        if (v) item.setValidation(v);
      }
      item.setTitle(q.title);
      if (q.help) item.setHelpText(q.help);
      if (q.required) item.setRequired(true);
      if (q.kind === 'admin') adminTitle = q.title;
    });
  });
  // Choices that jump to a section, and a section that skips the next one ("next").
  roleItems.forEach(function (r) {
    r.item.setChoices(r.q.choices.map(function (ch) {
      return ch.goto && pages[ch.goto] ? r.item.createChoice(ch.label, pages[ch.goto]) : r.item.createChoice(ch.label);
    }));
  });
  spec.sections.forEach(function (section, i) {
    var following = spec.sections[i + 1];
    if (section.next && following && pages[following.id]) pages[following.id].setGoToPage(pages[section.next]);
  });

  var ss = SpreadsheetApp.create(spec.title + ' (پاسخ‌ها)');
  form.setDestination(FormApp.DestinationType.SPREADSHEET, ss.getId());
  ss.insertSheet('people').appendRow(['Google email', 'Person id', 'Note']);
  ss.insertSheet('log').appendRow(['Time', 'Mode', 'Respondent', 'Person', 'Branch', 'Result']);
  ScriptApp.newTrigger('onFormSubmit').forForm(form).onFormSubmit().create();
  ScriptApp.newTrigger('onSheetOpen').forSpreadsheet(ss).onOpen().create();
  PROPS.setProperties({FORM_ID: form.getId(), SHEET_ID: ss.getId(), ADMIN_TITLE: adminTitle});

  Logger.log('Form to edit: ' + form.getEditUrl());
  Logger.log('Form to share: ' + form.getPublishedUrl());
  Logger.log('Responses: ' + ss.getUrl());
  Logger.log('Now add these upload questions by hand, with exactly these titles:\n- ' + uploads.join('\n- '));
}

function textValidation_(kind) {
  var b = FormApp.createTextValidation();
  if (kind === 'year') return b.requireTextMatchesPattern('^[0-9۰-۹]{4}$').setHelpText('چهار رقم، مثلاً ۱۴۰۲').build();
  if (kind === 'email') return b.requireTextIsEmail().setHelpText('یک نشانی ایمیل').build();
  if (kind === 'url') return b.requireTextIsUrl().setHelpText('یک لینک کامل، با https://').build();
  return null;
}

// ---------------------------------------------------------------------------------------------------------------------
// Each response becomes a bundle.

function onFormSubmit(e) {
  var lock = LockService.getScriptLock();
  lock.waitLock(30000);
  try {
    handle_(e.response);
  } finally {
    lock.releaseLock();
  }
}

function handle_(response) {
  var c = cfg_(), bundle = null;
  try {
    bundle = bundle_(response, c);
    if (c.mode === 'auto') {
      push_(bundle, c);
      log_(c.mode, bundle, 'sent to GitHub');
    } else {
      log_(c.mode, bundle, c.mode === 'manual' ? 'kept for "Export for the site"' : 'dry run: ' +
        JSON.stringify(bundle.submission).slice(0, 4000));
    }
  } catch (err) {
    log_(c.mode, bundle, 'FAILED: ' + err.message);
    MailApp.sendEmail(Session.getEffectiveUser().getEmail(), 'Profile form: a submission was not sent',
      'The profile form could not send a submission to GitHub.\n\n' + err.message +
      '\n\nUse the "Site → Send again to GitHub" menu in the responses sheet once it is fixed.');
  }
}

function bundle_(response, c) {
  var email = (response.getRespondentEmail() || '').toLowerCase();
  var answers = {}, files = {}, blobs = [], person = '';
  response.getItemResponses().forEach(function (ir, qi) {
    var item = ir.getItem(), title = item.getTitle(), value = ir.getResponse();
    if (item.getType() === FormApp.ItemType.FILE_UPLOAD) {
      files[title] = (value || []).map(function (id, n) {
        var file = DriveApp.getFileById(id), ext = (file.getName().match(/\.[A-Za-z0-9]{1,5}$/) || [''])[0];
        var name = 'upload-' + (qi + 1) + '-' + (n + 1) + ext.toLowerCase();
        blobs.push({name: name, bytes: file.getBlob().getBytes()});
        return name;
      });
    } else if (title === c.adminTitle) {
      if (value && c.admins.indexOf(email) >= 0) person = String(value).trim().toLowerCase();
    } else {
      answers[title] = value;
    }
  });
  person = person || lookupPerson_(email, c);
  var submission = {version: 1, submitted: response.getTimestamp().toISOString(), person: person || null,
                    answers: answers, files: files};  // the Google email is not sent: it never reaches the repository
  var slug = person || 'r-' + digest_(response.getId()).slice(0, 10);
  var json = Utilities.newBlob('').setDataFromString(JSON.stringify(submission, null, 2), 'UTF-8').getBytes();
  return {slug: slug, branch: 'intake/' + slug, email: email, person: person, submission: submission,
          files: [{name: 'submission.json', bytes: json}].concat(blobs)};
}

function lookupPerson_(email, c) {
  if (!email || !c.sheetId) return '';
  var rows = SpreadsheetApp.openById(c.sheetId).getSheetByName('people').getDataRange().getValues();
  for (var i = 1; i < rows.length; i++) {
    if (String(rows[i][0]).trim().toLowerCase() === email) return String(rows[i][1]).trim().toLowerCase();
  }
  return '';
}

function digest_(text) {
  return Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_1, text).map(function (b) {
    return ('0' + (b & 0xff).toString(16)).slice(-2);
  }).join('');
}

// ---------------------------------------------------------------------------------------------------------------------
// GitHub: one commit with the bundle on intake/<slug>, then a repository_dispatch for .github/workflows/intake.yml.

function gh_(c, method, path, body) {
  var options = {method: method, muteHttpExceptions: true, headers: {
    Authorization: 'Bearer ' + c.token, Accept: 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28'}};
  if (body) {
    options.contentType = 'application/json';
    options.payload = JSON.stringify(body);
  }
  var res = UrlFetchApp.fetch('https://api.github.com/repos/' + c.repo + path, options);
  var code = res.getResponseCode(), text = res.getContentText();
  if (code >= 300) {
    var err = new Error('GitHub ' + method.toUpperCase() + ' ' + path + ' answered ' + code + ': ' + text.slice(0, 300));
    err.code = code;
    throw err;
  }
  return text ? JSON.parse(text) : {};
}

function push_(bundle, c) {
  if (!c.token) throw new Error('GITHUB_TOKEN is not set in the Script Properties');
  var head = gh_(c, 'get', '/git/ref/heads/' + c.base).object.sha;
  var baseTree = gh_(c, 'get', '/git/commits/' + head).tree.sha;
  var tree = bundle.files.map(function (f) {
    var blob = gh_(c, 'post', '/git/blobs', {content: Utilities.base64Encode(f.bytes), encoding: 'base64'});
    return {path: '.intake/' + bundle.slug + '/' + f.name, mode: '100644', type: 'blob', sha: blob.sha};
  });
  var treeSha = gh_(c, 'post', '/git/trees', {base_tree: baseTree, tree: tree}).sha;
  var commit = gh_(c, 'post', '/git/commits', {message: 'intake: Profile form submission (' + bundle.slug + ')',
                                               tree: treeSha, parents: [head]}).sha;
  try {  // start the branch again from the base, so a new answer replaces one that is not merged yet
    gh_(c, 'patch', '/git/refs/heads/' + bundle.branch, {sha: commit, force: true});
  } catch (err) {
    if (err.code !== 422 && err.code !== 404) throw err;
    gh_(c, 'post', '/git/refs', {ref: 'refs/heads/' + bundle.branch, sha: commit});
  }
  gh_(c, 'post', '/dispatches', {event_type: 'profile-submission', client_payload: {branch: bundle.branch}});
}

function log_(mode, bundle, result) {
  var c = cfg_();
  Logger.log(result);
  if (!c.sheetId) return;
  SpreadsheetApp.openById(c.sheetId).getSheetByName('log').appendRow([new Date(), mode, bundle ? bundle.email : '',
    bundle ? bundle.person : '', bundle ? bundle.branch : '', result]);
}

// ---------------------------------------------------------------------------------------------------------------------
// The "Site" menu in the responses sheet.

function onSheetOpen() {
  SpreadsheetApp.getUi().createMenu('Site')
    .addItem('Send again to GitHub (selected row)', 'resendSelected')
    .addItem('Export for the site (latest answer of each member)', 'exportForSite')
    .addToUi();
}

function resendSelected() {
  var sheet = SpreadsheetApp.getActiveSheet();
  resendRow(sheet.getActiveRange().getRow(), sheet.getName());
}

/** Sends the response on a row of the responses sheet again. Can also be run from the editor: resendRow(5). */
function resendRow(row, sheetName) {
  var c = cfg_(), ss = SpreadsheetApp.openById(c.sheetId);
  if (c.mode === 'manual') throw new Error('MODE is manual: use "Export for the site" instead');
  var sheet = sheetName ? ss.getSheetByName(sheetName) : ss.getSheets()[0];
  var stamp = sheet.getRange(row, 1).getValue();
  if (!(stamp instanceof Date)) throw new Error('Row ' + row + ' is not a form response');
  var match = FormApp.openById(c.formId).getResponses().filter(function (r) {
    return Math.abs(r.getTimestamp().getTime() - stamp.getTime()) < 2000;
  })[0];
  if (!match) throw new Error('No form response matches row ' + row);
  handle_(match);
}

/** Writes a zip of bundles (the latest answer of each member) to Drive, for: python3 scripts/intake.py export.zip */
function exportForSite() {
  var c = cfg_(), latest = {};
  FormApp.openById(c.formId).getResponses().forEach(function (r) {
    var b = bundle_(r, c), key = b.person || b.email || b.slug;
    if (!latest[key] || latest[key].submission.submitted < b.submission.submitted) latest[key] = b;
  });
  var blobs = [];
  Object.keys(latest).forEach(function (key) {
    latest[key].files.forEach(function (f) {
      blobs.push(Utilities.newBlob(f.bytes, 'application/octet-stream', latest[key].slug + '/' + f.name));
    });
  });
  var stamp = Utilities.formatDate(new Date(), 'Asia/Tehran', 'yyyy-MM-dd-HHmm');
  var file = DriveApp.createFile(Utilities.zip(blobs, 'profile-form-' + stamp + '.zip'));
  var message = Object.keys(latest).length + ' members exported to ' + file.getUrl();
  Logger.log(message);
  try {
    SpreadsheetApp.getUi().alert(message);
  } catch (e) {
    // run from the editor: the log has the link
  }
}
