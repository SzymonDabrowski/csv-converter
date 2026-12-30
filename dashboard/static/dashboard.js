function delay(milliseconds) {
  return new Promise((resolve) => setTimeout(resolve, milliseconds));
}

document.addEventListener("click", (event) => {
  const dismissButton = event.target.closest(".dismiss-message");
  if (!dismissButton) {
    return;
  }
  const message = dismissButton.closest(".message");
  const messages = message.closest("#flash-messages");
  message.remove();
  if (!messages.querySelector(".message")) {
    messages.remove();
  }
});

document.querySelectorAll(".inline-income-form").forEach((form) => {
  const edit = form.parentElement.querySelector(".income-edit-button");
  const displays = form.querySelectorAll(".income-value-display");
  const inputs = form.querySelectorAll(".income-value-input");
  const actions = form.querySelector(".income-edit-actions");
  const cancel = form.querySelector(".income-cancel-button");

  function closeEditor() {
    form.reset();
    inputs.forEach((input) => {
      input.hidden = true;
      input.disabled = true;
    });
    displays.forEach((display) => { display.hidden = false; });
    actions.hidden = true;
    edit.hidden = false;
    edit.focus();
  }

  edit.addEventListener("click", () => {
    displays.forEach((display) => { display.hidden = true; });
    inputs.forEach((input) => {
      input.disabled = false;
      input.hidden = false;
    });
    actions.hidden = false;
    edit.hidden = true;
    inputs[0].focus();
    inputs[0].select();
  });
  cancel.addEventListener("click", closeEditor);
  document.addEventListener("keydown", (event) => {
    if (
      event.key !== "Escape" ||
      actions.hidden ||
      event.defaultPrevented ||
      document.querySelector("dialog[open]") ||
      event.target.closest(".transaction-choice-dropdown[open]")
    ) {
      return;
    }
    event.preventDefault();
    closeEditor();
  });
  form.addEventListener("submit", () => {
    inputs.forEach((input) => {
      if (input.dataset.inherited === "true" && input.value === input.defaultValue) {
        input.value = "";
      }
    });
  });
});

["import", "settings"].forEach((name) => {
  const dialog = document.querySelector(`#${name}-dialog`);
  if (!dialog) {
    return;
  }
  document
    .querySelector(`#open-${name}-dialog`)
    .addEventListener("click", () => dialog.showModal());
  document
    .querySelector(`#close-${name}-dialog`)
    .addEventListener("click", () => dialog.close());
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) {
      dialog.close();
    }
  });
});

const importDialog = document.querySelector("#import-dialog");
if (importDialog) {
  const form = importDialog.querySelector(".import-form");
  const dropzone = form.querySelector(".import-dropzone");
  const input = dropzone.querySelector("input");
  const status = dropzone.querySelector(".import-file-status");
  const prompt = status.textContent;
  function showSelectedFiles() {
    const names = Array.from(input.files, (file) => file.name);
    status.textContent = names.join(", ") || prompt;
  }
  input.addEventListener("change", showSelectedFiles);
  input.addEventListener("dragenter", () => dropzone.classList.add("is-dragging"));
  ["dragleave", "drop"].forEach((type) => {
    input.addEventListener(type, () => dropzone.classList.remove("is-dragging"));
  });
  importDialog.addEventListener("close", () => {
    form.reset();
    showSelectedFiles();
  });
}

const settingsDialog = document.querySelector("#settings-dialog");
if (settingsDialog) {
  const menu = settingsDialog.querySelector("#settings-menu");
  const back = settingsDialog.querySelector("#settings-back");
  function showSettingsView(name) {
    menu.hidden = Boolean(name);
    back.hidden = !name;
    settingsDialog.querySelectorAll("[data-settings-view]").forEach((view) => {
      view.hidden = view.dataset.settingsView !== name;
    });
    settingsDialog.scrollTop = 0;
  }
  showSettingsView("");
  document.querySelector("#open-settings-dialog").addEventListener("click", () => {
    showSettingsView("");
  });
  menu.addEventListener("click", (event) => {
    const button = event.target.closest("[data-settings-target]");
    if (button) {
      showSettingsView(button.dataset.settingsTarget);
      back.focus();
    }
  });
  back.addEventListener("click", () => {
    showSettingsView("");
    menu.querySelector("button").focus();
  });
}

function initializeMonthlyChart(section) {
  const monthlyChartView = section.querySelector("#monthly-chart-view");
  const monthlyChart = section.querySelector(".year-chart");
  const priorityLegend = section.querySelector(".year-chart-legend");
  const priorityButtons = priorityLegend.querySelectorAll(
    ".chart-priority-legend-button",
  );
  const chartColumns = Array.from(monthlyChart.querySelectorAll(".chart-column"));
  const columnSegments = new Map(
    chartColumns.map((column) => {
      const bar = column.querySelector(".chart-bar");
      const segments = Array.from(
        column.querySelectorAll(".chart-priority-highlight"),
      );
      segments.forEach((segment) => {
        if (Number(segment.dataset.value) < 0) {
          bar.appendChild(segment);
        }
      });
      return [column, segments];
    }),
  );
  let highlightedPriority = "";
  const chartValues = Array.from(monthlyChart.querySelectorAll(".chart-value"));
  const chartLabels = Array.from(monthlyChart.querySelectorAll(".chart-label"));
  new ResizeObserver(() => {
    // Measure the untilted text, then tilt only what does not fit.
    monthlyChart.classList.remove("has-tilted-values", "has-tilted-labels");
    const valuesClipped = chartValues.some(
      (value) => value.scrollWidth > value.clientWidth,
    );
    const labelBounds = chartLabels.map((label) => label.getBoundingClientRect());
    const labelsCrowded = labelBounds.some(
      (bounds, index) => index > 0 && bounds.left - labelBounds[index - 1].right < 2,
    );
    monthlyChart.classList.toggle("has-tilted-values", valuesClipped);
    monthlyChart.classList.toggle("has-tilted-labels", labelsCrowded);
  }).observe(monthlyChart);
  const initialUrl = new URL(window.location.href);
  const initialPriority = Array.from(priorityButtons).find(
    (button) =>
      button.dataset.priority === initialUrl.searchParams.get("chart_priority"),
  );
  if (initialUrl.searchParams.get("chart_view") === "all") {
    monthlyChartView.value = "all";
    highlightedPriority = initialPriority ? initialPriority.dataset.priority : "";
  }

  function updateMonthlyChart() {
    const showPriorityBreakdown = monthlyChartView.value === "all";
    const showAllPriorities = showPriorityBreakdown && !highlightedPriority;
    const selectedPriority = showPriorityBreakdown ? highlightedPriority : "";
    const chartUrl = new URL(window.location.href);
    if (showPriorityBreakdown) {
      chartUrl.searchParams.set("chart_view", "all");
    } else {
      chartUrl.searchParams.delete("chart_view");
    }
    if (selectedPriority) {
      chartUrl.searchParams.set("chart_priority", selectedPriority);
    } else {
      chartUrl.searchParams.delete("chart_priority");
    }
    window.history.replaceState(
      window.history.state,
      "",
      `${chartUrl.pathname}${chartUrl.search}${chartUrl.hash}`,
    );
    priorityLegend.hidden = !showPriorityBreakdown;
    monthlyChart.classList.toggle("is-priority-stacked", showAllPriorities);
    monthlyChart.classList.toggle(
      "is-priority-highlighted",
      Boolean(selectedPriority),
    );
    priorityButtons.forEach((button) => {
      button.setAttribute(
        "aria-pressed",
        String(button.dataset.priority === selectedPriority),
      );
    });
    chartColumns.forEach((column) => {
      const segments = columnSegments.get(column);
      const bar = column.querySelector(".chart-bar");
      const stack = column.querySelector(".chart-priority-stack");
      stack.style.height = "";
      segments.forEach((segment) => {
        segment.classList.remove("is-active", "is-negative");
        segment.style.height = "";
        segment.style.backgroundColor = "";
        segment.style.bottom = "";
        segment.style.top = "";
      });

      if (!showPriorityBreakdown) {
        bar.style.height = `${column.dataset.totalHeight}px`;
        column.dataset.chartTooltip = `${column.dataset.month}: ${column.dataset.total}${
          column.classList.contains("forecast-column") ? " forecast" : ""
        }`;
        column.setAttribute("aria-label", column.dataset.chartTooltip);
        return;
      }

      if (showAllPriorities) {
        stack.style.height = `${column.dataset.positiveHeight}px`;
        bar.style.height = `${
          column.classList.contains("forecast-column")
            ? column.dataset.totalHeight
            : column.dataset.positiveHeight
        }px`;
        let positiveOffset = 0;
        let negativeOffset = 0;
        const positiveSegments = segments.filter(
          (segment) => Number(segment.dataset.value) > 0,
        );
        const positiveTotal = positiveSegments.reduce(
          (sum, segment) => sum + Number(segment.dataset.value), 0,
        );
        segments.forEach((segment) => {
          const value = Number(segment.dataset.value);
          if (value > 0) {
            const height =
              Number(column.dataset.positiveHeight) * value / positiveTotal;
            segment.classList.add("is-active");
            segment.style.height = `${height}px`;
            segment.style.bottom = `${positiveOffset}px`;
            segment.style.backgroundColor = segment.dataset.color;
            positiveOffset += height;
          } else if (value < 0) {
            segment.classList.add("is-active", "is-negative");
            segment.style.height = "5px";
            segment.style.top = `calc(100% + ${negativeOffset}px)`;
            segment.style.backgroundColor = segment.dataset.color;
            negativeOffset += 5;
          }
        });
        const forecast = column.classList.contains("forecast-column");
        column.dataset.chartTooltip = `${column.dataset.month}: ${column.dataset.total}${
          forecast ? " forecast\nActual priority breakdown:" : ""
        }\n${segments
          .map(
            (segment) =>
              `${segment.dataset.priority}: ${segment.dataset.amount}`,
          )
          .join("\n")}`;
        column.setAttribute("aria-label", column.dataset.chartTooltip);
        return;
      }

      bar.style.height = `${column.dataset.totalHeight}px`;
      const highlight = segments.find(
        (segment) => segment.dataset.priority === selectedPriority,
      );
      if (highlight && Number(highlight.dataset.value) !== 0) {
        highlight.classList.add("is-active");
        highlight.style.height = `${highlight.dataset.height}px`;
        highlight.style.backgroundColor = highlight.dataset.color;
        if (Number(highlight.dataset.value) < 0) {
          highlight.classList.add("is-negative");
        }
      }
      column.dataset.chartTooltip = `${column.dataset.month}: ${column.dataset.total}${
        column.classList.contains("forecast-column") ? " forecast\nActual " : "\n"
      }${selectedPriority}: ${
        highlight ? highlight.dataset.amount : "0,00 zł"
      }`;
      column.setAttribute("aria-label", column.dataset.chartTooltip);
    });
  }

  monthlyChartView.addEventListener("change", () => {
    highlightedPriority = "";
    updateMonthlyChart();
  });
  priorityButtons.forEach((button) => {
    button.addEventListener("click", () => {
      highlightedPriority =
        highlightedPriority === button.dataset.priority
          ? ""
          : button.dataset.priority;
      updateMonthlyChart();
    });
  });
  updateMonthlyChart();
}

