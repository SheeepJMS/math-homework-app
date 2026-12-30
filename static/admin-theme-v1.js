/* 后台设计版1：只做展示增强，不改任何表单、按钮和请求。 */
(function () {
    if (!document.body.classList.contains("admin-v1")) return;

    var page = document.body.getAttribute("data-av-page") || "";
    var main = document.querySelector(".av-main");
    var reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    function all(selector, root) {
        return Array.prototype.slice.call((root || document).querySelectorAll(selector));
    }

    function setupShell() {
        var collapse = document.getElementById("avCollapse");
        var menuBtn = document.getElementById("avMenuBtn");
        var backdrop = document.getElementById("avBackdrop");
        var userBtn = document.getElementById("avUserBtn");
        var userMenu = document.getElementById("avUserMenu");

        function remember(value) {
            try { localStorage.setItem("adminV1Collapsed", value); } catch (e) { /* 隐私模式下忽略 */ }
        }
        try {
            if (localStorage.getItem("adminV1Collapsed") === "1") document.body.classList.add("av-collapsed");
        } catch (e) { /* 隐私模式下忽略 */ }

        if (collapse) {
            collapse.addEventListener("click", function () {
                remember(document.body.classList.toggle("av-collapsed") ? "1" : "0");
                window.setTimeout(function () { window.dispatchEvent(new Event("resize")); }, 300);
            });
        }

        function setDrawer(open) {
            document.body.classList.toggle("av-drawer-open", open);
            if (backdrop) backdrop.hidden = !open;
            if (menuBtn) menuBtn.setAttribute("aria-expanded", open ? "true" : "false");
        }
        function setMenu(open) {
            userMenu.hidden = !open;
            userBtn.setAttribute("aria-expanded", open ? "true" : "false");
        }
        if (menuBtn) {
            menuBtn.addEventListener("click", function () {
                setDrawer(!document.body.classList.contains("av-drawer-open"));
            });
        }
        if (backdrop) backdrop.addEventListener("click", function () { setDrawer(false); });
        if (userBtn && userMenu) {
            userBtn.addEventListener("click", function () { setMenu(userMenu.hidden); });
            document.addEventListener("click", function (ev) {
                if (!userMenu.hidden && !userMenu.contains(ev.target) && !userBtn.contains(ev.target)) setMenu(false);
            });
        }
        document.addEventListener("keydown", function (ev) {
            if (ev.key !== "Escape") return;
            setDrawer(false);
            if (userBtn && userMenu) setMenu(false);
        });
    }

    /* 只取看得见的内容，不把弹窗和按钮上的字算进搜索结果 */
    function searchText(node) {
        var copy = node.cloneNode(true);
        all(".modal, button, form, select, script, style, .lesson-actions", copy).forEach(function (el) { el.remove(); });
        return copy.textContent.replace(/\s+/g, " ").toLowerCase();
    }

    function applyFilter(items, query, className) {
        var q = query.trim().toLowerCase();
        items.forEach(function (item) {
            item.classList.toggle(className, q !== "" && searchText(item).indexOf(q) === -1);
        });
    }

    function bodyRows(table) {
        return all("tbody > tr", table);
    }

    function setupSearch() {
        var input = document.getElementById("avSearch");
        if (!input || !main) return;
        input.addEventListener("input", function () {
            var items = all("table tbody > tr, .list-group-item, .roster-row", main).filter(function (el) {
                return !el.closest(".modal");
            });
            applyFilter(items, input.value, "av-off-search");
            document.dispatchEvent(new Event("av:filtered"));
        });
    }

    function setupTableFilters() {
        if (!main) return;
        var always = ["admin_dashboard", "admin_lessons", "lesson_students", "question_stats"];
        all("table", main).forEach(function (table) {
            if (table.closest(".modal")) return;
            var rows = bodyRows(table);
            if (!rows.length || (always.indexOf(page) === -1 && rows.length < 8)) return;

            var bar = document.createElement("div");
            bar.className = "av-filter";
            bar.innerHTML =
                '<label class="av-filter-box"><svg viewBox="0 0 24 24" aria-hidden="true">' +
                '<circle cx="11" cy="11" r="6.2" fill="none" stroke="currentColor" stroke-width="1.8"/>' +
                '<path d="M16 16.5 20 20.5" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>' +
                '<input type="search" placeholder="筛选本表..." aria-label="筛选本表" autocomplete="off"></label>' +
                '<span class="av-filter-count" aria-live="polite"></span>';
            var input = bar.querySelector("input");
            var count = bar.querySelector(".av-filter-count");

            function refresh() {
                var current = bodyRows(table);
                var shown = current.filter(function (row) {
                    return !row.classList.contains("av-off-search") && !row.classList.contains("av-off-filter");
                });
                count.textContent = "显示 " + shown.length + " / " + current.length;
            }
            input.addEventListener("input", function () {
                applyFilter(bodyRows(table), input.value, "av-off-filter");
                refresh();
            });
            /* 表格在表单里时，筛选框里按回车不能触发提交 */
            input.addEventListener("keydown", function (ev) {
                if (ev.key === "Enter") ev.preventDefault();
            });
            document.addEventListener("av:filtered", refresh);

            var anchor = table.closest(".table-responsive") || table;
            anchor.parentNode.insertBefore(bar, anchor);
            refresh();
        });
    }

    /* 表格放得下时表头随页面吸顶；放不下时改为表格内部滚动，表头在表格内吸顶 */
    function fitTables() {
        if (!main) return;
        all(".table-responsive", main).forEach(function (box) {
            if (box.closest(".modal")) return;
            box.classList.remove("av-fits");
            if (box.scrollWidth <= box.clientWidth + 1) box.classList.add("av-fits");
        });
    }

    function enhanceLessons() {
        if (page !== "admin_lessons") return;
        all("tr[data-lesson-id]").forEach(function (row) {
            var titleCell = row.children[0];
            var descCell = row.children[1];
            var timeCell = row.children[4];

            var title = document.createElement("div");
            title.className = "av-lesson-title";
            while (titleCell.firstChild) title.appendChild(titleCell.firstChild);
            titleCell.appendChild(title);
            var text = descCell.textContent.trim();
            if (text && text !== "None") {
                var desc = document.createElement("span");
                desc.className = "av-lesson-desc";
                desc.textContent = text;
                desc.title = text;
                titleCell.appendChild(desc);
            }
            descCell.classList.add("av-merged");

            var parts = timeCell.textContent.trim().split(" ");
            var time = document.createElement("span");
            time.className = "av-time";
            parts.forEach(function (part) {
                var line = document.createElement("span");
                line.textContent = part;
                time.appendChild(line);
            });
            timeCell.textContent = "";
            timeCell.appendChild(time);

            var actions = row.querySelector(".lesson-actions");
            var toggle = row.querySelector('button[onclick^="toggleLessonStatus"]');
            if (actions && toggle) {
                actions.classList.add("av-lesson-actions");
                actions.appendChild(toggle);
            }
        });
        var head = main.querySelector("table thead tr");
        if (head && head.children[1]) head.children[1].classList.add("av-merged");
    }

    function setupSteps() {
        if (page !== "manage_questions" && page !== "manage_exam") return;
        var cards = all(".card", main).filter(function (card) {
            var header = card.querySelector(":scope > .card-header");
            return header && card.offsetParent !== null && /第[一二三](步|部分)/.test(header.textContent);
        });
        if (cards.length !== 3) return;

        var bar = document.createElement("div");
        bar.className = "av-steps";
        var buttons = cards.map(function (card, idx) {
            var btn = document.createElement("button");
            btn.type = "button";
            var number = document.createElement("span");
            number.textContent = String(idx + 1);
            btn.appendChild(number);
            btn.appendChild(document.createTextNode(["上传试题", "添加答案", "上传解析"][idx]));
            btn.addEventListener("click", function () {
                card.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "start" });
            });
            bar.appendChild(btn);
            return btn;
        });
        var container = main.querySelector(":scope > .container");
        container.insertBefore(bar, container.children[1] || null);

        function mark() {
            var active = 0;
            cards.forEach(function (card, idx) {
                if (card.getBoundingClientRect().top < window.innerHeight * 0.4) active = idx;
            });
            if (window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 4 && window.scrollY > 0) active = 2;
            buttons.forEach(function (btn, idx) { btn.classList.toggle("is-active", idx === active); });
        }
        window.addEventListener("scroll", mark, { passive: true });
        mark();
    }

    /* 题目管理页自带选图预览，这里只补给没有预览的上传框 */
    function setupUploadPreview() {
        if (!main || page === "manage_questions") return;
        all('input[type="file"]', main).forEach(function (input) {
            if (input.hidden || input.classList.contains("d-none") || input.style.display === "none") return;
            if (input.accept && !/image|png|jpe?g|gif/i.test(input.accept)) return;
            var box = document.createElement("div");
            box.className = "av-file-preview";
            input.insertAdjacentElement("afterend", box);
            input.addEventListener("change", function () {
                all("img", box).forEach(function (img) { URL.revokeObjectURL(img.src); });
                box.textContent = "";
                Array.prototype.forEach.call(input.files || [], function (file) {
                    if (file.type.indexOf("image/") !== 0) return;
                    var img = document.createElement("img");
                    img.alt = file.name;
                    img.title = file.name;
                    img.src = URL.createObjectURL(file);
                    box.appendChild(img);
                });
            });
        });
    }

    function setupDashboard() {
        var board = document.getElementById("avDashBoard");
        if (!board) return;
        var container = main.querySelector(":scope > .container");
        main.insertBefore(board, container);

        var stats = container.querySelector(".stats-card");
        if (stats) {
            var statsRow = stats.closest(".row");
            var oldCard = stats.closest(".card");
            document.getElementById("avStatSlot").appendChild(statsRow);
            if (oldCard) oldCard.classList.add("av-merged");
        }

        var points = all("table tbody > tr", container).map(function (row) {
            var bar = row.querySelector(".progress-bar");
            return {
                rate: bar ? parseFloat(bar.getAttribute("aria-valuenow")) : NaN,
                time: row.children[0].textContent.trim(),
                student: row.children[1] ? row.children[1].textContent.trim() : "",
                lesson: row.children[2] ? row.children[2].textContent.trim() : ""
            };
        }).filter(function (p) { return !isNaN(p.rate); }).reverse();

        var total = points.length;
        var good = points.filter(function (p) { return p.rate >= 80; }).length;
        var watch = points.filter(function (p) { return p.rate < 60; }).length;
        var sum = points.reduce(function (acc, p) { return acc + p.rate; }, 0);
        document.getElementById("avLastSubmit").textContent = total ? points[total - 1].time.slice(5) : "暂无提交";
        setRing("avRingAvg", total ? sum / total : 0, "本页 " + total + " 次提交");
        setRing("avRingGood", total ? good * 100 / total : 0, good + " 次");
        setRing("avRingWatch", total ? watch * 100 / total : 0, watch + " 次");

        setupChart(points);
    }

    function setRing(id, value, note) {
        var el = document.getElementById(id);
        if (!el) return;
        var n = Math.max(0, Math.min(100, Math.round(value)));
        el.style.setProperty("--p", String(n));
        el.querySelector("strong").textContent = n + "%";
        var chip = el.parentNode.querySelector(".av-ring-chip");
        if (chip) chip.textContent = note;
    }

    function setupChart(points) {
        var canvas = document.getElementById("avRateChart");
        var tip = document.getElementById("avChartTip");
        if (!canvas) return;
        var left = 34, right = 14, top = 12, bottom = 28, height = 240, spots = [], hover = -1;

        function draw() {
            var width = canvas.clientWidth;
            if (!width) return;
            var ratio = window.devicePixelRatio || 1;
            canvas.width = Math.round(width * ratio);
            canvas.height = Math.round(height * ratio);
            var ctx = canvas.getContext("2d");
            ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
            ctx.font = '11px "Segoe UI", "Microsoft YaHei", sans-serif';
            ctx.fillStyle = "#6d7aa3";
            if (!points.length) {
                ctx.textAlign = "center";
                ctx.fillText("暂无提交数据", width / 2, height / 2);
                return;
            }
            var plotW = width - left - right;
            var plotH = height - top - bottom;
            var base = top + plotH;

            ctx.lineWidth = 1;
            ctx.strokeStyle = "#ece9fb";
            ctx.textAlign = "right";
            [0, 25, 50, 75, 100].forEach(function (v) {
                var y = base - v / 100 * plotH;
                ctx.beginPath();
                ctx.moveTo(left, y);
                ctx.lineTo(width - right, y);
                ctx.stroke();
                ctx.fillText(String(v), left - 8, y + 4);
            });

            spots = points.map(function (p, i) {
                return {
                    x: left + (points.length === 1 ? plotW / 2 : i * plotW / (points.length - 1)),
                    y: base - Math.max(0, Math.min(100, p.rate)) / 100 * plotH
                };
            });

            /* 控制点与两端同高，曲线平滑且不会超出 0–100 */
            function curve() {
                ctx.beginPath();
                ctx.moveTo(spots[0].x, spots[0].y);
                for (var i = 1; i < spots.length; i++) {
                    var a = spots[i - 1], b = spots[i], mid = (a.x + b.x) / 2;
                    ctx.bezierCurveTo(mid, a.y, mid, b.y, b.x, b.y);
                }
            }
            if (spots.length > 1) {
                var fill = ctx.createLinearGradient(0, top, 0, base);
                fill.addColorStop(0, "rgba(124, 92, 255, 0.26)");
                fill.addColorStop(1, "rgba(124, 92, 255, 0.02)");
                curve();
                ctx.lineTo(spots[spots.length - 1].x, base);
                ctx.lineTo(spots[0].x, base);
                ctx.closePath();
                ctx.fillStyle = fill;
                ctx.fill();
                curve();
                ctx.strokeStyle = "#7C5CFF";
                ctx.lineWidth = 2.5;
                ctx.stroke();
            }
            spots.forEach(function (s, i) {
                if (i !== hover && spots.length > 12) return;
                ctx.beginPath();
                ctx.arc(s.x, s.y, i === hover ? 6 : 4, 0, Math.PI * 2);
                ctx.fillStyle = "#7C5CFF";
                ctx.fill();
                ctx.lineWidth = 2;
                ctx.strokeStyle = "#fff";
                ctx.stroke();
            });

            var marks = points.length > 2 && width > 460 ? [0, Math.floor((points.length - 1) / 2), points.length - 1]
                : points.length > 1 ? [0, points.length - 1] : [0];
            ctx.fillStyle = "#6d7aa3";
            marks.forEach(function (i) {
                ctx.textAlign = points.length === 1 ? "center" : i === 0 ? "left" : i === points.length - 1 ? "right" : "center";
                ctx.fillText(points[i].time.slice(5), spots[i].x, height - 6);
            });
        }

        canvas.addEventListener("mousemove", function (ev) {
            if (!spots.length) return;
            var x = ev.clientX - canvas.getBoundingClientRect().left;
            var best = 0;
            spots.forEach(function (s, i) {
                if (Math.abs(s.x - x) < Math.abs(spots[best].x - x)) best = i;
            });
            if (best !== hover) { hover = best; draw(); }
            var p = points[best];
            tip.textContent = p.student + " · " + p.lesson + " · " + p.rate + "%（" + p.time.slice(5) + "）";
            tip.hidden = false;
            var half = tip.offsetWidth / 2;
            tip.style.left = Math.max(half, Math.min(canvas.clientWidth - half, spots[best].x)) + "px";
            tip.style.top = Math.max(0, spots[best].y - 40) + "px";
        });
        canvas.addEventListener("mouseleave", function () {
            hover = -1;
            tip.hidden = true;
            draw();
        });
        window.addEventListener("resize", draw);
        draw();
    }

    function paintRateRings() {
        all(".success-rate-badge, .score-badge", main).forEach(function (el) {
            var n = parseFloat(el.textContent);
            if (!isNaN(n)) el.style.setProperty("--p", String(Math.max(0, Math.min(100, n))));
        });
    }

    /* 只改用户管理页上的显示，编辑按钮携带的数据不动 */
    function renameAdminDisplay() {
        if (page !== "admin_users") return;
        all("table tbody td", main).forEach(function (cell) {
            if (!cell.childElementCount && cell.textContent.trim() === "admin") cell.textContent = "James Zeng";
        });
    }

    function start() {
        setupShell();
        setupDashboard();
        enhanceLessons();
        setupSteps();
        setupUploadPreview();
        setupSearch();
        setupTableFilters();
        paintRateRings();
        renameAdminDisplay();
        fitTables();
        window.addEventListener("resize", fitTables);
        window.addEventListener("load", fitTables);
    }

    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
    else start();
})();
