/* Phone-friendly article editor. Talks to the GitHub API with a token you paste once.
 *
 * Saving makes ONE commit containing the Markdown and any new photos (in inbox/<slug>/).
 * The "Build articles" GitHub Action then scans the photos, builds the page and commits it.
 * See articles/README.md.
 */
(function () {
    'use strict';

    var REPO = 'GregKosmo/gregkosmo.github.io';
    var BRANCH = 'master';
    var API = 'https://api.github.com/repos/' + REPO;
    var TOKEN_KEY = 'adminToken';
    var MAX_PX = 2000;      // longest side of an uploaded photo
    var JPEG_QUALITY = 0.88;
    var FIELDS = ['title', 'kicker', 'intro', 'author'];

    var app = document.getElementById('app');
    var themeButton = document.getElementById('theme-toggle');
    if (themeButton && window.toggleTheme) {
        themeButton.addEventListener('click', window.toggleTheme);
    }

    // ---------------------------------------------------------------- helpers
    function h(tag, props) {
        var el = document.createElement(tag);
        Object.keys(props || {}).forEach(function (k) {
            var v = props[k];
            if (k === 'class') el.className = v;
            else if (k.indexOf('on') === 0) el.addEventListener(k.slice(2), v);
            else if (k === 'value' || k === 'disabled' || k === 'textContent') el[k] = v;
            else el.setAttribute(k, v);
        });
        for (var i = 2; i < arguments.length; i++) {
            var c = arguments[i];
            if (c === null || c === undefined || c === false) continue;
            el.appendChild(typeof c === 'string' ? document.createTextNode(c) : c);
        }
        return el;
    }

    function clear(el) {
        while (el.firstChild) el.removeChild(el.firstChild);
    }

    function sleep(ms) {
        return new Promise(function (r) { setTimeout(r, ms); });
    }

    var memoryToken = null;   // used when the browser blocks storage

    function getToken() {
        try { return localStorage.getItem(TOKEN_KEY) || memoryToken; } catch (e) { return memoryToken; }
    }

    function setToken(t) {
        memoryToken = t;
        try {
            if (t) localStorage.setItem(TOKEN_KEY, t); else localStorage.removeItem(TOKEN_KEY);
        } catch (e) { /* storage blocked: you'll be asked again next time */ }
    }

    function gh(path, opts) {
        opts = opts || {};
        var headers = {
            'Authorization': 'Bearer ' + getToken(),
            'Accept': 'application/vnd.github+json',
            'X-GitHub-Api-Version': '2022-11-28'
        };
        if (opts.body) headers['Content-Type'] = 'application/json';
        return fetch(API + path, {
            method: opts.method || 'GET',
            headers: headers,
            body: opts.body ? JSON.stringify(opts.body) : undefined,
            cache: 'no-store'
        }).then(function (res) {
            if (res.ok) return res.status === 204 ? null : res.json();
            return res.json().catch(function () { return {}; }).then(function (data) {
                var err = new Error(data.message || res.statusText || 'Request failed');
                err.status = res.status;
                throw err;
            });
        });
    }

    function decodeBase64Text(b64) {
        var bin = atob(b64.replace(/\s/g, ''));
        var bytes = Uint8Array.from(bin, function (c) { return c.charCodeAt(0); });
        return new TextDecoder().decode(bytes);
    }

    function blobToBase64(blob) {
        return new Promise(function (resolve, reject) {
            var r = new FileReader();
            r.onload = function () { resolve(String(r.result).split(',')[1]); };
            r.onerror = function () { reject(new Error('Could not read a photo')); };
            r.readAsDataURL(blob);
        });
    }

    function slugify(s) {
        return s.toLowerCase().replace(/&/g, ' and ').replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '');
    }

    function today() {
        var d = new Date();
        function p(n) { return (n < 10 ? '0' : '') + n; }
        return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate());
    }

    // ----------------------------------------------------------- Markdown file
    function parseArticle(text) {
        var m = text.match(/^---\s*\n([\s\S]*?)\n---\s*\n?([\s\S]*)$/);
        var meta = [];
        var body = text;
        if (m) {
            body = m[2];
            m[1].split('\n').forEach(function (line) {
                var i = line.indexOf(':');
                if (i > 0) meta.push([line.slice(0, i).trim().toLowerCase(), line.slice(i + 1).trim()]);
            });
        }
        return { meta: meta, body: body.replace(/^\n+/, '') };
    }

    function metaGet(meta, key) {
        for (var i = 0; i < meta.length; i++) if (meta[i][0] === key) return meta[i][1];
        return '';
    }

    function metaSet(meta, key, value) {
        for (var i = 0; i < meta.length; i++) {
            if (meta[i][0] === key) { meta[i][1] = value; return; }
        }
        meta.push([key, value]);
    }

    function serialize(meta, body) {
        var lines = meta.filter(function (kv) { return kv[1] !== ''; }).map(function (kv) { return kv[0] + ': ' + kv[1]; });
        return '---\n' + lines.join('\n') + '\n---\n\n' + body.replace(/^\n+/, '').replace(/\s+$/, '') + '\n';
    }

    var IMAGE_LINE = /^!\[(.*?)\]\(\s*(\S+?)(?:\s+"(.*)")?\s*\)\s*$/gm;

    function referencedStems(body) {
        var out = [];
        var m;
        IMAGE_LINE.lastIndex = 0;
        while ((m = IMAGE_LINE.exec(body))) out.push({ stem: m[2].split('#')[0].replace(/\.[^./]+$/, ''), alt: m[1] });
        return out;
    }

    // ------------------------------------------------------------------ photos
    function loadImage(file) {
        return new Promise(function (resolve, reject) {
            var url = URL.createObjectURL(file);
            var img = new Image();
            img.onload = function () { URL.revokeObjectURL(url); resolve(img); };
            img.onerror = function () {
                URL.revokeObjectURL(url);
                reject(new Error('Could not open ' + file.name + ' as a photo'));
            };
            img.src = url;
        });
    }

    // Shrink on the phone so uploads stay small. The browser applies the camera's rotation.
    function shrink(file) {
        return loadImage(file).then(function (img) {
            var scale = Math.min(1, MAX_PX / Math.max(img.naturalWidth, img.naturalHeight));
            var canvas = document.createElement('canvas');
            canvas.width = Math.round(img.naturalWidth * scale);
            canvas.height = Math.round(img.naturalHeight * scale);
            canvas.getContext('2d').drawImage(img, 0, 0, canvas.width, canvas.height);
            return new Promise(function (resolve, reject) {
                canvas.toBlob(function (b) {
                    if (b) resolve(b); else reject(new Error('Could not shrink ' + file.name));
                }, 'image/jpeg', JPEG_QUALITY);
            });
        });
    }

    // ------------------------------------------------------------------- views
    var session = null;   // the article being edited
    var knownSlugs = [];  // slugs of the articles in the repo, to avoid clashes

    function showSignIn(message) {
        clear(app);
        var input = h('input', { type: 'password', id: 'token', autocomplete: 'off', autocapitalize: 'off', spellcheck: 'false' });
        var status = h('div', { class: 'status' + (message ? ' error' : '') }, message || '');
        var go = h('button', {
            type: 'button', onclick: function () {
                var t = input.value.trim();
                if (!t) return;
                go.disabled = true;
                setToken(t);
                status.className = 'status';
                status.textContent = 'Checking…';
                gh('').then(function (repo) {
                    if (repo.permissions && !repo.permissions.push) {
                        throw new Error('This token can read the repo but not write to it. Give it Contents: Read and write.');
                    }
                    showList();
                }).catch(function (e) {
                    setToken(null);
                    go.disabled = false;
                    status.className = 'status error';
                    status.textContent = e.status === 401 ? 'GitHub did not accept that token.' : e.message;
                });
            }
        }, 'Sign in');
        app.appendChild(h('div', {},
            h('h1', {}, 'Admin'),
            h('p', {}, 'Paste a GitHub token to write and edit articles. It is kept in this browser only.'),
            h('p', { class: 'hint' }, 'Create one at ',
                h('a', { href: 'https://github.com/settings/personal-access-tokens/new', target: '_blank', rel: 'noopener noreferrer' }, 'github.com/settings/personal-access-tokens/new'),
                ': repository access “Only select repositories” → ' + REPO + '; permissions Contents: Read and write, and (optional, for build status) Actions: Read-only. Set an expiry date.'),
            h('label', { for: 'token' }, 'Token'),
            input,
            h('div', { class: 'actions' }, go),
            status
        ));
    }

    function signOut() {
        setToken(null);
        showSignIn();
    }

    function showList() {
        clear(app);
        var list = h('div', {}, 'Loading…');
        app.appendChild(h('div', {},
            h('h1', {}, 'Articles'),
            h('div', { class: 'actions' },
                h('button', { type: 'button', onclick: function () { openEditor(null); } }, 'New article'),
                h('button', { type: 'button', onclick: signOut }, 'Sign out')),
            list));
        gh('/contents/articles?ref=' + BRANCH).then(function (items) {
            clear(list);
            var articles = items.filter(function (i) { return /\.md$/.test(i.name) && i.name !== 'README.md'; });
            if (!articles.length) list.appendChild(h('p', {}, 'No articles yet.'));
            articles.forEach(function (a) {
                var slug = a.name.replace(/\.md$/, '');
                list.appendChild(h('div', { class: 'list-item' },
                    h('span', {}, slug),
                    h('button', { type: 'button', onclick: function () { openEditor(slug); } }, 'Edit')));
            });
            knownSlugs = articles.map(function (a) { return a.name.replace(/\.md$/, ''); });
        }).catch(function (e) {
            if (e.status === 401 || e.status === 403) return showSignIn('That token no longer works: ' + e.message);
            clear(list);
            list.appendChild(h('div', { class: 'status error' }, e.message));
        });
    }

    function openEditor(slug) {
        clear(app);
        app.appendChild(h('p', {}, 'Loading…'));
        var existingSlugs = knownSlugs;
        if (!slug) {
            startEditor({ slug: '', isNew: true, meta: [['title', ''], ['kicker', ''], ['intro', ''], ['author', 'Gregory Kosmacek']], body: '', stems: [], existingSlugs: existingSlugs });
            return;
        }
        Promise.all([
            gh('/contents/articles/' + slug + '.md?ref=' + BRANCH),
            gh('/contents/assets/articles/' + slug + '?ref=' + BRANCH).catch(function () { return []; })
        ]).then(function (res) {
            var parsed = parseArticle(decodeBase64Text(res[0].content));
            var stems = res[1].filter(function (f) { return /-800\.webp$/.test(f.name); })
                .map(function (f) { return f.name.replace(/-800\.webp$/, ''); });
            startEditor({ slug: slug, isNew: false, meta: parsed.meta, body: parsed.body, stems: stems, existingSlugs: existingSlugs });
        }).catch(function (e) {
            clear(app);
            app.appendChild(h('div', { class: 'status error' }, e.message));
            app.appendChild(h('button', { type: 'button', onclick: showList }, 'Back'));
        });
    }

    function startEditor(s) {
        session = s;
        s.photos = s.stems.map(function (stem) {
            return { stem: stem, name: stem + '.jpg', thumb: 'assets/articles/' + s.slug + '/' + stem + '-800.webp', blob: null, alt: '', caption: '', layout: '' };
        });
        var draftKey = 'adminDraft:' + (s.slug || '(new)');

        clear(app);
        var inputs = {};
        FIELDS.forEach(function (f) {
            inputs[f] = h('input', { type: 'text', id: 'f-' + f, value: metaGet(s.meta, f), autocomplete: 'off' });
        });
        var slugInput = h('input', { type: 'text', id: 'f-slug', value: s.slug, autocapitalize: 'off', autocomplete: 'off', spellcheck: 'false' });
        var body = h('textarea', { id: 'f-body', spellcheck: 'true' });
        body.value = s.body;
        var photoBox = h('div', {});
        var status = h('div', { class: 'status' });
        var fileInput = h('input', { type: 'file', accept: 'image/*', multiple: 'multiple', class: 'hidden', id: 'file' });
        var saveButton;

        function say(text, isError) {
            clear(status);
            status.className = 'status' + (isError ? ' error' : '');
            if (text) status.appendChild(typeof text === 'string' ? document.createTextNode(text) : text);
        }

        function spaced(before, after, snippet) {
            var pre = before.length === 0 || /\n\n$/.test(before) ? '' : /\n$/.test(before) ? '\n' : '\n\n';
            var post = /^\n\n/.test(after) ? '' : /^\n/.test(after) ? '\n' : '\n\n';
            return pre + snippet + post;
        }

        function insert(snippet) {
            var start = body.selectionStart;
            var end = body.selectionEnd;
            var text = spaced(body.value.slice(0, start), body.value.slice(end), snippet);
            body.setRangeText(text, start, end, 'end');
            saveDraft();
        }

        function renderPhotos() {
            clear(photoBox);
            if (!s.photos.length) return;
            photoBox.appendChild(h('p', { class: 'hint' }, 'Photos: add alt text (what is in the photo), then tap Insert to put it in the text at the cursor.'));
            s.photos.forEach(function (p) {
                var alt = h('input', { type: 'text', placeholder: 'Alt text (required)', value: p.alt, autocomplete: 'off' });
                var cap = h('input', { type: 'text', placeholder: 'Caption (optional)', value: p.caption, autocomplete: 'off' });
                alt.addEventListener('input', function () { p.alt = alt.value; });
                cap.addEventListener('input', function () { p.caption = cap.value; });
                var layout = h('select', { 'aria-label': 'Layout' },
                    h('option', { value: '' }, 'Layout: automatic'),
                    h('option', { value: 'left' }, 'Layout: left, text wraps'),
                    h('option', { value: 'right' }, 'Layout: right, text wraps'),
                    h('option', { value: 'wide' }, 'Layout: full width'));
                layout.value = p.layout;
                layout.addEventListener('change', function () { p.layout = layout.value; });
                var add = h('button', {
                    type: 'button', onclick: function () {
                        var a = p.alt.replace(/[\[\]\n]/g, ' ').trim();
                        if (!a) { say('Add alt text for the photo first.', true); alt.focus(); return; }
                        var c = p.caption.replace(/["\n]/g, "'").trim();
                        insert('![' + a + '](' + p.name + (p.layout ? '#' + p.layout : '') + (c ? ' "' + c + '"' : '') + ')');
                        say('Inserted ' + p.name + ' into the text.');
                    }
                }, 'Insert');
                photoBox.appendChild(h('div', { class: 'photo' },
                    h('img', { src: p.thumb, alt: '' }),
                    h('div', { class: 'fields' }, alt, cap, layout, h('div', { class: 'actions' }, add,
                        h('span', { class: 'tag' }, p.blob ? 'New, uploads when you save' : 'Already on the site')))));
            });
        }

        function addFiles(files) {
            var chain = Promise.resolve();
            Array.prototype.forEach.call(files, function (file) {
                chain = chain.then(function () {
                    say('Preparing ' + file.name + '…');
                    return shrink(file).then(function (blob) {
                        var base = slugify(file.name.replace(/\.[^.]+$/, '')) || 'photo';
                        var stem = base;
                        var n = 2;
                        while (s.photos.some(function (p) { return p.stem === stem; })) stem = base + '-' + n++;
                        s.photos.unshift({ stem: stem, name: stem + '.jpg', thumb: URL.createObjectURL(blob), blob: blob, alt: '', caption: '', layout: '' });
                    });
                });
            });
            chain.then(function () { say(''); renderPhotos(); }).catch(function (e) { say(e.message, true); renderPhotos(); });
        }

        fileInput.addEventListener('change', function () {
            addFiles(fileInput.files);
            fileInput.value = '';
        });

        // ---- drafts: text survives an accidental reload
        function currentFields() {
            var f = { body: body.value, slug: slugInput.value };
            FIELDS.forEach(function (k) { f[k] = inputs[k].value; });
            return f;
        }
        var draftTimer = null;
        function saveDraft() {
            clearTimeout(draftTimer);
            draftTimer = setTimeout(function () {
                try { localStorage.setItem(draftKey, JSON.stringify(currentFields())); } catch (e) { /* ignore */ }
            }, 400);
        }
        function clearDraft() {
            clearTimeout(draftTimer);
            try { localStorage.removeItem(draftKey); } catch (e) { /* ignore */ }
        }
        function applyFields(f) {
            body.value = f.body || '';
            slugInput.value = f.slug || s.slug;
            FIELDS.forEach(function (k) { inputs[k].value = f[k] || ''; });
        }
        [body, slugInput].concat(FIELDS.map(function (k) { return inputs[k]; })).forEach(function (el) {
            el.addEventListener('input', saveDraft);
        });

        // ---- save: one commit with the Markdown and the new photos
        function validate() {
            var f = currentFields();
            var slug = s.isNew ? slugify(f.slug || f.title) : s.slug;
            if (!f.title.trim()) return { error: 'Add a title.' };
            if (!slug) return { error: 'Add a URL name (letters, numbers, dashes).' };
            if (s.isNew && s.existingSlugs.indexOf(slug) !== -1) return { error: 'An article called “' + slug + '” already exists. Change the URL name.' };
            var known = {};
            s.photos.forEach(function (p) { known[p.stem] = p; });
            var used = referencedStems(f.body);
            for (var i = 0; i < used.length; i++) {
                if (!known[used[i].stem]) return { error: 'The text uses a photo called “' + used[i].stem + '” that has not been added. Use the Add photos button.' };
                if (!used[i].alt.trim()) return { error: 'Every photo needs alt text: the part in the square brackets.' };
            }
            return { slug: slug, fields: f, uploads: s.photos.filter(function (p) { return p.blob && used.some(function (u) { return u.stem === p.stem; }); }) };
        }

        function commit(slug, fields, uploads) {
            var meta = s.meta.map(function (kv) { return kv.slice(); });
            FIELDS.forEach(function (k) { metaSet(meta, k, fields[k].replace(/\s*\n\s*/g, ' ').trim()); });
            var text = serialize(meta, fields.body);
            var parentSha;
            return gh('/git/ref/heads/' + BRANCH).then(function (ref) {
                parentSha = ref.object.sha;
                return gh('/git/commits/' + parentSha);
            }).then(function (parent) {
                var entries = [];
                var jobs = uploads.map(function (p) {
                    return blobToBase64(p.blob).then(function (b64) {
                        return gh('/git/blobs', { method: 'POST', body: { content: b64, encoding: 'base64' } });
                    }).then(function (blob) {
                        entries.push({ path: 'inbox/' + slug + '/' + p.name, mode: '100644', type: 'blob', sha: blob.sha });
                    });
                });
                return Promise.all(jobs).then(function () {
                    return gh('/git/blobs', { method: 'POST', body: { content: text, encoding: 'utf-8' } });
                }).then(function (blob) {
                    entries.push({ path: 'articles/' + slug + '.md', mode: '100644', type: 'blob', sha: blob.sha });
                    return gh('/git/trees', { method: 'POST', body: { base_tree: parent.tree.sha, tree: entries } });
                });
            }).then(function (tree) {
                var message = (s.isNew ? 'Add article: ' : 'Update article: ') + fields.title.trim() +
                    (uploads.length ? ' (' + uploads.length + ' photo' + (uploads.length === 1 ? '' : 's') + ')' : '');
                return gh('/git/commits', { method: 'POST', body: { message: message, tree: tree.sha, parents: [parentSha] } });
            }).then(function (c) {
                return gh('/git/refs/heads/' + BRANCH, { method: 'PATCH', body: { sha: c.sha } }).then(function () { return c.sha; });
            });
        }

        function watchBuild(sha, output) {
            var link = h('a', { href: '/' + output, target: '_blank', rel: 'noopener noreferrer' }, 'Open the page');
            function finished(text) { say(h('span', {}, text + ' ', link)); }
            var tries = 0;
            function poll() {
                return sleep(5000).then(function () {
                    return gh('/actions/workflows/articles.yml/runs?head_sha=' + sha);
                }).then(function (r) {
                    var run = r.workflow_runs && r.workflow_runs[0];
                    if (run && run.status === 'completed') {
                        if (run.conclusion === 'success') {
                            // new scans now exist: refresh the "already on the site" list
                            s.photos.forEach(function (p) { p.blob = null; });
                            renderPhotos();
                            return finished('Built. The site updates in about a minute.');
                        }
                        return say(h('span', {}, 'The build failed. Your text is saved in the repo, but the page was not updated. ',
                            h('a', { href: run.html_url, target: '_blank', rel: 'noopener noreferrer' }, 'See why')), true);
                    }
                    if (++tries > 36) return finished('Still building after 3 minutes. Check back shortly.');
                    say(run ? 'Building the page…' : 'Waiting for the build to start…');
                    return poll();
                }).catch(function (e) {
                    if (e.status === 403 || e.status === 404) return finished('Saved. The page updates in a minute or two (the token cannot read build status).');
                    return finished('Saved, but could not check the build: ' + e.message + '.');
                });
            }
            return poll();
        }

        function save() {
            var v = validate();
            if (v.error) return say(v.error, true);
            saveButton.disabled = true;
            say('Saving' + (v.uploads.length ? ' ' + v.uploads.length + ' photo(s) and the text' : '') + '…');
            var output = metaGet(s.meta, 'output') || v.slug + '.html';
            commit(v.slug, v.fields, v.uploads).then(function (sha) {
                clearDraft();
                s.isNew = false;
                s.slug = v.slug;
                s.meta = s.meta.map(function (kv) { return kv; });
                slugInput.disabled = true;
                draftKey = 'adminDraft:' + v.slug;
                say('Saved. Building the page…');
                return watchBuild(sha, output);
            }).catch(function (e) {
                if (e.status === 401) return showSignIn('Your token stopped working: ' + e.message);
                var conflict = e.status === 422 || e.status === 409;
                say(conflict ? 'The site changed while you were saving (probably the build bot). Tap Save again.' : 'Could not save: ' + e.message, true);
            }).then(function () { saveButton.disabled = false; });
        }

        saveButton = h('button', { type: 'button', onclick: save }, 'Save');

        app.appendChild(h('div', {},
            h('h1', {}, s.isNew ? 'New article' : s.slug),
            h('div', { class: 'actions' }, h('button', { type: 'button', onclick: function () { showList(); } }, '← All articles')),
            status,
            h('label', { for: 'f-title' }, 'Title'), inputs.title,
            s.isNew ? h('div', {}, h('label', { for: 'f-slug' }, 'URL name'), slugInput,
                h('p', { class: 'hint' }, 'Leave empty to use the title. Cannot be changed after saving.')) : null,
            h('label', { for: 'f-kicker' }, 'Kicker (small label above the title)'), inputs.kicker,
            h('label', { for: 'f-intro' }, 'Intro (one line under the title)'), inputs.intro,
            h('label', { for: 'f-author' }, 'Author'), inputs.author,
            h('label', { for: 'f-body' }, 'Text'),
            h('p', { class: 'hint' }, 'Markdown. “## Heading” starts a dated entry; put the date on the next line.'),
            body,
            h('div', { class: 'actions' },
                h('button', { type: 'button', onclick: function () { insert('## New entry\n' + today()); } }, 'Add entry'),
                h('button', { type: 'button', onclick: function () { fileInput.click(); } }, 'Add photos'),
                saveButton),
            fileInput,
            photoBox
        ));
        renderPhotos();

        // offer a saved draft if it differs from what was loaded
        try {
            var raw = localStorage.getItem(draftKey);
            if (raw) {
                var draft = JSON.parse(raw);
                var now = currentFields();
                var differs = Object.keys(now).some(function (k) { return (draft[k] || '') !== now[k]; });
                if (differs) {
                    say(h('span', {}, 'You have unsaved changes from earlier. ',
                        h('button', { type: 'button', onclick: function () { applyFields(draft); say('Restored.'); } }, 'Restore'), ' ',
                        h('button', { type: 'button', onclick: function () { clearDraft(); say(''); } }, 'Discard')));
                }
            }
        } catch (e) { /* ignore */ }
    }

    // ------------------------------------------------------------------- start
    if (getToken()) showList(); else showSignIn();
})();
