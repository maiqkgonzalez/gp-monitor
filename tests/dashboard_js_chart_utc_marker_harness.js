// Minimal, dependency-free DOM used to run the real static/js/dashboard.js
// under Node's vm module and check that a UTC marker living OUTSIDE the
// #chart element (which renderChart() clears on every paint, including
// the "no data" shape) survives every render -- unlike the old
// "Loading... (UTC)" placeholder text that used to live inside #chart
// itself and got erased as soon as any data arrived.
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
    }
    get textContent() {
        return this.children.length
            ? this.children.map((c) => c.textContent).join("")
            : this._text;
    }
    set textContent(value) {
        this.children.forEach((c) => (c.parentNode = null));
        this.children = [];
        this._text = value == null ? "" : String(value);
    }
    set innerHTML(_value) {
        this.textContent = "";
    }
    appendChild(child) {
        child.parentNode = this;
        this.children.push(child);
        this._text = "";
        return child;
    }
    get classList() {
        const self = this;
        return {
            toggle(name) {
                if (self._classes.has(name)) {
                    self._classes.delete(name);
                    return false;
                }
                self._classes.add(name);
                return true;
            },
        };
    }
    setAttribute() {}
    addEventListener(type, handler) {
        (this._listeners[type] = this._listeners[type] || []).push(handler);
    }
    dispatchEvent(evt) {
        (this._listeners[evt.type] || []).forEach((h) => h.call(this, evt));
    }
}

function matchesSimpleSelector(el, selector) {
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

    const html = new El("html");
    root.appendChild(html);

    for (const id of [
        "filters-toggle",
        "filters-panel",
        "filters-section-toggle",
        "filters-sections",
        "firewall-list-toggle",
        "firewall-list",
        "select-all-firewalls",
        "range-toggle",
        "range-fields",
        "range-select",
        "range-start",
        "range-end",
        "refresh-button",
        "status-line",
        "cards-title",
        "cards",
    ]) {
        const el = new El(id.includes("button") || id.includes("toggle") ? "button" : "div");
        el.id = id;
        html.appendChild(el);
    }

    const fwA = new El("input");
    fwA.name = "firewall";
    fwA.value = "fw-a";
    fwA.checked = true;
    html.appendChild(fwA);

    // The fix under test: this marker is a sibling of #chart, never a
    // child of it, so nothing renderChart() does can ever remove it.
    const utcMarker = new El("h2");
    utcMarker.textContent = "Sessions over time (UTC)";
    html.appendChild(utcMarker);

    const chart = new El("div");
    chart.id = "chart";
    chart.textContent = "Loading...";
    html.appendChild(chart);

    return {
        getElementById: byId,
        createElement: (tag) => new El(tag),
        querySelector: () => null,
        querySelectorAll: (selector) => {
            const out = [];
            collect(root, selector, out);
            return out;
        },
        addEventListener: () => {},
        _elements: { fwA, utcMarker, chart },
    };
}

async function main() {
    const document = buildDocument();
    const { fwA, utcMarker, chart } = document._elements;

    const echarts = {
        init: function (container) {
            const node = new El("div");
            container.appendChild(node);
            return {
                _node: node,
                setOption: function (option) {
                    this._node.textContent = JSON.stringify(
                        option.series.map((s) => s.data)
                    );
                },
                dispose: function () {},
            };
        },
    };

    let fetchCalls = 0;
    const responses = [
        // 1: an ordinary successful fetch with real chart data.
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
        // 2: the "no data" shape (RF-39) -- still a truthy chart object,
        // just with empty buckets/series, which is exactly the case the
        // bug report called out explicitly.
        {
            selection_empty: false,
            no_data: true,
            cards: [],
            status_line: { text: "no readings yet" },
            chart: { buckets: [], series: [] },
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
        getComputedStyle: () => ({ getPropertyValue: () => "" }),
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

    const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

    const markerTextBeforeAnyFetch = utcMarker.textContent;

    await sleep(20); // the page's own initial fetchDashboard() settles (response 1)
    const markerTextAfterRealData = utcMarker.textContent;
    const chartHasContentAfterRealData = chart.children.length > 0;

    fwA.checked = false;
    fwA.dispatchEvent({ type: "change" }); // -> selection_empty, zero network calls
    await sleep(20);
    const markerTextWithEmptySelection = utcMarker.textContent;

    fwA.checked = true;
    fwA.dispatchEvent({ type: "change" }); // response 2: the "no data" shape
    await sleep(20);
    const markerTextAfterNoData = utcMarker.textContent;

    console.log(
        JSON.stringify({
            markerTextBeforeAnyFetch,
            markerTextAfterRealData,
            chartHasContentAfterRealData,
            markerTextWithEmptySelection,
            markerTextAfterNoData,
        })
    );
    process.exit(0);
}

main().catch((err) => {
    console.error(err && err.stack ? err.stack : String(err));
    process.exit(1);
});
