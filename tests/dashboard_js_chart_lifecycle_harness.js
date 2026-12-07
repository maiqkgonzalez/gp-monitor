// Minimal, dependency-free DOM used to execute the real dashboard.js under
// Node's vm module and observe whether the chart container keeps the node
// ECharts created across repeated renders. No npm packages: this is a
// one-off regression harness for a single bug, not a general test runner.
"use strict";

const fs = require("fs");
const vm = require("vm");

const dashboardPath = process.argv[2];
const dashboardSrc = fs.readFileSync(dashboardPath, "utf8");

class El {
    constructor(tag) {
        this.tagName = String(tag).toUpperCase();
        this.id = "";
        this.name = "";
        this.value = "";
        this.checked = false;
        this.disabled = false;
        this.hidden = false;
        this.children = [];
        this.parentNode = null;
        this._text = "";
        this._classes = new Set();
        this._listeners = {};
        this._styleProps = {};
    }

    get className() {
        return Array.from(this._classes).join(" ");
    }
    set className(value) {
        this._classes = new Set(String(value).split(/\s+/).filter(Boolean));
    }

    get textContent() {
        if (this.children.length) {
            return this.children.map((c) => c.textContent).join("");
        }
        return this._text;
    }
    set textContent(value) {
        this.children.forEach((c) => (c.parentNode = null));
        this.children = [];
        this._text = value == null ? "" : String(value);
    }

    set innerHTML(value) {
        // Only ever assigned "" in dashboard.js (to clear a container).
        this.textContent = "";
    }

    get firstElementChild() {
        return this.children[0] || null;
    }

    appendChild(child) {
        child.parentNode = this;
        this.children.push(child);
        this._text = "";
        return child;
    }

    insertAdjacentElement(position, el) {
        if (!this.parentNode) return el;
        const siblings = this.parentNode.children;
        const idx = siblings.indexOf(this);
        if (position === "afterend") {
            siblings.splice(idx + 1, 0, el);
        } else {
            siblings.splice(idx, 0, el);
        }
        el.parentNode = this.parentNode;
        return el;
    }

    contains(node) {
        if (node === this) return true;
        return this.children.some((c) => c.contains(node));
    }

    addEventListener(type, handler) {
        (this._listeners[type] = this._listeners[type] || []).push(handler);
    }

    dispatchEvent(evt) {
        (this._listeners[evt.type] || []).forEach((h) => h.call(this, evt));
    }

    setProperty(name, value) {
        this._styleProps[name] = value;
    }
    getPropertyValue(name) {
        return this._styleProps[name] || "";
    }

    get style() {
        return this;
    }
}

function matchesSimpleSelector(el, selector) {
    // Supports exactly what dashboard.js needs: 'tag[attr="value"]',
    // 'tag[attr="value"]:checked', 'tag', '.class'.
    if (selector.startsWith(".")) {
        return el._classes.has(selector.slice(1));
    }
    const m = selector.match(
        /^([a-zA-Z0-9]+)(?:\[([a-zA-Z-]+)="([^"]*)"\])?(:checked)?$/
    );
    if (!m) throw new Error("unsupported selector in harness: " + selector);
    const [, tag, attr, attrValue, checkedSuffix] = m;
    if (el.tagName.toLowerCase() !== tag.toLowerCase()) return false;
    if (attr && String(el[attr]) !== attrValue) return false;
    if (checkedSuffix && !el.checked) return false;
    return true;
}

function collect(el, selector, out) {
    el.children.forEach((c) => {
        if (matchesSimpleSelector(c, selector)) out.push(c);
        collect(c, selector, out);
    });
}

