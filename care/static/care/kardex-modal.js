document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("[data-kardex-open]").forEach((button) => {
    button.addEventListener("click", () => {
      const modal = document.getElementById(button.dataset.kardexOpen);
      if (modal && typeof modal.showModal === "function") {
        modal.showModal();
      }
    });
  });

  document.querySelectorAll(".kardex-modal").forEach((modal) => {
    modal.querySelectorAll("[data-kardex-close]").forEach((button) => {
      button.addEventListener("click", () => modal.close());
    });

    modal.addEventListener("click", (event) => {
      if (event.target === modal) {
        modal.close();
      }
    });
  });
});