const monthlySpending = document.querySelector("#monthly-spending");
if (monthlySpending) {
  initializeMonthlyChart(monthlySpending);
}

let spendingChartResizeHandler;
function initializeSpendingChart(section) {
  if (spendingChartResizeHandler) {
    window.removeEventListener("resize", spendingChartResizeHandler);
    spendingChartResizeHandler = null;
  }
  const spendingChartPanel = section.querySelector(".priority-chart-panel");
  if (!spendingChartPanel) {
    return;
  }
  const chartDetail = spendingChartPanel.querySelector(".chart-hover-detail");
  const chartTargets = spendingChartPanel.querySelectorAll(
    "[data-chart-category]",
  );
  const priorityChart = spendingChartPanel.querySelector(".priority-chart");
  const zeroLine = priorityChart.querySelector(".priority-chart-zero-line");

  if (zeroLine) {
    const chartTracks = priorityChart.querySelectorAll(".diverging-track");
    const firstTrack = chartTracks[0];
    const lastTrack = chartTracks[chartTracks.length - 1];
    spendingChartResizeHandler = () => {
      const chartBounds = priorityChart.getBoundingClientRect();
      const firstTrackBounds = firstTrack.getBoundingClientRect();
      const lastTrackBounds = lastTrack.getBoundingClientRect();
      const zeroPosition = Number.parseFloat(
        window
          .getComputedStyle(firstTrack)
          .getPropertyValue("--zero-position"),
      );
      zeroLine.style.left = `${
        firstTrackBounds.left -
        chartBounds.left +
        (firstTrackBounds.width * zeroPosition) / 100
      }px`;
      zeroLine.style.top = `${firstTrackBounds.top - chartBounds.top}px`;
      zeroLine.style.height = `${
        lastTrackBounds.bottom - firstTrackBounds.top
      }px`;
    };

    spendingChartResizeHandler();
    window.addEventListener("resize", spendingChartResizeHandler);
  }

  function getChartTarget(target) {
    return target instanceof Element
      ? target.closest("[data-chart-category]")
      : null;
  }

  function activateChartCategory(target) {
    const category = target.dataset.chartCategory;
    spendingChartPanel.classList.add("is-category-highlighted");
    chartTargets.forEach((chartTarget) => {
      chartTarget.classList.toggle(
        "is-active",
        chartTarget.dataset.chartCategory === category,
      );
    });
    chartDetail.textContent = target.dataset.chartDetail;
  }

  function clearChartCategory() {
    spendingChartPanel.classList.remove("is-category-highlighted");
    chartTargets.forEach((chartTarget) =>
      chartTarget.classList.remove("is-active"),
    );
    chartDetail.textContent = "";
  }

  function handleChartExit(event) {
    const currentTarget = getChartTarget(event.target);
    if (!currentTarget) {
      return;
    }
    const nextTarget = getChartTarget(event.relatedTarget);
    if (
      nextTarget &&
      nextTarget.dataset.chartCategory ===
        currentTarget.dataset.chartCategory
    ) {
      return;
    }
    if (nextTarget) {
      activateChartCategory(nextTarget);
    } else {
      clearChartCategory();
    }
  }

  spendingChartPanel.addEventListener("pointerover", (event) => {
    const target = getChartTarget(event.target);
    if (target) {
      activateChartCategory(target);
    }
  });
  spendingChartPanel.addEventListener("pointerout", handleChartExit);
  spendingChartPanel.addEventListener("focusin", (event) => {
    const target = getChartTarget(event.target);
    if (target) {
      activateChartCategory(target);
    }
  });
  spendingChartPanel.addEventListener("focusout", handleChartExit);
}

const spendingBreakdown = document.querySelector("#spending-breakdown");
if (spendingBreakdown) {
  initializeSpendingChart(spendingBreakdown);
}

function getTooltipTarget(target) {
  return target instanceof Element
    ? target.closest("[data-chart-tooltip]")
    : null;
}

function showChartTooltip(event) {
  const target = getTooltipTarget(event.target);
  if (!target) {
    return;
  }
  const tooltip = document.querySelector("#chart-tooltip");
  tooltip.textContent = target.dataset.chartTooltip;
  tooltip.hidden = false;
  const bounds = target.getBoundingClientRect();
  const x = event.type.startsWith("pointer") ? event.clientX : bounds.left;
  const y = event.type.startsWith("pointer") ? event.clientY : bounds.top;
  const tooltipBounds = tooltip.getBoundingClientRect();
  tooltip.style.left = `${Math.max(8, Math.min(x + 12, window.innerWidth - tooltipBounds.width - 8))}px`;
  tooltip.style.top = `${Math.max(8, Math.min(y + 12, window.innerHeight - tooltipBounds.height - 8))}px`;
  if (target.classList.contains("balance-point-target")) {
    // The line under the chart has room for one row only.
    document.querySelector("#savings-hover-detail").textContent =
      target.dataset.chartTooltip.replace("\n", " - ").replace(/\n/g, ", ");
  }
}

function hideChartTooltip(event) {
  const target = getTooltipTarget(event.target);
  if (!target || target === getTooltipTarget(event.relatedTarget)) {
    return;
  }
  document.querySelector("#chart-tooltip").hidden = true;
  if (target.classList.contains("balance-point-target")) {
    document.querySelector("#savings-hover-detail").textContent =
      "Hover over or focus a month to see its value.";
  }
}

document.addEventListener("pointerover", showChartTooltip);
document.addEventListener("pointermove", showChartTooltip);
document.addEventListener("pointerout", hideChartTooltip);
document.addEventListener("focusin", showChartTooltip);
document.addEventListener("focusout", hideChartTooltip);

