function delay(milliseconds) {
  return new Promise((resolve) => setTimeout(resolve, milliseconds));
}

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

function showKeptDuplicate(form) {
  const reviewCell = form.closest(".transaction-review");
  const status = document.createElement("span");
  status.className = "duplicate-kept-message";
  status.setAttribute("role", "status");
  status.setAttribute("aria-live", "polite");
  status.textContent = "Possible duplicate kept as a separate transaction.";
  reviewCell.replaceChildren(status);

  window.setTimeout(() => {
    if (!reviewCell.isConnected) {
      return;
    }
    const marker = document.createElement("span");
    marker.className = "subtle";
    marker.textContent = "—";
    reviewCell.replaceChildren(marker);
  }, 1800);
}

function updateDashboardSections(refreshedDocument, selectors) {
  selectors.forEach((selector) => {
    const currentSection = document.querySelector(selector);
    const refreshedSection = refreshedDocument.querySelector(selector);
    if (currentSection && refreshedSection) {
      currentSection.replaceWith(refreshedSection);
    } else if (currentSection) {
      currentSection.remove();
    } else if (selector === "#flash-messages" && refreshedSection) {
      document.querySelector(".page-heading").after(refreshedSection);
    }
  });
}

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

function dashboardError(refreshedDocument, fallback) {
  const message = refreshedDocument.querySelector(
    "#flash-messages .message.error",
  );
  return message ? message.textContent : fallback;
}

document.addEventListener("submit", async (event) => {
  const form = event.target.closest(
    "form.ignore-form, form.classify-form, form.duplicate-review-form",
  );
  if (!form || event.defaultPrevented) {
    return;
  }

  event.preventDefault();
  const isIgnore = form.classList.contains("ignore-form");
  const isClassify = form.classList.contains("classify-form");
  const isDuplicateReview = form.classList.contains("duplicate-review-form");
  const action = new FormData(form).get("action");
  const button = form.querySelector('button[type="submit"]');
  const feedback = form.querySelector(".review-error");
  const scrollPosition = window.scrollY;
  const completionMessage = isIgnore
    ? "Ambiguous transaction marked ignored."
    : isClassify
      ? "Ambiguous transaction classified and added."
      : action === "keep"
        ? "Possible duplicate kept as a separate transaction."
        : "Possible duplicate transaction removed.";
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

    if (isIgnore || (isDuplicateReview && action === "keep")) {
      const result = await response.json();
      if (!response.ok) {
        throw new Error(result.error || "Could not update this transaction.");
      }
      if (isIgnore) {
        await finishReviewRow(form, completionMessage, scrollPosition);
      } else {
        showKeptDuplicate(form);
      }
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

    if (isClassify) {
      const rowRemoval = finishReviewRow(form, completionMessage, scrollPosition);
      updateClassifiedDashboard(refreshedDocument);
      await rowRemoval;
      return;
    }

    const rowRemoval = collapseRow(
      form.closest("tr"),
      completionMessage,
      scrollPosition,
    );
    updateDashboardSections(refreshedDocument, [
      "#financial-summary",
      "#monthly-spending",
      "#spending-breakdown",
      "#cumulative-savings",
      "#flash-messages",
    ]);
    await rowRemoval;
    updateDashboardSections(refreshedDocument, ["#transactions"]);
    requestAnimationFrame(() => window.scrollTo(0, scrollPosition));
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
