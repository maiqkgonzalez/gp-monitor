/* Dashboard view: reads the filters, fetches /api/dashboard, paints
 * ECharts, and schedules automatic refresh. A single file, no imports,
 * no CDN, no build step (RNF-2, principle 1). */
(function () {
    "use strict";

    var cardsTitleEl = document.getElementById("cards-title");
    var cardsEl = document.getElementById("cards");
    var statusLineEl = document.getElementById("status-line");
    var chartEl = document.getElementById("chart");
    var rangeSelect = document.getElementById("range-select");
    var rangeStart = document.getElementById("range-start");
    var rangeEnd = document.getElementById("range-end");
    var filtersToggleButton = document.getElementById("filters-toggle");
    var filtersPanel = document.getElementById("filters-panel");
    var firewallListToggle = document.getElementById("firewall-list-toggle");
    var firewallList = document.getElementById("firewall-list");
    var selectAllBox = document.getElementById("select-all-firewalls");
    var rangeToggle = document.getElementById("range-toggle");
    var rangeFields = document.getElementById("range-fields");
    var filtersSectionToggle = document.getElementById("filters-section-toggle");
    var filtersSections = document.getElementById("filters-sections");

    var chartInstance = null;
    var abortController = null;
    var fetchInFlight = false;
    var autoRefreshTimer = null;
    var autoRefreshMinutes = 5; // same fallback the server itself uses

    var STATE_LABELS = {
        connected: "Connected",
        disconnected: "Disconnected",
        error: "Error",
        no_data: "No data",
    };

    function accentColor() {
        return getComputedStyle(document.documentElement)
            .getPropertyValue("--accent")
            .trim();
    }

    function selectedFirewalls() {
        var boxes = document.querySelectorAll('input[name="firewall"]:checked');
        return Array.prototype.map.call(boxes, function (box) {
            return box.value;
        });
    }

    function toggle(button, container) {
        /* RF-41, RF-42, decision 15: alternates a class and
         * aria-expanded, never fetches, never remembers anything
         * between page loads. Shared by the ☰ button (T13) and the
         * firewall list's own expand/collapse button (T14). */
        var collapsed = container.classList.toggle("collapsed");
        button.setAttribute("aria-expanded", collapsed ? "false" : "true");
    }

    function updateSelectAllState(selectedCount) {
        /* RF-42: "Select all" shows checked exactly when every firewall
         * is, recalculated on every paint instead of tracked as its own
         * bit of state. */
        var totalBoxes = document.querySelectorAll('input[name="firewall"]').length;
        selectAllBox.checked = totalBoxes > 0 && selectedCount === totalBoxes;
    }

    function onSelectAllChange() {
        /* RF-42, RNF-6: sets every box directly (a property write, not a
         * click or a dispatched event, so none of their own "change"
         * listeners fire) and fetches exactly once -- fetchDashboard's
         * own RF-26 guard turns that into zero network requests if this
         * leaves the selection empty. */
        var checked = selectAllBox.checked;
        document.querySelectorAll('input[name="firewall"]').forEach(function (box) {
            box.checked = checked;
        });
        fetchDashboard();
    }

    function ensureWarningBanner() {
        var banner = document.getElementById("fetch-error-banner");
        if (!banner) {
            banner = document.createElement("p");
            banner.id = "fetch-error-banner";
            banner.className = "warning";
            banner.hidden = true;
            document.querySelector(".filters").insertAdjacentElement(
                "afterend",
                banner
            );
        }
        return banner;
    }

    function showFetchError() {
        var banner = ensureWarningBanner();
        banner.textContent =
            "Could not fetch the latest data. Showing the last data received.";
        banner.hidden = false;
    }

    function clearFetchError() {
        var banner = document.getElementById("fetch-error-banner");
        if (banner) {
            banner.hidden = true;
        }
    }

    function showSelectionWarning() {
        statusLineEl.textContent = "Select at least one firewall to see data.";
        cardsTitleEl.hidden = true; // RF-9: no title, no grid, without a selection
        cardsEl.innerHTML = "";
        disposeChart();
        chartEl.textContent = "Select at least one firewall to see data.";
    }

    function showRangeWarning(message) {
        disposeChart();
        chartEl.textContent = message;
    }

    function disposeChart() {
        if (chartInstance) {
            chartInstance.dispose();
            chartInstance = null;
        }
    }

    function resizeChart() {
        if (chartInstance) {
            chartInstance.resize();
        }
    }

    function toggleFiltersPanel() {
        toggle(filtersToggleButton, filtersPanel);
        var open = filtersToggleButton.getAttribute("aria-expanded") === "true";
        document.body.classList.toggle("filters-open", open);
        resizeChart();
        setTimeout(resizeChart, 220);
    }

    function renderCards(cards) {
        cardsTitleEl.hidden = false;
        cardsEl.innerHTML = "";
        cards.forEach(function (card) {
            var el = document.createElement("div");
            el.className = "card";

            var header = document.createElement("div");
            header.className = "card-header";

            var dot = document.createElement("span");
            dot.className = "status-dot status-" + card.state;
            header.appendChild(dot);

            var name = document.createElement("span");
            name.className = "firewall-name";
            name.textContent = card.firewall;
            header.appendChild(name);

            var stateText = document.createElement("span");
            stateText.className = "status-text";
            stateText.textContent = STATE_LABELS[card.state] || card.state;
            header.appendChild(stateText);

            el.appendChild(header);

            var sessions = document.createElement("div");
            sessions.className = "sessions";
            sessions.textContent =
                card.sessions === null
                    ? "No sessions recorded" // RF-12, U-25: no timestamp
                    : card.state === "connected"
                    ? "Current sessions: " + card.sessions
                    : "last poll sessions: " + card.sessions;
            el.appendChild(sessions);

            var maxSessions = document.createElement("div");
            maxSessions.className = "max-sessions";
            maxSessions.textContent =
                card.max_sessions === null ? "" : "Historical Max: " + card.max_sessions;
            el.appendChild(maxSessions);

            cardsEl.appendChild(el);
        });
    }

    function renderStatusLine(statusLine) {
        statusLineEl.textContent = statusLine.text;
    }

    function renderChart(chart) {
        if (!chartInstance) {
            chartEl.textContent = "";
            chartInstance = echarts.init(chartEl);
        }
        var color = accentColor();
        var series = chart.series.map(function (s) {
            return {
                name: s.firewall,
                type: "line",
                data: s.values,
                connectNulls: false,
                color: color,
                emphasis: { focus: "series" },
                blur: { lineStyle: { opacity: 0.15 } },
            };
        });
        chartInstance.setOption(
            {
                tooltip: {},
                legend: {},
                xAxis: { type: "category", data: chart.buckets },
                yAxis: { type: "value" },
                series: series,
            },
            true
        );
    }

    function scheduleAutoRefresh(minutes) {
        if (minutes === autoRefreshMinutes && autoRefreshTimer !== null) {
            return;
        }
        autoRefreshMinutes = minutes;
        if (autoRefreshTimer !== null) {
            clearInterval(autoRefreshTimer);
        }
        autoRefreshTimer = setInterval(fetchDashboard, minutes * 60000);
    }

    function render(data) {
        if (data.selection_empty) {
            showSelectionWarning();
            return;
        }
        clearFetchError();
        renderCards(data.cards);
        renderStatusLine(data.status_line);
        if (data.chart) {
            renderChart(data.chart);
        } else if (data.range_error) {
            showRangeWarning(data.range_error);
        }
        if (typeof data.interval_minutes === "number") {
            scheduleAutoRefresh(data.interval_minutes);
        }
    }

    function fetchDashboard() {
        if (fetchInFlight) {
            if (abortController) {
                abortController.abort();
            }
        }

        var firewalls = selectedFirewalls();
        updateSelectAllState(firewalls.length);
        if (firewalls.length === 0) {
            showSelectionWarning();
            return; // RNF-6: zero fetches with an empty selection
        }

        var range = rangeSelect.value;
        var start = rangeStart.value;
        var end = rangeEnd.value;
        if (range === "custom") {
            if (!start || !end) {
                showRangeWarning("Pick both a start and an end date.");
                return; // RNF-6: zero fetches without both dates
            }
            if (start > end) {
                showRangeWarning("Custom range start is after its end.");
                return; // RNF-6: zero fetches with an inverted range
            }
        }

        var params = new URLSearchParams();
        firewalls.forEach(function (name) {
            params.append("firewall", name);
        });
        params.set("range", range);
        if (range === "custom") {
            params.set("start", start);
            params.set("end", end);
        }

        abortController = new AbortController();
        fetchInFlight = true;
        fetch("/api/dashboard?" + params.toString(), {
            signal: abortController.signal,
        })
            .then(function (response) {
                if (!response.ok) {
                    throw new Error("request failed");
                }
                return response.json();
            })
            .then(function (data) {
                render(data);
            })
            .catch(function (error) {
                if (error.name !== "AbortError") {
                    showFetchError();
                }
            })
            .finally(function () {
                fetchInFlight = false;
            });
    }

    rangeSelect.addEventListener("change", function () {
        var isCustom = rangeSelect.value === "custom";
        rangeStart.disabled = !isCustom;
        rangeEnd.disabled = !isCustom;
        fetchDashboard();
    });
    rangeStart.addEventListener("change", fetchDashboard);
    rangeEnd.addEventListener("change", fetchDashboard);
    document.querySelectorAll('input[name="firewall"]').forEach(function (box) {
        box.addEventListener("change", fetchDashboard);
    });
    filtersToggleButton.addEventListener("click", toggleFiltersPanel);
    firewallListToggle.addEventListener("click", function () {
        toggle(firewallListToggle, firewallList);
    });
    rangeToggle.addEventListener("click", function () {
        toggle(rangeToggle, rangeFields);
    });
    filtersSectionToggle.addEventListener("click", function () {
        toggle(filtersSectionToggle, filtersSections);
    });
    selectAllBox.addEventListener("change", onSelectAllChange);
    document.addEventListener("keydown", function (event) {
        if (event.key === "Escape" && !filtersPanel.classList.contains("collapsed")) {
            toggleFiltersPanel();
            filtersToggleButton.focus();
        }
    });

    var resizeDebounce = null;
    window.addEventListener("resize", function () {
        if (resizeDebounce !== null) {
            clearTimeout(resizeDebounce);
        }
        resizeDebounce = setTimeout(resizeChart, 120);
    });

    fetchDashboard();
})();