function createCompletionCell(row, message) {
  const cell = document.createElement("td");
  cell.className = "review-completion-cell";
  cell.colSpan = row.cells.length;
  const status = document.createElement("span");
  status.className = "review-completion-message";
  status.setAttribute("role", "status");
  status.setAttribute("aria-live", "polite");
  status.textContent = message;
  cell.append(status);
  return cell;
}

async function collapseRow(row, message, scrollPosition) {
  row.replaceChildren(createCompletionCell(row, message));
  const reducedMotion = window.matchMedia(
    "(prefers-reduced-motion: reduce)",
  ).matches;
  await delay(reducedMotion ? 0 : 900);
  row.classList.add("review-row-collapsing");
  await delay(reducedMotion ? 0 : 600);
  row.remove();
  requestAnimationFrame(() => window.scrollTo(0, scrollPosition));
}

async function finishReviewRow(form, message, scrollPosition) {
  const row = form.closest("tr");
  const reviewSection = form.closest("#ambiguous-review");
  const pendingBadge = reviewSection.querySelector(".section-heading .badge");
  const pendingCount = Number.parseInt(pendingBadge.textContent, 10) - 1;
  pendingBadge.textContent = `${Math.max(0, pendingCount)} pending`;

  await collapseRow(row, message, scrollPosition);
  if (pendingCount === 0) {
    reviewSection.remove();
  }
}

function openTransactionFilterPanels(root) {
  return Array.from(
    root.querySelectorAll(".transaction-filter-panel:not([hidden])"),
    (panel) => panel.id,
  );
}

function updateTransactionChoiceSummary(dropdown) {
  const count = dropdown.querySelectorAll("input[type='checkbox']:checked").length;
  const name = dropdown.dataset.choiceName;
  dropdown.querySelector("summary").textContent = count
    ? `${count} ${count === 1 ? dropdown.dataset.choiceSingular : name} selected`
    : `Select ${name}`;
}

const transactionAmountValues = new WeakMap();
const selectedTransactions = new Map();
let allMatchingSelected = false;

function initializeTransactionFilterControls(root, openPanels) {
  if (root !== document) {
    // DOMParser activates no-JavaScript form controls in refreshed fragments.
    root.querySelectorAll("noscript").forEach((item) => item.remove());
  }
  selectedTransactions.clear();
  allMatchingSelected = false;
  const pages = root.id === "transaction-pages"
    ? root : root.querySelector("#transaction-pages");
  if (pages) {
    const bulkToolbar = pages.querySelector(".transaction-bulk-toolbar");
    if (bulkToolbar) {
      bulkToolbar.hidden = false;
      pages.querySelectorAll(".transaction-selection-cell").forEach((cell) => {
        cell.hidden = false;
      });
    }
  }
  const toolbar = root.querySelector(".transaction-filter-toolbar");
  if (!toolbar) {
    return;
  }
  toolbar.hidden = false;
  toolbar.querySelectorAll(".transaction-filter-toggle").forEach((button) => {
    const panel = root.querySelector(`#${button.getAttribute("aria-controls")}`);
    const open = openPanels.includes(panel.id);
    panel.hidden = !open;
    button.setAttribute("aria-expanded", String(open));
  });
  root.querySelectorAll(".transaction-date-calendar").forEach((calendar) => {
    calendar.hidden = typeof calendar.querySelector("input").showPicker !== "function";
  });
  root.querySelectorAll(".transaction-choice-dropdown")
    .forEach(updateTransactionChoiceSummary);
  root.querySelectorAll(".transaction-amount-field input").forEach((input) => {
    transactionAmountValues.set(input, input.value);
  });
}

function updateDashboardSections(refreshedDocument, selectors) {
  selectors.forEach((selector) => {
    const currentSection = document.querySelector(selector);
    const refreshedSection = refreshedDocument.querySelector(selector);
    if (currentSection && refreshedSection) {
      if (
        (selector === "#transactions" || selector === "#transaction-pages") &&
        paginationController
      ) {
        paginationController.abort();
      }
      if (selector === "#transactions" || selector === "#transaction-pages") {
        initializeTransactionFilterControls(
          refreshedSection, openTransactionFilterPanels(currentSection),
        );
      }
      currentSection.replaceWith(refreshedSection);
      if (selector === "#cumulative-savings") {
        syncSavingsComparisonToggle();
      }
      if (selector === "#monthly-spending") {
        initializeMonthlyChart(refreshedSection);
      } else if (selector === "#spending-breakdown") {
        initializeSpendingChart(refreshedSection);
      }
    } else if (currentSection) {
      currentSection.remove();
    } else if (selector === "#flash-messages" && refreshedSection) {
      document.querySelector(".page-heading").after(refreshedSection);
    }
  });
}

function updateManualTransactionRows(form) {
  const removeButtons = form.querySelectorAll(".manual-transaction-remove");
  const count = removeButtons.length;
  removeButtons.forEach((button) => {
    button.disabled = count === 1;
  });
  form.querySelector(".manual-transaction-submit").textContent =
    count === 1 ? "Add transaction" : `Add ${count} transactions`;
}

document.addEventListener("click", (event) => {
  const button = event.target.closest(
    ".manual-transaction-add, .manual-transaction-remove, .manual-transaction-cancel",
  );
  if (!button) {
    return;
  }
  const form = button.closest("form");
  const rows = form.querySelector(".manual-transaction-rows");
  if (button.classList.contains("manual-transaction-cancel")) {
    while (rows.children.length > 1) {
      rows.lastElementChild.remove();
    }
    form.reset();
    const amount = form.querySelector(".transaction-amount-field input");
    transactionAmountValues.delete(amount);
    amount.classList.remove("transaction-amount-rejected");
    form.querySelector(".review-error").hidden = true;
    form.querySelector(".manual-transaction-status").textContent = "";
    const details = form.closest("details");
    details.open = false;
    details.querySelector("summary").focus();
  } else if (button.classList.contains("manual-transaction-add")) {
    const previous = rows.lastElementChild;
    const row = previous.cloneNode(true);
    row.querySelectorAll("input").forEach((input) => {
      input.value = input.type === "date"
        ? previous.querySelector("input[type='date']").value
        : "";
      input.classList.remove("transaction-amount-rejected");
    });
    row.querySelector(".transaction-amount-feedback").textContent = "";
    row.querySelectorAll("select").forEach((select) => {
      select.selectedIndex = 0;
    });
    rows.append(row);
    row.querySelector("select").focus();
  } else {
    const row = button.closest(".manual-transaction-row");
    const neighbour = row.nextElementSibling || row.previousElementSibling;
    row.remove();
    neighbour.querySelector("input").focus();
  }
  updateManualTransactionRows(form);
});

document.addEventListener("submit", async (event) => {
  const form = event.target.closest(".manual-transaction-form");
  if (!form || event.defaultPrevented) {
    return;
  }
  event.preventDefault();
  if (
    document.querySelector(".transaction-edit-row:not([hidden])") &&
    !window.confirm("Adding transactions will discard the transaction edit in progress. Continue?")
  ) {
    return;
  }
  const data = new FormData(form);
  const controls = Array.from(form.querySelectorAll("input, select, button"), (control) => [
    control, control.disabled,
  ]);
  const feedback = form.querySelector(".review-error");
  const status = form.querySelector(".manual-transaction-status");
  feedback.hidden = true;
  status.textContent = "";
  controls.forEach(([control]) => { control.disabled = true; });
  let saved = false;
  let rejected = false;
  try {
    const response = await fetch(form.action, {
      method: "POST",
      body: data,
      headers: { "X-Requested-With": "XMLHttpRequest" },
    });
    const result = await response.json();
    if (!response.ok) {
      rejected = response.status >= 400 && response.status < 500;
      throw new Error(result.error || "Could not add transactions.");
    }
    saved = true;
    const refreshedResponse = await fetch(window.location.href);
    if (!refreshedResponse.ok) {
      throw new Error("Dashboard refresh failed.");
    }
    const refreshedDocument = new DOMParser().parseFromString(
      await refreshedResponse.text(), "text/html",
    );
    if (!refreshedDocument.querySelector("#transaction-pages")) {
      throw new Error("Dashboard refresh failed.");
    }
    const oldTop = form.getBoundingClientRect().top;
    updateClassifiedDashboard(refreshedDocument);
    updateDashboardSections(refreshedDocument, [".period-picker"]);
    const refreshedForm = document.querySelector(".manual-transaction-form");
    if (refreshedForm) {
      refreshedForm.closest("details").open = true;
      refreshedForm.querySelector(".manual-transaction-status").textContent = result.message;
      window.scrollBy(0, refreshedForm.getBoundingClientRect().top - oldTop);
      refreshedForm.querySelector(".manual-transaction-submit").focus({ preventScroll: true });
    } else {
      document.querySelector("#transaction-page-announcement").textContent = result.message;
    }
  } catch (error) {
    const currentForm = form.isConnected
      ? form : document.querySelector(".manual-transaction-form");
    const errorFeedback = currentForm
      ? currentForm.querySelector(".review-error")
      : document.querySelector(".transaction-page-error");
    errorFeedback.textContent = saved
      ? "Transactions added, but the dashboard could not refresh. Reload the page."
      : rejected
        ? error.message
        : "Could not confirm whether transactions were added. Reload the page before trying again.";
    errorFeedback.hidden = false;
    if (rejected && form.isConnected) {
      controls.forEach(([control, wasDisabled]) => { control.disabled = wasDisabled; });
    } else if (!rejected && currentForm) {
      currentForm.querySelector(".manual-transaction-submit").disabled = true;
    }
  }
});

