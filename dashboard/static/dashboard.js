function removeReviewRow(form, scrollPosition) {
  const row = form.closest("tr");
  const reviewSection = form.closest("#ambiguous-review");
  row.remove();

  const pendingBadge = reviewSection.querySelector(".section-heading .badge");
  const pendingCount = Number.parseInt(pendingBadge.textContent, 10) - 1;
  if (pendingCount === 0) {
    reviewSection.remove();
  } else {
    pendingBadge.textContent = `${pendingCount} pending`;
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
      removeReviewRow(form, scrollPosition);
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

    removeReviewRow(form, scrollPosition);
    updateClassifiedDashboard(refreshedDocument);
  } catch (error) {
    feedback.textContent = error.message;
    feedback.hidden = false;
    button.disabled = false;
  }
});
