(() => {
    "use strict";

    document.querySelectorAll("[data-battle-stats]").forEach((group) => {
        const label = group.querySelector("[data-battle-stat-label]");
        const values = group.querySelectorAll(".battle-stat-value");

        group.addEventListener("click", (event) => {
            if (!event.target.closest(".battle-stat-value")) {
                return;
            }

            const showBase = group.dataset.battleStatMode === "adjusted";
            group.dataset.battleStatMode = showBase ? "base" : "adjusted";
            label.textContent = showBase ? "基礎値" : "補正込み";
            values.forEach((value) => value.setAttribute("aria-pressed", String(showBase)));
        });
    });
})();