document.addEventListener("click", (event) => {
  const row = event.target.closest(".monthly-savings tbody tr");
  if (!row || event.target.closest("a") || window.getSelection().toString()) {
    return;
  }
  const link = row.querySelector("a");
  if (event.ctrlKey || event.metaKey) {
    window.open(link.href, "_blank", "noopener");
  } else {
    link.click();
  }
});

const SAVINGS_COMPARISON_KEY = "showSavingsComparison";

// The class lives on <html> so that it survives section refreshes.
function syncSavingsComparisonToggle() {
  const toggle = document.querySelector("#savings-comparison-toggle");
  if (toggle) {
    // A disabled switch hides the comparison without forgetting the preference.
    let preferred = false;
    try {
      preferred = localStorage.getItem(SAVINGS_COMPARISON_KEY) === "true";
    } catch (error) {
      preferred = document.documentElement.classList.contains("show-savings-comparison");
    }
    toggle.checked = preferred && !toggle.disabled;
    document.documentElement.classList.toggle("show-savings-comparison", toggle.checked);
  }
}

document.addEventListener("change", (event) => {
  if (event.target.id !== "savings-comparison-toggle") {
    return;
  }
  document.documentElement.classList.toggle("show-savings-comparison", event.target.checked);
  try {
    localStorage.setItem(SAVINGS_COMPARISON_KEY, event.target.checked);
  } catch (error) {
    // Storage can be blocked; the switch still works until the page reloads.
  }
});

syncSavingsComparisonToggle();

let paginationController = null;
initializeTransactionFilterControls(document, []);

async function loadTransactionPage(url, anchorSelector, pushHistory, focusSelector) {
  if (paginationController) {
    paginationController.abort();
  }
  const controller = new AbortController();
  paginationController = controller;
  const pages = document.querySelector("#transaction-pages");
  const errorMessage = document.querySelector(".transaction-page-error");
  pages.before(errorMessage);
  pages.setAttribute("aria-busy", "true");
  errorMessage.hidden = true;

  try {
    const response = await fetch(url, { signal: controller.signal });
    if (!response.ok) {
      const errorDocument = new DOMParser().parseFromString(
        await response.text(), "text/html",
      );
      const detail = errorDocument.querySelector("p");
      throw new Error(
        detail ? detail.textContent : "Could not load transactions. Please try again.",
      );
    }
    const refreshedDocument = new DOMParser().parseFromString(
      await response.text(),
      "text/html",
    );
    const refreshedPages = refreshedDocument.querySelector("#transaction-pages");
    if (!refreshedPages) {
      throw new Error("Could not load transactions. Please try again.");
    }
    if (controller.signal.aborted || !pages.isConnected) {
      return;
    }
    initializeTransactionFilterControls(
      refreshedPages, openTransactionFilterPanels(pages),
    );
    const oldAnchor = pages.querySelector(anchorSelector) || pages;
    const oldTop = oldAnchor.getBoundingClientRect().top;
    pages.replaceWith(refreshedPages);
    const newAnchor = refreshedPages.querySelector(anchorSelector) || refreshedPages;
    window.scrollBy(0, newAnchor.getBoundingClientRect().top - oldTop);
    if (pushHistory) {
      window.history.pushState(window.history.state, "", url);
    }
    const status = refreshedPages.querySelector(".transaction-pagination .subtle");
    const pageLabel = refreshedPages.querySelector(".transaction-page-links span");
    document.querySelector("#transaction-page-announcement").textContent = [
      status.textContent.trim(),
      pageLabel ? pageLabel.textContent.trim() : "",
    ].filter(Boolean).join(". ");
    if (focusSelector) {
      const focusTarget =
        refreshedPages.querySelector(focusSelector) ||
        refreshedPages.querySelector(".transaction-page-links a") ||
        refreshedPages.querySelector("select[name='per_page']");
      if (focusTarget) {
        focusTarget.focus({ preventScroll: true });
      }
    }
  } catch (error) {
    if (error.name !== "AbortError") {
      errorMessage.textContent = error.message ||
        "Could not load transactions. Please try again or reload the page.";
      const anchor = pages.querySelector(anchorSelector);
      if (anchor) {
        anchor.before(errorMessage);
      }
      errorMessage.hidden = false;
    }
  } finally {
    if (paginationController === controller) {
      paginationController = null;
      if (pages.isConnected) {
        pages.removeAttribute("aria-busy");
      }
    }
  }
}

document.addEventListener("click", (event) => {
  const link = event.target.closest(".transaction-page-links a");
  if (
    !link || event.defaultPrevented || event.button !== 0 ||
    event.ctrlKey || event.metaKey || event.shiftKey || event.altKey
  ) {
    return;
  }
  event.preventDefault();
  const url = new URL(link.href);
  const label = link.textContent.trim();
  const focusSelector = label === "Next"
    ? ".transaction-page-links a:last-child"
    : ".transaction-page-links a:first-child";
  loadTransactionPage(url, ".transaction-page-links", true, focusSelector);
});

document.addEventListener("submit", (event) => {
  const form = event.target.closest("form.transaction-filter-panel");
  if (!form || event.defaultPrevented) {
    return;
  }
  event.preventDefault();
  const url = new URL(form.action);
  url.search = new URLSearchParams(new FormData(form)).toString();
  const apply = event.submitter && event.submitter.dataset.filterApply === "sorting"
    ? "sorting" : "filters";
  loadTransactionPage(
    url, ".transaction-filters", true, `[data-filter-apply='${apply}']`,
  );
});

document.addEventListener("input", (event) => {
  const input = event.target.closest(".transaction-amount-field input");
  if (!input) {
    return;
  }
  const start = input.selectionStart;
  const end = input.selectionEnd;
  const normalized = input.value.replace(/\./g, ",");
  const feedback = input.closest(".transaction-amount-group")
    .querySelector(".transaction-amount-feedback");
  if (!/^-?(?:[0-9]+(?:,[0-9]{0,2})?)?$/.test(normalized)) {
    input.value = transactionAmountValues.get(input) || "";
    const position = Math.min(start, input.value.length);
    input.setSelectionRange(position, position);
    input.classList.add("transaction-amount-rejected");
    feedback.textContent =
      "Use digits, one comma, and at most two decimal places. A leading minus sign is allowed.";
    return;
  }
  if (input.value !== normalized) {
    input.value = normalized;
    input.setSelectionRange(start, end);
  }
  transactionAmountValues.set(input, input.value);
  input.classList.remove("transaction-amount-rejected");
  feedback.textContent = "";
});

document.addEventListener("click", (event) => {
  const button = event.target.closest(".transaction-date-calendar button");
  if (!button) {
    return;
  }
  const calendar = button.closest(".transaction-date-calendar");
  const picker = calendar.querySelector("input");
  const value = calendar.parentElement.querySelector("input[type='text']").value;
  const parts = /^(\d{2})\.(\d{2})\.(\d{4})$/.exec(value);
  picker.value = parts ? `${parts[3]}-${parts[2]}-${parts[1]}` : "";
  try {
    picker.showPicker();
  } catch (error) {
    const feedback = document.querySelector(".transaction-page-error");
    feedback.textContent = "Could not open the calendar. Enter the date as dd.mm.yyyy.";
    feedback.hidden = false;
  }
});

