// Minimal, dependency-free DOM used to run the real static/js/dashboard.js
// under Node's vm module and observe Select all's own contract (RF-42,
// RNF-6): one property write per box, not a dispatched event, and exactly
// one call into fetchDashboard regardless of how many boxes it flips --
// which fetchDashboard's own RF-26 guard then turns into zero actual
// network requests when that leaves the selection empty.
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

    for (const id of ["filters-toggle", "filters-panel", "firewall-list-toggle", "range-toggle", "filters-section-toggle"]) {
        const el = new El(id === "filters-panel" ? "div" : "button");
        el.id = id;
        html.appendChild(el);
    }

    const firewallList = new El("div");
    firewallList.id = "firewall-list";
    html.appendChild(firewallList);

    const boxes = ["fw-a", "fw-b", "fw-c"].map((name) => {
        const box = new El("input");
        box.name = "firewall";
        box.value = name;
        box.checked = false;
        firewallList.appendChild(box);
        return box;
    });

    const selectAllBox = new El("input");
    selectAllBox.id = "select-all-firewalls";
    firewallList.appendChild(selectAllBox);

    for (const id of ["filters-sections", "range-fields", "range-select", "range-start", "range-end", "refresh-button", "status-line", "cards-title", "cards", "chart"]) {
        const el = new El("div");
        el.id = id;
        html.appendChild(el);
    }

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
        _elements: { selectAllBox, boxes },
    };
}

async function main() {
    const document = buildDocument();
    const { selectAllBox, boxes } = document._elements;

    let fetchCalls = 0;
    const fetchStub = function () {
        fetchCalls += 1;
        return Promise.resolve({
            ok: true,
            json: () =>
                Promise.resolve({
                    selection_empty: false,
                    cards: [],
                    status_line: { text: "ok" },
                    chart: null,
                    interval_minutes: 10,
                }),
        });
    };

    const context = {
        document,
        getComputedStyle: () => ({ getPropertyValue: () => "" }),
        fetch: fetchStub,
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
    await sleep(20); // let the page's own initial fetchDashboard() settle

    const fetchCallsBeforeSelectAll = fetchCalls;

    // Scenario 1: none of the three boxes are checked; "clicking" Select
    // all checks all three in one go.
    selectAllBox.checked = true;
    selectAllBox.dispatchEvent({ type: "change" });
    await sleep(20);

    const allCheckedAfterSelectAll = boxes.every((box) => box.checked);
    const fetchCallsFromCheckingAll = fetchCalls - fetchCallsBeforeSelectAll;

    // Scenario 2: all three are checked; "clicking" Select all again
    // unchecks all three, leaving the selection empty (RF-26): the
    // orchestrator still runs once, but its own guard makes zero actual
    // network requests happen.
    const fetchCallsBeforeClearingAll = fetchCalls;
    selectAllBox.checked = false;
    selectAllBox.dispatchEvent({ type: "change" });
    await sleep(20);

    const allUncheckedAfterClearingAll = boxes.every((box) => !box.checked);
    const fetchCallsFromClearingAll = fetchCalls - fetchCallsBeforeClearingAll;

    console.log(
        JSON.stringify({
            allCheckedAfterSelectAll,
            fetchCallsFromCheckingAll,
            allUncheckedAfterClearingAll,
            fetchCallsFromClearingAll,
        })
    );
    process.exit(0);
}

main().catch((err) => {
    console.error(err && err.stack ? err.stack : String(err));
    process.exit(1);
});
