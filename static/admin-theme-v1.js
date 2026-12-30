/* 后台「设计版1」交互。只在设计版1 的外壳里加载；不发任何请求，不改表单/接口，
   只做：导航交互、前端搜索筛选、上传预览、步骤条、概览图表、把激活/停用按钮摆到右侧。 */
(function () {
    'use strict';

    var body = document.body;
    if (!body || !body.classList.contains('admin-v1')) return;

    var reduceMotion = false;
    try { reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches; } catch (e) {}

    function $(sel, root) { return (root || document).querySelector(sel); }
    function $all(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }
    function store(key, val) {
        try {
            if (val === undefined) return window.localStorage.getItem(key);
            window.localStorage.setItem(key, val);
        } catch (e) {}
        return null;
    }
    function inModal(el) { return !!el.closest('.modal'); }

    /* ---------- 侧栏 / 菜单 ---------- */
    (function nav() {
        var burger = $('#avBurger');
        var scrim = $('#avScrim');
        var collapseBtn = $('#avCollapseBtn');
        var settingsBtn = $('#avSettingsBtn');
        var pop = $('#avSettingsPop');
        var userBtn = $('#avUserBtn');
        var menu = $('#avUserMenu');

        if (store('av-collapsed') === '1') body.classList.add('av-collapsed');

        function closeDrawer() { body.classList.remove('av-nav-open'); }
        function closePop() { if (pop) { pop.hidden = true; } if (settingsBtn) settingsBtn.setAttribute('aria-expanded', 'false'); }
        function closeMenu() { if (menu) { menu.hidden = true; } if (userBtn) userBtn.setAttribute('aria-expanded', 'false'); }

        if (burger) burger.addEventListener('click', function () { body.classList.toggle('av-nav-open'); });
        if (scrim) scrim.addEventListener('click', closeDrawer);
        if (collapseBtn) collapseBtn.addEventListener('click', function () {
            body.classList.toggle('av-collapsed');
            store('av-collapsed', body.classList.contains('av-collapsed') ? '1' : '0');
        });
        if (settingsBtn && pop) settingsBtn.addEventListener('click', function (e) {
            e.stopPropagation();
            var open = pop.hidden;
            closeMenu();
            pop.hidden = !open;
            settingsBtn.setAttribute('aria-expanded', open ? 'true' : 'false');
        });
        if (userBtn && menu) userBtn.addEventListener('click', function (e) {
            e.stopPropagation();
            var open = menu.hidden;
            closePop();
            menu.hidden = !open;
            userBtn.setAttribute('aria-expanded', open ? 'true' : 'false');
        });
        document.addEventListener('click', function (e) {
            if (pop && !pop.hidden && !pop.contains(e.target)) closePop();
            if (menu && !menu.hidden && !menu.contains(e.target)) closeMenu();
        });
        document.addEventListener('keydown', function (e) {
            if (e.key === 'Escape') { closePop(); closeMenu(); closeDrawer(); }
        });
    })();

    /* ---------- 表格：搜索筛选 / 粘性表头 ---------- */
    var filterables = function () {
        return $all('.av-main table tbody tr, .av-main .list-group-item, .av-main .roster-row').filter(function (el) { return !inModal(el); });
    };
    function applyHide(el) {
        var hide = el.getAttribute('data-av-g') === '1' || el.getAttribute('data-av-l') === '1';
        el.classList.toggle('av-hide', hide);
    }
    function norm(s) { return (s || '').toLowerCase().replace(/\s+/g, ' ').trim(); }

    var globalInput = $('#avGlobalSearch');
    if (globalInput) {
        globalInput.addEventListener('input', function () {
            var q = norm(globalInput.value);
            filterables().forEach(function (el) {
                var miss = q && norm(el.textContent).indexOf(q) === -1;
                el.setAttribute('data-av-g', miss ? '1' : '0');
                applyHide(el);
            });
            $all('.av-table-count').forEach(function (c) { if (c._avUpdate) c._avUpdate(); });
        });
    }

    $all('.av-main .table-responsive').forEach(function (wrap) {
        if (inModal(wrap)) return;
        var table = $('table', wrap);
        if (!table || !table.tBodies.length) return;
        var rows = $all('tr', table.tBodies[0]).filter(function (r) { return r.parentNode === table.tBodies[0]; });
        if (rows.length >= 10) wrap.classList.add('av-sticky');
        if (rows.length < 8) return;

        var tools = document.createElement('div');
        tools.className = 'av-table-tools';
        tools.innerHTML = '<label class="av-table-search"><svg class="av-ico"><use href="#av-i-search"/></svg><input type="search" placeholder="筛选本表…" autocomplete="off"></label><span class="av-table-count"></span>';
        wrap.parentNode.insertBefore(tools, wrap);
        var input = $('input', tools);
        var count = $('.av-table-count', tools);
        function update() {
            var shown = rows.filter(function (r) { return !r.classList.contains('av-hide'); }).length;
            count.textContent = '显示 ' + shown + ' / ' + rows.length;
        }
        count._avUpdate = update;
        input.addEventListener('input', function () {
            var q = norm(input.value);
            rows.forEach(function (r) {
                var miss = q && norm(r.textContent).indexOf(q) === -1;
                r.setAttribute('data-av-l', miss ? '1' : '0');
                applyHide(r);
            });
            update();
        });
        update();
    });

    /* ---------- 上传：拖拽高亮 + 预览缩略图 ---------- */
    document.addEventListener('dragenter', function (e) { if (isFile(e.target)) e.target.classList.add('av-dragging'); }, true);
    document.addEventListener('dragover', function (e) { if (isFile(e.target)) e.target.classList.add('av-dragging'); }, true);
    document.addEventListener('dragleave', function (e) { if (isFile(e.target)) e.target.classList.remove('av-dragging'); }, true);
    document.addEventListener('drop', function (e) { if (isFile(e.target)) e.target.classList.remove('av-dragging'); }, true);
    function isFile(el) { return el && el.tagName === 'INPUT' && el.type === 'file'; }

    var previewUrls = new WeakMap();
    document.addEventListener('change', function (e) {
        var input = e.target;
        if (!isFile(input)) return;
        var rect = input.getBoundingClientRect();
        if (!rect.width && !rect.height) return; // 页面自己隐藏的 input 由页面自己的预览负责
        var box = input.nextElementSibling;
        if (!box || !box.classList || !box.classList.contains('av-previews')) {
            box = document.createElement('div');
            box.className = 'av-previews';
            input.insertAdjacentElement('afterend', box);
        }
        (previewUrls.get(input) || []).forEach(function (u) { try { URL.revokeObjectURL(u); } catch (err) {} });
        var urls = [];
        box.innerHTML = '';
        var files = Array.prototype.slice.call(input.files || []);
        files.slice(0, 24).forEach(function (f) {
            var fig = document.createElement('figure');
            fig.className = 'av-thumb';
            fig.style.margin = '0';
            if (/^image\//.test(f.type)) {
                var u = URL.createObjectURL(f);
                urls.push(u);
                var img = document.createElement('img');
                img.src = u; img.alt = f.name;
                fig.appendChild(img);
            } else {
                var ico = document.createElement('div');
                ico.className = 'av-file-ico';
                ico.textContent = ((f.name.split('.').pop() || 'FILE').slice(0, 5)).toUpperCase();
                fig.appendChild(ico);
            }
            var cap = document.createElement('figcaption');
            cap.textContent = f.name;
            fig.appendChild(cap);
            box.appendChild(fig);
        });
        if (files.length > 24) {
            var more = document.createElement('div');
            more.className = 'av-previews-more';
            more.textContent = '还有 ' + (files.length - 24) + ' 个文件未显示预览（仍会一并上传）';
            box.appendChild(more);
        }
        previewUrls.set(input, urls);
    });

    /* ---------- 课程管理：激活/停用放大放在最右侧，占两行 ---------- */
    $all('tr[data-lesson-id] .lesson-actions').forEach(function (box) {
        var toggle = $('button[onclick^="toggleLessonStatus"]', box);
        var rows = $all(':scope > .lesson-actions-row', box);
        if (!toggle || !rows.length) return;
        var rowsWrap = document.createElement('div');
        rowsWrap.className = 'av-act-rows';
        rows.forEach(function (r) { rowsWrap.appendChild(r); });
        var tw = document.createElement('div');
        tw.className = 'av-act-toggle';
        tw.appendChild(toggle); // 同一个按钮节点，原有点击事件与后续脚本改文字/样式都照常
        box.appendChild(rowsWrap);
        box.appendChild(tw);
    });

    /* 课程管理：把「描述」列并到课程名下面当副标题（只是换位置显示，单元格仍在原处） */
    (function lessonDesc() {
        if (body.getAttribute('data-av-page') !== 'admin_lessons') return;
        var table = $('.av-main table');
        if (!table) return;
        var ths = $all('thead th', table);
        if (!ths[1] || ths[1].textContent.trim() !== '描述') return;
        ths[1].classList.add('av-col-hidden');
        $all('tbody tr[data-lesson-id]', table).forEach(function (tr) {
            var cells = tr.children;
            if (cells.length < 2) return;
            var text = cells[1].textContent.trim();
            if (text) {
                var sub = document.createElement('span');
                sub.className = 'av-subtext';
                sub.textContent = text;
                sub.title = text;
                cells[0].appendChild(sub);
            }
            cells[1].classList.add('av-col-hidden');
            /* 创建时间拆成两行显示（日期 / 时间），仅改显示 */
            var dt = cells[4] && cells[4].textContent.trim().match(/^(\S+)\s+(\S+)$/);
            if (dt && cells[4].children.length === 0) {
                cells[4].innerHTML = '';
                cells[4].appendChild(document.createTextNode(dt[1]));
                cells[4].appendChild(document.createElement('br'));
                cells[4].appendChild(document.createTextNode(dt[2]));
            }
        });
    })();

    /* ---------- 题目管理：三步骤条 ---------- */
    (function steps() {
        if (body.getAttribute('data-av-page') !== 'manage_questions') return;
        var cards = $all('.tab-pane .card').filter(function (c) {
            var h = $('.card-header h5', c);
            return h && /^第[一二三四五六七八九十]步/.test(h.textContent.trim()) && c.offsetParent !== null;
        });
        if (cards.length < 2) return;
        var bar = document.createElement('div');
        bar.className = 'av-steps';
        bar.setAttribute('role', 'navigation');
        bar.setAttribute('aria-label', '上传步骤');
        var btns = cards.map(function (c, i) {
            c.id = c.id || ('av-step-' + (i + 1));
            var label = $('.card-header h5', c).textContent.trim().replace(/^第[一二三四五六七八九十]步[：:]?\s*/, '');
            var b = document.createElement('button');
            b.type = 'button';
            b.className = 'av-step';
            b.innerHTML = '<i>' + (i + 1) + '</i><span></span>';
            $('span', b).textContent = label;
            b.addEventListener('click', function () {
                c.scrollIntoView({ behavior: reduceMotion ? 'auto' : 'smooth', block: 'start' });
            });
            bar.appendChild(b);
            return b;
        });
        cards[0].parentNode.insertBefore(bar, cards[0]);
        function setOn(i) { btns.forEach(function (b, j) { b.classList.toggle('is-on', i === j); }); }
        setOn(0);
        if ('IntersectionObserver' in window) {
            var io = new IntersectionObserver(function (entries) {
                entries.forEach(function (en) { if (en.isIntersecting) setOn(cards.indexOf(en.target)); });
            }, { rootMargin: '-25% 0px -60% 0px' });
            cards.forEach(function (c) { io.observe(c); });
        }
    })();

    /* ---------- 概览：数字滚动 + 折线图 ---------- */
    $all('[data-count]').forEach(function (el) {
        var end = parseInt(el.getAttribute('data-count'), 10);
        if (isNaN(end) || reduceMotion || end <= 0) return;
        var start = null, dur = 600;
        function tick(ts) {
            if (start === null) start = ts;
            var p = Math.min(1, (ts - start) / dur);
            el.textContent = Math.round(end * (1 - Math.pow(1 - p, 3)));
            if (p < 1) requestAnimationFrame(tick); else el.textContent = end;
        }
        el.textContent = '0';
        requestAnimationFrame(tick);
    });

    (function lineChart() {
        var host = $('#avLineChart');
        var dataEl = $('#avDashPoints');
        if (!host || !dataEl) return;
        var pts;
        try { pts = JSON.parse(dataEl.textContent); } catch (e) { pts = []; }
        if (!pts.length) { host.innerHTML = '<div class="av-empty">暂无提交记录</div>'; return; }

        var W = 760, H = 250, L = 44, R = 20, T = 22, B = 34;
        var iw = W - L - R, ih = H - T - B;
        var n = pts.length;
        function X(i) { return n === 1 ? L + iw / 2 : L + iw * i / (n - 1); }
        function Y(v) { return T + ih * (1 - Math.max(0, Math.min(100, v)) / 100); }
        var xy = pts.map(function (p, i) { return [X(i), Y(p.v)]; });

        function smooth(a) {
            if (a.length < 3) return a.map(function (p, i) { return (i ? 'L' : 'M') + p[0] + ' ' + p[1]; }).join(' ');
            var d = 'M' + a[0][0] + ' ' + a[0][1];
            for (var i = 0; i < a.length - 1; i++) {
                var p0 = a[i - 1] || a[i], p1 = a[i], p2 = a[i + 1], p3 = a[i + 2] || p2;
                var c1x = p1[0] + (p2[0] - p0[0]) / 6, c1y = p1[1] + (p2[1] - p0[1]) / 6;
                var c2x = p2[0] - (p3[0] - p1[0]) / 6, c2y = p2[1] - (p3[1] - p1[1]) / 6;
                c1y = Math.max(T, Math.min(T + ih, c1y)); c2y = Math.max(T, Math.min(T + ih, c2y));
                d += ' C' + c1x.toFixed(1) + ' ' + c1y.toFixed(1) + ',' + c2x.toFixed(1) + ' ' + c2y.toFixed(1) + ',' + p2[0].toFixed(1) + ' ' + p2[1].toFixed(1);
            }
            return d;
        }
        var line = smooth(xy);
        var area = line + ' L' + xy[n - 1][0] + ' ' + (T + ih) + ' L' + xy[0][0] + ' ' + (T + ih) + ' Z';
        var grid = '', labels = '';
        [0, 25, 50, 75, 100].forEach(function (g) {
            grid += '<line x1="' + L + '" x2="' + (W - R) + '" y1="' + Y(g) + '" y2="' + Y(g) + '" stroke="#ECEAFA"/>';
            labels += '<text x="' + (L - 10) + '" y="' + (Y(g) + 4) + '" text-anchor="end" font-size="11" fill="#9AA3C4">' + g + '</text>';
        });
        var xl = '';
        [0, Math.floor((n - 1) / 2), n - 1].filter(function (v, i, a) { return a.indexOf(v) === i; }).forEach(function (i) {
            xl += '<text x="' + X(i) + '" y="' + (H - 8) + '" text-anchor="middle" font-size="11" fill="#9AA3C4">' + pts[i].t + '</text>';
        });
        host.innerHTML =
            '<svg viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="提交正确率走势">' +
            '<defs><linearGradient id="avAreaG" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#7C5CFF" stop-opacity=".28"/><stop offset="1" stop-color="#7C5CFF" stop-opacity="0"/></linearGradient></defs>' +
            grid + labels + xl +
            '<path d="' + area + '" fill="url(#avAreaG)"/>' +
            '<path d="' + line + '" fill="none" stroke="#7C5CFF" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round"/>' +
            '<line id="avGuide" y1="' + T + '" y2="' + (T + ih) + '" stroke="#7C5CFF" stroke-dasharray="3 4" opacity="0"/>' +
            '<circle id="avDot" r="6" fill="#fff" stroke="#7C5CFF" stroke-width="3" opacity="0"/>' +
            '</svg><div class="av-tip" id="avTip"></div>';
        var svg = $('svg', host), tip = $('#avTip', host), dot = $('#avDot', host), guide = $('#avGuide', host);
        function show(i) {
            var p = pts[i], x = xy[i][0], y = xy[i][1];
            dot.setAttribute('cx', x); dot.setAttribute('cy', y); dot.setAttribute('opacity', 1);
            guide.setAttribute('x1', x); guide.setAttribute('x2', x); guide.setAttribute('opacity', .8);
            var r = svg.getBoundingClientRect();
            tip.style.left = (x / W * r.width) + 'px';
            tip.style.top = (y / H * r.height) + 'px';
            tip.innerHTML = '';
            var b = document.createElement('div'); b.textContent = p.n + ' · ' + p.v + '%';
            var s = document.createElement('small'); s.textContent = p.l + ' · ' + p.t;
            tip.appendChild(b); tip.appendChild(s);
            tip.classList.add('is-on');
        }
        function hide() { dot.setAttribute('opacity', 0); guide.setAttribute('opacity', 0); tip.classList.remove('is-on'); }
        svg.addEventListener('mousemove', function (e) {
            var r = svg.getBoundingClientRect();
            var x = (e.clientX - r.left) / r.width * W;
            var best = 0, bd = Infinity;
            xy.forEach(function (p, i) { var d = Math.abs(p[0] - x); if (d < bd) { bd = d; best = i; } });
            show(best);
        });
        svg.addEventListener('mouseleave', hide);
    })();

    /* ---------- 已有图表（Chart.js）配色统一 ---------- */
    window.addEventListener('load', function () {
        try {
            if (!window.Chart || !Chart.getChart) return;
            $all('canvas').forEach(function (cv) {
                var ch = Chart.getChart(cv);
                if (!ch || ch.config.type !== 'line') return;
                ch.data.datasets.forEach(function (ds) {
                    ds.borderColor = '#7C5CFF';
                    ds.backgroundColor = 'rgba(124, 92, 255, 0.14)';
                    ds.tension = 0.4;
                    ds.pointBackgroundColor = '#fff';
                    ds.pointBorderColor = '#7C5CFF';
                    ds.pointBorderWidth = 2;
                    ds.pointRadius = 3;
                });
                ch.update();
            });
        } catch (e) { /* 图表只是配色，失败不影响页面 */ }
    });
})();