document.addEventListener("change", (event) => {
  const checkbox = event.target.closest(".transaction-choice-dropdown input[type='checkbox']");
  if (checkbox) {
    updateTransactionChoiceSummary(checkbox.closest(".transaction-choice-dropdown"));
  }
});

document.addEventListener("click", (event) => {
  const current = event.target.closest(".transaction-choice-dropdown");
  document.querySelectorAll(".transaction-choice-dropdown[open]").forEach((dropdown) => {
    if (dropdown !== current) {
      dropdown.open = false;
    }
  });
});

document.addEventListener("keydown", (event) => {
  if (event.key !== "Escape") {
    return;
  }
  const dropdown = event.target.closest(".transaction-choice-dropdown[open]");
  if (dropdown) {
    dropdown.open = false;
    dropdown.querySelector("summary").focus();
    event.preventDefault();
  }
});

document.addEventListener("change", (event) => {
  const picker = event.target.closest(".transaction-date-calendar input");
  if (!picker) {
    return;
  }
  const parts = picker.value.split("-");
  picker.closest(".transaction-date-field").querySelector("input[type='text']").value =
    parts.length === 3 ? `${parts[2]}.${parts[1]}.${parts[0]}` : "";
});

document.addEventListener("click", (event) => {
  const button = event.target.closest(".transaction-filter-toggle");
  if (!button) {
    return;
  }
  const panel = document.getElementById(button.getAttribute("aria-controls"));
  const shouldOpen = panel.hidden;
  button.closest(".transaction-filter-toolbar")
    .querySelectorAll(".transaction-filter-toggle")
    .forEach((toggle) => {
      document.getElementById(toggle.getAttribute("aria-controls")).hidden = true;
      toggle.setAttribute("aria-expanded", "false");
    });
  if (shouldOpen) {
    panel.hidden = false;
    button.setAttribute("aria-expanded", "true");
  }
});

document.addEventListener("click", (event) => {
  const link = event.target.closest(".transaction-filter-actions a, .transaction-filter-clear");
  if (
    !link || event.defaultPrevented || event.button !== 0 ||
    event.ctrlKey || event.metaKey || event.shiftKey || event.altKey
  ) {
    return;
  }
  event.preventDefault();
  loadTransactionPage(
    new URL(link.href), ".transaction-filters", true,
    link.dataset.clear
      ? `[aria-controls='${link.dataset.clear}']`
      : "[data-filter-apply='filters']",
  );
});

let transactionPageSizeRequest = null;

async function applyTransactionPageSize(select) {
  const pending = transactionPageSizeRequest;
  if (select.value === select.dataset.applied) {
    if (pending && pending.select === select && paginationController === pending.controller) {
      pending.controller.abort();
    }
    return;
  }
  if (
    pending && pending.select === select && pending.value === select.value &&
    paginationController === pending.controller && !pending.controller.signal.aborted
  ) {
    return;
  }
  const url = new URL(window.location.href);
  url.searchParams.set("page", "1");
  url.searchParams.set("per_page", select.value);
  const request = loadTransactionPage(
    url, ".transaction-pagination", true, ".transaction-pagination select",
  );
  const current = {
    select, value: select.value, controller: paginationController,
  };
  transactionPageSizeRequest = current;
  try {
    await request;
  } finally {
    if (transactionPageSizeRequest === current) {
      transactionPageSizeRequest = null;
      if (select.isConnected) {
        select.value = select.dataset.applied;
      }
    }
  }
}

document.addEventListener("change", (event) => {
  const select = event.target.closest(".transaction-pagination select[name='per_page']");
  if (select) {
    applyTransactionPageSize(select);
  }
});

document.addEventListener("submit", (event) => {
  const form = event.target.closest(".transaction-pagination form");
  if (!form || event.defaultPrevented) {
    return;
  }
  event.preventDefault();
  applyTransactionPageSize(form.querySelector("select[name='per_page']"));
});

window.addEventListener("popstate", () => {
  if (document.querySelector("#transaction-pages")) {
    loadTransactionPage(
      new URL(window.location.href), ".transaction-page-links", false, null,
    );
  }
});

function updateClassifiedDashboard(refreshedDocument) {
  updateDashboardSections(refreshedDocument, [
    "#financial-summary",
    "#monthly-spending",
    "#spending-breakdown",
    "#cumulative-savings",
    "#transactions",
    "#flash-messages",
  ]);
}

function resetTransactionEdit(row) {
  row.querySelector("form").reset();
  const amount = row.querySelector(".transaction-amount-field input");
  transactionAmountValues.set(amount, amount.value);
  amount.classList.remove("transaction-amount-rejected");
  row.querySelector(".transaction-amount-feedback").textContent = "";
  row.querySelector(".review-error").hidden = true;
}

document.addEventListener("click", (event) => {
  const open = event.target.closest(".transaction-edit-open");
  if (open) {
    const active = document.querySelector(".transaction-edit-row:not([hidden])");
    if (active) {
      if (!window.confirm("Discard the current transaction edit?")) {
        return;
      }
      resetTransactionEdit(active);
      active.hidden = true;
      active.previousElementSibling.hidden = false;
    }
    const row = open.closest("tr");
    row.hidden = true;
    row.nextElementSibling.hidden = false;
    row.nextElementSibling.querySelector("input").focus();
    return;
  }
  const cancel = event.target.closest(".transaction-edit-cancel");
  if (cancel) {
    const row = cancel.closest("tr");
    resetTransactionEdit(row);
    row.hidden = true;
    row.previousElementSibling.hidden = false;
    row.previousElementSibling.querySelector(".transaction-edit-open").focus();
  }
});

function updateTransactionSelection() {
  const pages = document.querySelector("#transaction-pages");
  const toolbar = pages.querySelector(".transaction-bulk-toolbar");
  if (!toolbar) {
    return;
  }
  const locked = toolbar.dataset.periodLocked === "true";
  const rows = Array.from(pages.querySelectorAll(".transaction-select-row"));
  rows.forEach((row) => { row.checked = selectedTransactions.has(row.value); });
  const selectedOnPage = rows.filter((row) => row.checked).length;
  const selectPage = pages.querySelector(".transaction-select-page");
  selectPage.checked = selectedOnPage === rows.length && rows.length > 0;
  selectPage.indeterminate = selectedOnPage > 0 && selectedOnPage < rows.length;
  toolbar.querySelector(".transaction-selection-count").textContent =
    `${selectedTransactions.size} selected`;
  const matchingCount = Number(toolbar.dataset.matchingCount);
  if (!selectedTransactions.size) {
    allMatchingSelected = false;
  } else if (selectedTransactions.size === matchingCount) {
    allMatchingSelected = true;
  }
  toolbar.querySelector(".transaction-select-matching").textContent = allMatchingSelected
    ? "Unselect all" : `Select all ${matchingCount} matching`;
  toolbar.querySelector(".transaction-clear-selection").hidden =
    !selectedTransactions.size || allMatchingSelected;
  toolbar.querySelector(".transaction-clear-selection").disabled = locked;
  toolbar.querySelector(".transaction-delete-selected").disabled =
    locked || !selectedTransactions.size;
}

document.addEventListener("change", (event) => {
  const row = event.target.closest(".transaction-select-row");
  const selectPage = event.target.closest(".transaction-select-page");
  if (row) {
    if (row.checked) {
      selectedTransactions.set(row.value, row.dataset.fingerprint);
    } else {
      selectedTransactions.delete(row.value);
    }
  } else if (selectPage) {
    document.querySelectorAll("#transaction-pages .transaction-select-row").forEach((item) => {
      if (selectPage.checked) {
        selectedTransactions.set(item.value, item.dataset.fingerprint);
      } else {
        selectedTransactions.delete(item.value);
      }
    });
  } else {
    return;
  }
  updateTransactionSelection();
});

