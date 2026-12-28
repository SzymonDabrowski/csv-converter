document.addEventListener("submit", async (event) => {
  const form = event.target.closest("form.ignore-form");
  if (!form) {
    return;
  }

  event.preventDefault();
  const button = form.querySelector('button[type="submit"]');
  const feedback = form.querySelector(".review-error");
  button.disabled = true;
  feedback.hidden = true;

  try {
    const response = await fetch(form.getAttribute("action"), {
      method: "POST",
      body: new FormData(form),
      headers: { "X-Requested-With": "XMLHttpRequest" },
    });
    const result = await response.json();
    if (!response.ok) {
      throw new Error(result.error || "Could not ignore this transaction.");
    }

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
  } catch (error) {
    feedback.textContent = error.message;
    feedback.hidden = false;
    button.disabled = false;
  }
});
