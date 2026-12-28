function delay(milliseconds) {
  return new Promise((resolve) => setTimeout(resolve, milliseconds));
}

async function finishReviewRow(form, message, scrollPosition) {
  const row = form.closest("tr");
  const reviewSection = form.closest("#ambiguous-review");
  const pendingBadge = reviewSection.querySelector(".section-heading .badge");
  const pendingCount = Number.parseInt(pendingBadge.textContent, 10) - 1;

  const statusCell = document.createElement("td");
  statusCell.className = "review-completion-cell";
  statusCell.colSpan = row.cells.length;
  const statusMessage = document.createElement("span");
  statusMessage.className = "review-completion-message";
  statusMessage.setAttribute("role", "status");
  statusMessage.setAttribute("aria-live", "polite");
  statusMessage.textContent = message;
  statusCell.append(statusMessage);
  row.replaceChildren(statusCell);

  pendingBadge.textContent = `${Math.max(0, pendingCount)} pending`;

  const reducedMotion = window.matchMedia(
    "(prefers-reduced-motion: reduce)",
  ).matches;
  await delay(reducedMotion ? 0 : 900);
  row.classList.add("review-row-collapsing");
  await delay(reducedMotion ? 0 : 600);

  row.remove();
  if (pendingCount === 0) {
    reviewSection.remove();
  }
  requestAnimationFrame(() => window.scrollTo(0, scrollPosition));
}

function updateClassifiedDashboard(refreshedDocument) {
  const selectors = [
    "#financial-summary",
    "#monthly-spending",
    "#spending-breakdown",
    "#cumulative-savings",
    "#transactions",
    "#flash-messages",
  ];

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

document.addEventListener("submit", async (event) => {
  const form = event.target.closest("form.ignore-form, form.classify-form");
  if (!form) {
    return;
  }

  event.preventDefault();
  const isIgnore = form.classList.contains("ignore-form");
  const button = form.querySelector('button[type="submit"]');
  const feedback = form.querySelector(".review-error");
  const scrollPosition = window.scrollY;
  const completionMessage = isIgnore
    ? "Ambiguous transaction marked ignored."
    : "Ambiguous transaction classified and added.";
  button.disabled = true;
  feedback.hidden = true;

  try {
    const response = await fetch(form.getAttribute("action"), {
      method: "POST",
      body: new FormData(form),
      headers: { "X-Requested-With": "XMLHttpRequest" },
    });

    if (isIgnore) {
      const result = await response.json();
      if (!response.ok) {
        throw new Error(result.error || "Could not ignore this transaction.");
      }
      await finishReviewRow(form, completionMessage, scrollPosition);
      return;
    }

    if (!response.ok) {
      throw new Error("Could not add this transaction.");
    }

    const refreshedDocument = new DOMParser().parseFromString(
      await response.text(),
      "text/html",
    );
    const rowId = form.closest("tr").id;
    if (refreshedDocument.getElementById(rowId)) {
      const message = refreshedDocument.querySelector(
        "#flash-messages .message.error",
      );
      throw new Error(
        message
          ? message.textContent
          : "Could not add this transaction.",
      );
    }

    const rowRemoval = finishReviewRow(form, completionMessage, scrollPosition);
    updateClassifiedDashboard(refreshedDocument);
    await rowRemoval;
  } catch (error) {
    feedback.textContent = error.message;
    feedback.hidden = false;
    button.disabled = false;
  }
});