document.addEventListener("click", async (event) => {
  const button = event.target.closest(
    ".transaction-select-matching, .transaction-clear-selection, .transaction-delete-selected",
  );
  if (!button) {
    return;
  }
  const pages = button.closest("#transaction-pages");
  if (button.classList.contains("transaction-clear-selection")) {
    selectedTransactions.clear();
    allMatchingSelected = false;
    updateTransactionSelection();
    return;
  }
  if (button.classList.contains("transaction-select-matching")) {
    if (allMatchingSelected) {
      selectedTransactions.clear();
      allMatchingSelected = false;
    } else {
      JSON.parse(pages.querySelector(".transaction-selection-snapshot").textContent)
        .transactions.forEach(([id, fingerprint]) => { selectedTransactions.set(id, fingerprint); });
      allMatchingSelected = true;
    }
    updateTransactionSelection();
    return;
  }
  if (
    document.querySelector(
      ".transaction-edit-row:not([hidden]), .manual-transaction[open], .income-edit-actions:not([hidden])",
    ) &&
    !window.confirm("Deleting will discard an edit or manual entry in progress. Continue?")
  ) {
    return;
  }
  const transactions = Array.from(selectedTransactions);
  if (!transactions.length || !window.confirm(
    `Permanently delete ${transactions.length} selected transaction(s)? ` +
    "This cannot be undone. You will need to reimport them or add them manually to replace them.",
  )) {
    return;
  }
  const controls = Array.from(
    pages.querySelectorAll(".transaction-bulk-toolbar button, .transaction-select-row, .transaction-select-page"),
    (control) => [control, control.disabled],
  );
  const feedback = document.querySelector(".transaction-page-error");
  feedback.hidden = true;
  controls.forEach(([control]) => { control.disabled = true; });
  let deleted = false;
  let rejected = false;
  try {
    const response = await fetch(button.closest(".transaction-bulk-toolbar").dataset.deleteUrl, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        confirm: true,
        transactions,
        revision: JSON.parse(pages.querySelector(".transaction-selection-snapshot").textContent)
          .revision,
      }),
    });
    const result = await response.json();
    if (!response.ok) {
      rejected = response.status >= 400 && response.status < 500;
      throw new Error(result.error || "Could not delete the selected transactions.");
    }
    deleted = true;
    const refreshedResponse = await fetch(window.location.href);
    if (!refreshedResponse.ok) {
      throw new Error("Dashboard refresh failed.");
    }
    const refreshedDocument = new DOMParser().parseFromString(
      await refreshedResponse.text(), "text/html",
    );
    if (!refreshedDocument.querySelector("#transaction-pages")) {
      throw new Error("Dashboard refresh failed.");
    }
    const oldTop = pages.getBoundingClientRect().top;
    updateClassifiedDashboard(refreshedDocument);
    updateDashboardSections(refreshedDocument, [".period-picker"]);
    const refreshedPages = document.querySelector("#transaction-pages");
    window.scrollBy(0, refreshedPages.getBoundingClientRect().top - oldTop);
    document.querySelector("#transaction-page-announcement").textContent =
      `${result.deleted} transaction(s) permanently deleted.`;
    document.querySelector("#transactions h2").focus({ preventScroll: true });
  } catch (error) {
    const currentFeedback = feedback.isConnected
      ? feedback : document.querySelector(".transaction-page-error");
    currentFeedback.textContent = deleted
      ? "Transactions deleted, but the dashboard could not refresh. Reload the page."
      : rejected
        ? error.message
        : "Could not confirm whether transactions were deleted. Reload the page before trying again.";
    currentFeedback.hidden = false;
    if (rejected && pages.isConnected) {
      controls.forEach(([control, wasDisabled]) => { control.disabled = wasDisabled; });
    } else if (!rejected) {
      const currentButton = document.querySelector(".transaction-delete-selected");
      if (currentButton) {
        currentButton.disabled = true;
      }
    }
  }
});

document.addEventListener("submit", async (event) => {
  const form = event.target.closest(".transaction-delete-form");
  if (!form || event.defaultPrevented) {
    return;
  }
  event.preventDefault();
  if (
    document.querySelector(".transaction-edit-row:not([hidden])") &&
    !window.confirm("Deleting will discard the transaction edit in progress. Continue?")
  ) {
    return;
  }
  if (!window.confirm(
    "Permanently delete this transaction? This cannot be undone. " +
    "You will need to reimport it or add it manually to replace it.",
  )) {
    return;
  }
  const button = form.querySelector("button");
  const feedback = document.querySelector(".transaction-page-error");
  const data = new FormData(form);
  data.set("confirm", "yes");
  button.disabled = true;
  feedback.hidden = true;
  let deleted = false;
  try {
    const response = await fetch(form.action, {
      method: "POST",
      body: data,
      headers: { "X-Requested-With": "XMLHttpRequest" },
    });
    const result = await response.json();
    if (!response.ok) {
      throw new Error(result.error || "Could not delete this transaction.");
    }
    deleted = true;
    const refreshedResponse = await fetch(window.location.href);
    if (!refreshedResponse.ok) {
      throw new Error("Dashboard refresh failed.");
    }
    const refreshedDocument = new DOMParser().parseFromString(
      await refreshedResponse.text(), "text/html",
    );
    if (!refreshedDocument.querySelector("#transaction-pages")) {
      throw new Error("Dashboard refresh failed.");
    }
    updateClassifiedDashboard(refreshedDocument);
    updateDashboardSections(refreshedDocument, [".period-picker"]);
    document.querySelector("#transaction-page-announcement").textContent =
      "Transaction permanently deleted.";
    document.querySelector("#transactions h2").focus();
  } catch (error) {
    feedback.textContent = deleted
      ? "Transaction deleted, but the dashboard could not refresh. Reload the page."
      : error.message;
    feedback.hidden = false;
    if (!deleted) {
      button.disabled = false;
    }
  }
});

document.addEventListener("submit", async (event) => {
  const form = event.target.closest(".transaction-edit-form");
  if (!form || event.defaultPrevented) {
    return;
  }
  event.preventDefault();
  const row = form.closest("tr");
  const feedback = form.querySelector(".review-error");
  const controls = Array.from(row.querySelectorAll("input, select, button"));
  const data = new FormData(form);
  controls.forEach((control) => { control.disabled = true; });
  feedback.hidden = true;
  let saved = false;
  try {
    const response = await fetch(form.action, {
      method: "POST",
      body: data,
      headers: { "X-Requested-With": "XMLHttpRequest" },
    });
    const result = await response.json();
    if (!response.ok) {
      throw new Error(result.error || "Could not update this transaction.");
    }
    saved = true;
    const refreshedResponse = await fetch(window.location.href);
    if (!refreshedResponse.ok) {
      throw new Error("Dashboard refresh failed.");
    }
    const refreshedDocument = new DOMParser().parseFromString(
      await refreshedResponse.text(), "text/html",
    );
    if (!refreshedDocument.querySelector("#transaction-pages")) {
      throw new Error("Dashboard refresh failed.");
    }
    const rowId = row.previousElementSibling.id;
    updateClassifiedDashboard(refreshedDocument);
    updateDashboardSections(refreshedDocument, [".period-picker"]);
    document.querySelector("#transaction-page-announcement").textContent =
      "Transaction updated.";
    const updatedRow = document.getElementById(rowId);
    if (updatedRow) {
      updatedRow.querySelector(".transaction-edit-open").focus();
    } else {
      document.querySelector("#transactions h2").focus();
    }
  } catch (error) {
    feedback.textContent = saved
      ? "Transaction saved, but the dashboard could not refresh. Reload the page."
      : error.message;
    feedback.hidden = false;
    if (!saved) {
      controls.forEach((control) => { control.disabled = false; });
    }
  }
});

function updateRecoverySection(refreshedDocument) {
  const openIds = Array.from(
    document.querySelectorAll("#data-recovery details[open]"),
    (details) => details.id,
  );
  // DOMParser activates noscript form controls in the refreshed fragment.
  refreshedDocument.querySelectorAll("#data-recovery noscript").forEach((item) => {
    item.remove();
  });
  updateDashboardSections(refreshedDocument, ["#data-recovery"]);
  openIds.forEach((id) => {
    const details = document.getElementById(id);
    if (details) {
      details.open = true;
    }
  });
}

function showDuplicateGroup(dialog, index) {
  const groups = Array.from(dialog.querySelectorAll(".duplicate-group-form"));
  const selected = Math.max(0, Math.min(index, groups.length - 1));
  groups.forEach((group, groupIndex) => {
    group.hidden = groupIndex !== selected;
  });
  dialog.querySelector(".duplicate-group-position").textContent =
    `Group ${selected + 1} of ${groups.length}`;
  dialog.querySelector("[data-duplicate-navigation='-1']").disabled = selected === 0;
  dialog.querySelector("[data-duplicate-navigation='1']").disabled =
    selected === groups.length - 1;
}