function buildDocument() {
    const root = new El("document-root");

    function byId(id) {
        let found = null;
        (function walk(el) {
            if (found) return;
            el.children.forEach((c) => {
                if (found) return;
                if (c.id === id) {
                    found = c;
                    return;
                }
                walk(c);
            });
        })(root);
        return found;
    }

    const documentElement = new El("html");
    root.appendChild(documentElement);

    const filtersToggle = new El("button");
    filtersToggle.id = "filters-toggle";
    documentElement.appendChild(filtersToggle);

    const filters = new El("div");
    filters.id = "filters-panel";
    filters.className = "filters";
    documentElement.appendChild(filters);

    const filtersSectionToggle = new El("button");
    filtersSectionToggle.id = "filters-section-toggle";
    filters.appendChild(filtersSectionToggle);

    const filtersSections = new El("div");
    filtersSections.id = "filters-sections";
    filters.appendChild(filtersSections);

    const firewallListToggle = new El("button");
    firewallListToggle.id = "firewall-list-toggle";
    filters.appendChild(firewallListToggle);

    const firewallList = new El("div");
    firewallList.id = "firewall-list";
    filters.appendChild(firewallList);

    const selectAllBox = new El("input");
    selectAllBox.id = "select-all-firewalls";
    selectAllBox.checked = true;
    firewallList.appendChild(selectAllBox);

    const fwA = new El("input");
    fwA.name = "firewall";
    fwA.value = "fw-a";
    fwA.checked = true;
    firewallList.appendChild(fwA);

    const fwB = new El("input");
    fwB.name = "firewall";
    fwB.value = "fw-b";
    fwB.checked = true;
    firewallList.appendChild(fwB);

    const rangeToggle = new El("button");
    rangeToggle.id = "range-toggle";
    filters.appendChild(rangeToggle);

    const rangeFields = new El("div");
    rangeFields.id = "range-fields";
    filters.appendChild(rangeFields);

    const rangeSelect = new El("select");
    rangeSelect.id = "range-select";
    rangeSelect.value = "24h";
    rangeFields.appendChild(rangeSelect);

    const rangeStart = new El("input");
    rangeStart.id = "range-start";
    rangeStart.disabled = true;
    filters.appendChild(rangeStart);

    const rangeEnd = new El("input");
    rangeEnd.id = "range-end";
    rangeEnd.disabled = true;
    filters.appendChild(rangeEnd);

    const refreshButton = new El("button");
    refreshButton.id = "refresh-button";
    filters.appendChild(refreshButton);

    const statusLine = new El("div");
    statusLine.id = "status-line";
    documentElement.appendChild(statusLine);

    const cardsTitle = new El("h2");
    cardsTitle.id = "cards-title";
    documentElement.appendChild(cardsTitle);

    const cards = new El("div");
    cards.id = "cards";
    documentElement.appendChild(cards);

    const chart = new El("div");
    chart.id = "chart";
    chart.textContent = "Loading...";
    documentElement.appendChild(chart);

    return {
        documentElement,
        getElementById: byId,
        createElement: (tag) => new El(tag),
        querySelector: (selector) => {
            const out = [];
            collect(root, selector, out);
            return out[0] || null;
        },
        querySelectorAll: (selector) => {
            const out = [];
            collect(root, selector, out);
            return out;
        },
        addEventListener: () => {},
        _elements: { fwA, fwB, rangeSelect, rangeStart, rangeEnd, refreshButton, chart },
    };
}

async function main() {
    const document = buildDocument();
    const { fwA, fwB, chart } = document._elements;

    // Faithful to how the real vendored ECharts behaves for what this bug
    // depends on: init() appends and keeps its own reference to a node; it
    // does not re-query the container's children on every setOption().
    const echarts = {
        init: function (container) {
            const node = new El("div");
            node.className = "mock-echarts-canvas";
            container.appendChild(node);
            return {
                _node: node,
                setOption: function (option) {
                    this._node.textContent = JSON.stringify(
                        option.series.map((s) => s.data)
                    );
                },
                dispose: function () {
                    if (this._node.parentNode) {
                        const idx = this._node.parentNode.children.indexOf(this._node);
                        this._node.parentNode.children.splice(idx, 1);
                    }
                },
            };
        },
    };

    let fetchCalls = 0;
    const responses = [
        {
            selection_empty: false,
            cards: [],
            status_line: { text: "status 1" },
            chart: {
                buckets: ["00:00", "00:10"],
                series: [{ firewall: "fw-a", values: [1, 2] }],
            },
            interval_minutes: 10,
        },
        {
            selection_empty: false,
            cards: [],
            status_line: { text: "status 2" },
            chart: {
                buckets: ["00:00", "00:10", "00:20"],
                series: [{ firewall: "fw-a", values: [3, 4, 5] }],
            },
            interval_minutes: 10,
        },
        {
            selection_empty: false,
            cards: [],
            status_line: { text: "status 3" },
            chart: {
                buckets: ["00:00", "00:10", "00:20", "00:30"],
                series: [{ firewall: "fw-a", values: [3, 4, 5, 6] }],
            },
            interval_minutes: 10,
        },
    ];

    const fetchStub = function () {
        fetchCalls += 1;
        const body = responses[Math.min(fetchCalls - 1, responses.length - 1)];
        return Promise.resolve({ ok: true, json: () => Promise.resolve(body) });
    };

    const context = {
        document,
        getComputedStyle: (el) => ({
            getPropertyValue: (name) => el.getPropertyValue(name),
        }),
        fetch: fetchStub,
        echarts,
        AbortController,
        URLSearchParams,
        setInterval,
        clearInterval,
        setTimeout,
        clearTimeout,
        window: { addEventListener: () => {} },
        console,
    };
    vm.createContext(context);
    vm.runInContext(dashboardSrc, context, { filename: dashboardPath });

    const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

    await sleep(20);
    const childrenAfterFirst = chart.children.length;
    const firstNode = chart.firstElementChild;

    fwB.checked = false;
    fwB.dispatchEvent({ type: "change" });
    await sleep(20);
    const childrenAfterSecond = chart.children.length;
    const firstNodeStillAttachedAfterSecond = chart.contains(firstNode);

    fwB.checked = true;
    fwB.dispatchEvent({ type: "change" });
    await sleep(20);
    const childrenAfterThird = chart.children.length;

    console.log(
        JSON.stringify({
            childrenAfterFirst,
            childrenAfterSecond,
            childrenAfterThird,
            firstNodeStillAttachedAfterSecond,
            fetchCalls,
        })
    );
    process.exit(0);
}

main().catch((err) => {
    console.error(err && err.stack ? err.stack : String(err));
    process.exit(1);
});
