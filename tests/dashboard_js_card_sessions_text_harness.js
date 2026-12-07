// Minimal, dependency-free DOM used to run the real static/js/dashboard.js
// under Node's vm module and check that each card's "sessions" div text
// depends on card.state, not only on whether card.sessions is null
// (RF-12, U-25). "Current sessions: " starts with a capital letter.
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
        this.className = "";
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
        "chart",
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

    const cardsTitle = new El("h2");
    cardsTitle.id = "cards-title";
    html.appendChild(cardsTitle);

    const cards = new El("div");
    cards.id = "cards";
    html.appendChild(cards);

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
        _elements: { cards },
    };
}

async function main() {
    const document = buildDocument();
    const { cards } = document._elements;

    const stubCards = [
        { firewall: "fw-connected", state: "connected", sessions: 5, max_sessions: 10 },
        { firewall: "fw-connected-zero", state: "connected", sessions: 0, max_sessions: 0 },
        { firewall: "fw-disconnected", state: "disconnected", sessions: 12, max_sessions: 12 },
        { firewall: "fw-error", state: "error", sessions: 3, max_sessions: 5 },
        { firewall: "fw-no-data", state: "disconnected", sessions: null, max_sessions: null },
    ];

    const fetchStub = function () {
        return Promise.resolve({
            ok: true,
            json: () =>
                Promise.resolve({
                    selection_empty: false,
                    cards: stubCards,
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
    await sleep(20); // the page's own initial fetchDashboard() settles

    const sessionsTextByFirewall = {};
    cards.children.forEach((cardEl, index) => {
        const sessionsDiv = cardEl.children.find((c) => c.className === "sessions");
        sessionsTextByFirewall[stubCards[index].firewall] = sessionsDiv.textContent;
    });

    console.log(JSON.stringify(sessionsTextByFirewall));
    process.exit(0);
}

main().catch((err) => {
    console.error(err && err.stack ? err.stack : String(err));
    process.exit(1);
});