document.addEventListener("click", (event) => {
  if (event.target.closest("#open-duplicate-dialog")) {
    document.querySelector("#duplicate-dialog").showModal();
  } else if (event.target.closest("#close-duplicate-dialog")) {
    document.querySelector("#duplicate-dialog").close();
  } else {
    const navigation = event.target.closest("[data-duplicate-navigation]");
    if (navigation) {
      const dialog = navigation.closest("dialog");
      const groups = Array.from(dialog.querySelectorAll(".duplicate-group-form"));
      const current = groups.findIndex((group) => !group.hidden);
      showDuplicateGroup(dialog, current + Number(navigation.dataset.duplicateNavigation));
    }
  }
});

document.addEventListener("submit", async (event) => {
  const form = event.target.closest(".duplicate-group-form");
  if (!form || event.defaultPrevented) {
    return;
  }
  event.preventDefault();
  const data = new FormData(form);
  const removedCount = data.getAll("member_id").length - data.getAll("keep_id").length;
  if (removedCount) {
    if (!window.confirm(`Remove ${removedCount} transaction(s)? You can restore them in settings.`)) {
      return;
    }
    data.set("remove_confirmed", "yes");
  }

  const dialog = form.closest("dialog");
  const feedback = form.querySelector(".review-error");
  const choices = new Map(
    Array.from(dialog.querySelectorAll("input[name='keep_id']")).map(
      (input) => [input.value, input.checked],
    ),
  );
  const groupIndex = Array.from(dialog.querySelectorAll(".duplicate-group-form"))
    .indexOf(form);
  const controls = Array.from(dialog.querySelectorAll(".duplicate-group-form button, .duplicate-group-form input[type='checkbox']"));
  controls.forEach((control) => { control.disabled = true; });
  feedback.hidden = true;
  let saved = false;
  try {
    const response = await fetch(form.action, {
      method: "POST",
      body: data,
      headers: { "X-Requested-With": "XMLHttpRequest" },
    });
    const result = await response.json();
    if (!response.ok) {
      throw new Error(result.error || "Could not review this group.");
    }
    saved = true;
    const refreshedResponse = await fetch(window.location.href);
    if (!refreshedResponse.ok) {
      throw new Error("Dashboard refresh failed.");
    }
    const refreshedDocument = new DOMParser().parseFromString(
      await refreshedResponse.text(), "text/html",
    );
    if (
      !refreshedDocument.querySelector("#duplicate-review-area") ||
      !refreshedDocument.querySelector("#transaction-pages")
    ) {
      throw new Error("Dashboard refresh failed.");
    }
    dialog.close();
    updateDashboardSections(refreshedDocument, [
      "#financial-summary",
      "#monthly-spending",
      "#spending-breakdown",
      "#cumulative-savings",
      "#transactions .section-heading",
      "#duplicate-review-area",
      "#transaction-pages",
    ]);
    updateRecoverySection(refreshedDocument);
    document.querySelector("#duplicate-review-status").textContent =
      "Duplicate group reviewed.";
    const refreshedDialog = document.querySelector("#duplicate-dialog");
    if (refreshedDialog) {
      refreshedDialog.querySelectorAll("input[name='keep_id']").forEach((input) => {
        if (choices.has(input.value)) {
          input.checked = choices.get(input.value);
        }
      });
      showDuplicateGroup(refreshedDialog, groupIndex);
      refreshedDialog.showModal();
    }
  } catch (error) {
    feedback.textContent = saved
      ? "Decision saved, but the dashboard could not refresh. Reload the page."
      : error.message;
    feedback.hidden = false;
    if (!saved) {
      controls.forEach((control) => { control.disabled = false; });
    }
  }
});

document.addEventListener("submit", async (event) => {
  const form = event.target.closest(".recovery-action-form");
  if (!form || event.defaultPrevented) {
    return;
  }
  event.preventDefault();
  const data = new FormData(form);
  const action = data.get("action");
  if (action === "delete") {
    if (!window.confirm("Permanently delete the selected removed transaction(s)? This cannot be undone.")) {
      return;
    }
    data.set("delete_confirmed", "yes");
  }
  const section = form.closest("#data-recovery");
  const feedback = section.querySelector(".recovery-feedback");
  const buttons = Array.from(section.querySelectorAll(".recovery-action-form button"));
  const scrollPosition = window.scrollY;
  buttons.forEach((button) => { button.disabled = true; });
  feedback.hidden = true;
  let saved = false;
  try {
    const response = await fetch(form.getAttribute("action"), {
      method: "POST",
      body: data,
      headers: { "X-Requested-With": "XMLHttpRequest" },
    });
    saved = response.ok;
    if (!(response.headers.get("content-type") || "").includes("application/json")) {
      throw new Error(`Could not update removed transactions (HTTP ${response.status}).`);
    }
    const result = await response.json();
    if (!response.ok) {
      throw new Error(
        result.error || `Could not update removed transactions (HTTP ${response.status}).`,
      );
    }
    if (typeof result.message !== "string") {
      throw new Error("Invalid recovery response.");
    }
    const refreshedResponse = await fetch(window.location.href);
    if (!refreshedResponse.ok) {
      throw new Error("Dashboard refresh failed.");
    }
    const refreshedDocument = new DOMParser().parseFromString(
      await refreshedResponse.text(), "text/html",
    );
    if (
      !refreshedDocument.querySelector("#data-recovery") ||
      !refreshedDocument.querySelector("#transaction-pages")
    ) {
      throw new Error("Dashboard refresh failed.");
    }
    updateDashboardSections(refreshedDocument, [
      "#financial-summary",
      "#monthly-spending",
      "#spending-breakdown",
      "#cumulative-savings",
      "#transactions .section-heading",
      "#duplicate-review-area",
      "#transaction-pages",
    ]);
    updateRecoverySection(refreshedDocument);
    const updatedFeedback = document.querySelector("#data-recovery .recovery-feedback");
    updatedFeedback.textContent = result.message;
    updatedFeedback.hidden = false;
    requestAnimationFrame(() => window.scrollTo(0, scrollPosition));
  } catch (error) {
    const currentFeedback =
      document.querySelector("#data-recovery .recovery-feedback") || feedback;
    currentFeedback.textContent = saved
      ? "Decision saved, but the dashboard could not refresh. Reload the page."
      : error.message;
    currentFeedback.classList.add("error");
    currentFeedback.hidden = false;
    if (!saved) {
      buttons.forEach((button) => { button.disabled = false; });
    }
  }
});

function dashboardError(refreshedDocument, fallback) {
  const message = refreshedDocument.querySelector(
    "#flash-messages .message.error",
  );
  return message ? message.textContent : fallback;
}

function updateBulkReviewControls(section) {
  const checkboxes = Array.from(section.querySelectorAll(".ambiguous-select"));
  const selected = checkboxes.filter((checkbox) => checkbox.checked);
  const selectAll = section.querySelector("#select-all-ambiguous");
  const count = section.querySelector("#bulk-review-count");

  count.textContent = `${selected.length} selected`;
  selectAll.checked = checkboxes.length > 0 && selected.length === checkboxes.length;
  selectAll.indeterminate = selected.length > 0 && selected.length < checkboxes.length;
  section
    .querySelectorAll("[data-bulk-action]")
    .forEach((button) => {
      button.disabled = selected.length === 0;
    });
}

function showBulkReviewFeedback(section, message, isError = false) {
  const feedback = section.querySelector("#bulk-review-feedback");
  feedback.textContent = message;
  feedback.classList.toggle("error", isError);
  feedback.hidden = false;
}

function updateBulkFieldHighlight(field) {
  const missing = !field.value;
  field.classList.toggle("bulk-review-missing", missing);
  if (missing) {
    field.setAttribute("aria-invalid", "true");
  } else {
    field.removeAttribute("aria-invalid");
  }
  return missing;
}

function highlightMissingReviewFields(row) {
  return Array.from(row.querySelectorAll(".classify-form select")).filter(
    updateBulkFieldHighlight,
  );
}

function focusReviewField(field) {
  field.focus();
  field.scrollIntoView({
    behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches
      ? "auto"
      : "smooth",
    block: "center",
  });
}

function clearBulkFieldHighlights(row) {
  row
    .querySelectorAll(".classify-form select.bulk-review-missing")
    .forEach((field) => {
      field.classList.remove("bulk-review-missing");
      field.removeAttribute("aria-invalid");
    });
}

async function submitBulkAmbiguousReview(button) {
  const section = button.closest("#ambiguous-review");
  const action = button.dataset.bulkAction;
  const selectedRows = Array.from(
    section.querySelectorAll(".ambiguous-select:checked"),
  ).map((checkbox) => checkbox.closest("tr"));
  let rowsToResolve = selectedRows;
  let incompleteCount = 0;
  let decisions = selectedRows.map((row) => ({
    id: row.querySelector(".ambiguous-select").value,
  }));

  if (action === "classify") {
    const missingFields = selectedRows.flatMap(highlightMissingReviewFields);
    decisions = selectedRows.map((row) => {
      const categoryField = row.querySelector(
        ".classify-form [name='category']",
      );
      const priorityField = row.querySelector(
        ".classify-form [name='priority']",
      );
      return {
        id: row.querySelector(".ambiguous-select").value,
        category: categoryField.value,
        priority: priorityField.value,
      };
    });
    const readyDecisions = decisions.filter(
      (decision) => decision.category && decision.priority,
    );
    incompleteCount = decisions.length - readyDecisions.length;
    if (missingFields.length) {
      focusReviewField(missingFields[0]);
    }
    if (readyDecisions.length === 0) {
      showBulkReviewFeedback(
        section,
        "Choose a category and priority for at least one selected row.",
        true,
      );
      return;
    }
    decisions = readyDecisions;
    const readyIds = new Set(readyDecisions.map((decision) => decision.id));
    rowsToResolve = selectedRows.filter((row) =>
      readyIds.has(row.querySelector(".ambiguous-select").value),
    );
  }

  const scrollPosition = window.scrollY;
  const toolbarButtons = Array.from(
    section.querySelectorAll("[data-bulk-action]"),
  );
  const selectAll = section.querySelector("#select-all-ambiguous");
  const disabledStates = [
    ...toolbarButtons.map((control) => [control, control.disabled]),
    [selectAll, selectAll.disabled],
    ...rowsToResolve.flatMap((row) =>
      Array.from(row.querySelectorAll("button, input, select")).map(
        (control) => [control, control.disabled],
      ),
    ),
  ];
  disabledStates.forEach(([control]) => {
    control.disabled = true;
  });

  try {
    const response = await fetch(button.dataset.endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action, decisions }),
    });
    const result = await response.json();
    if (!response.ok) {
      throw new Error(result.error || "Could not review selected transactions.");
    }

    const resolvedIds = new Set(result.resolved_ids);
    const resolvedRows = rowsToResolve.filter((row) =>
      resolvedIds.has(row.querySelector(".ambiguous-select").value),
    );
    if (resolvedRows.length !== rowsToResolve.length) {
      throw new Error("Some selected transactions were not updated.");
    }

    let refreshError = null;
    if (action === "classify") {
      try {
        const dashboardResponse = await fetch(window.location.href);
        if (!dashboardResponse.ok) {
          throw new Error("Dashboard refresh failed.");
        }
        const refreshedDocument = new DOMParser().parseFromString(
          await dashboardResponse.text(),
          "text/html",
        );
        updateClassifiedDashboard(refreshedDocument);
      } catch (error) {
        refreshError = error;
      }
    }

    const pendingBadge = section.querySelector(".section-heading .badge");
    const pendingCount = Number.parseInt(pendingBadge.textContent, 10);
    const remainingCount = Math.max(0, pendingCount - resolvedRows.length);
    pendingBadge.textContent = `${remainingCount} pending`;

    const actionLabel = action === "ignore" ? "ignored" : "accepted";
    let message = `${resolvedRows.length} selected transaction(s) ${actionLabel}.`;
    if (incompleteCount) {
      message += ` ${incompleteCount} row(s) remain pending; choose both category and priority to accept them.`;
    }
    if (refreshError) {
      message += " Reload the page to refresh dashboard totals.";
    }
    showBulkReviewFeedback(section, message, Boolean(refreshError));

    const completionMessage =
      action === "ignore"
        ? "Ambiguous transaction marked ignored."
        : "Ambiguous transaction classified and added.";
    await Promise.all(
      resolvedRows.map((row) =>
        collapseRow(row, completionMessage, scrollPosition),
      ),
    );
    disabledStates.forEach(([control, wasDisabled]) => {
      control.disabled = wasDisabled;
    });
    if (remainingCount === 0) {
      section.remove();
    } else {
      updateBulkReviewControls(section);
    }
  } catch (error) {
    showBulkReviewFeedback(section, error.message, true);
    disabledStates.forEach(([control, wasDisabled]) => {
      control.disabled = wasDisabled;
    });
  }
}

const ambiguousReviewSection = document.querySelector("#ambiguous-review");
if (ambiguousReviewSection) {
  updateBulkReviewControls(ambiguousReviewSection);
}

document.addEventListener("change", (event) => {
  if (event.target.id === "show-empty-categories") {
    const showEmpty = event.target.checked;
    document
      .querySelectorAll(
        "#spending-breakdown [data-empty-category='true']",
      )
      .forEach((category) => {
        category.hidden = !showEmpty;
      });
    return;
  }

  const section = event.target.closest("#ambiguous-review");
  if (!section) {
    return;
  }
  if (event.target.id === "select-all-ambiguous") {
    section.querySelectorAll(".ambiguous-select").forEach((checkbox) => {
      checkbox.checked = event.target.checked;
      if (!event.target.checked) {
        clearBulkFieldHighlights(checkbox.closest("tr"));
      }
    });
  }
  if (event.target.matches(".classify-form select")) {
    updateBulkFieldHighlight(event.target);
    const form = event.target.closest(".classify-form");
    const missingFields = Array.from(
      form.querySelectorAll("select"),
    ).filter((field) => !field.value);
    if (missingFields.length === 0) {
      const feedback = form.querySelector(".review-error");
      feedback.hidden = true;
      feedback.textContent = "";
    }
  }
  if (event.target.matches(".ambiguous-select") && !event.target.checked) {
    clearBulkFieldHighlights(event.target.closest("tr"));
  }
  if (
    event.target.id === "select-all-ambiguous" ||
    event.target.matches(".ambiguous-select")
  ) {
    updateBulkReviewControls(section);
  }
});

document.addEventListener("click", async (event) => {
  const classifyButton = event.target.closest(
    "form.classify-form button[type='submit'], button[type='submit'][form^='classify-form-']",
  );
  if (classifyButton) {
    const form = classifyButton.form;
    const missingFields = highlightMissingReviewFields(
      classifyButton.closest("tr"),
    );
    const feedback = form.querySelector(".review-error");
    if (missingFields.length) {
      event.preventDefault();
      feedback.textContent =
        "Choose both a category and priority before adding this transaction.";
      feedback.hidden = false;
      focusReviewField(missingFields[0]);
      return;
    }
    feedback.hidden = true;
    feedback.textContent = "";
    return;
  }

  const button = event.target.closest("[data-bulk-action]");
  if (!button) {
    return;
  }
  await submitBulkAmbiguousReview(button);
});

document.addEventListener("submit", async (event) => {
  const form = event.target.closest(
    "form.ignore-form, form.classify-form",
  );
  if (!form || event.defaultPrevented) {
    return;
  }

  event.preventDefault();
  const isIgnore = form.classList.contains("ignore-form");
  const button =
    event.submitter || form.querySelector('button[type="submit"]');
  const feedback = form.querySelector(".review-error");
  const scrollPosition = window.scrollY;
  const completionMessage = isIgnore
    ? "Ambiguous transaction marked ignored."
    : "Ambiguous transaction classified and added.";
  button.disabled = true;
  if (feedback) {
    feedback.hidden = true;
  }

  try {
    const response = await fetch(form.getAttribute("action"), {
      method: "POST",
      body: new FormData(form),
      headers: { "X-Requested-With": "XMLHttpRequest" },
    });

    if (isIgnore) {
      const result = await response.json();
      if (!response.ok) {
        throw new Error(result.error || "Could not update this transaction.");
      }
      await finishReviewRow(form, completionMessage, scrollPosition);
      return;
    }

    if (!response.ok) {
      throw new Error("Could not update this transaction.");
    }

    const refreshedDocument = new DOMParser().parseFromString(
      await response.text(),
      "text/html",
    );
    const rowId = form.closest("tr").id;
    if (refreshedDocument.getElementById(rowId)) {
      throw new Error(
        dashboardError(
          refreshedDocument,
          "Could not update this transaction.",
        ),
      );
    }

    const rowRemoval = finishReviewRow(form, completionMessage, scrollPosition);
    updateClassifiedDashboard(refreshedDocument);
    await rowRemoval;
  } catch (error) {
    if (feedback) {
      feedback.textContent = error.message;
      feedback.hidden = false;
    } else {
      throw error;
    }
    button.disabled = false;
  }
});
