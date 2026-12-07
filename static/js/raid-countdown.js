(() => {
    const elements = document.querySelectorAll(
        "[data-raid-deadline]"
    );

    if (!elements.length) return;

    function updateCountdown() {
        let expired = false;

        elements.forEach(element => {
            const deadline = Date.parse(
                element.dataset.raidDeadline
            );

            if (!Number.isFinite(deadline)) {
                element.textContent = "取得不可";
                return;
            }

            const seconds = Math.max(
                0,
                Math.ceil((deadline - Date.now()) / 1000)
            );

            const hours = Math.floor(seconds / 3600);
            const minutes = Math.floor(seconds % 3600 / 60);
            const remainder = seconds % 60;

            const pad = value =>
                String(value).padStart(2, "0");

            element.textContent =
                `${pad(hours)}:${pad(minutes)}:${pad(remainder)}`;

            element.classList.toggle(
                "raid-deadline-warning",
                seconds <= 3600
            );

            if (seconds === 0) {
                element.textContent = "制限時間終了";
                expired = true;
            }
        });

        if (expired) {
            const button = document.getElementById(
                "raid-challenge-button"
            );

            if (button) {
                button.disabled = true;
                button.textContent = "討伐期限終了";
            }
        }
    }

    updateCountdown();
    setInterval(updateCountdown, 1000);

    const form = document.getElementById(
        "raid-challenge-form"
    );

    if (form) {
        form.addEventListener("submit", event => {
            const expired = Array.from(elements).some(
                element =>
                    Date.now() >= Date.parse(
                        element.dataset.raidDeadline
                    )
            );

            if (expired) {
                event.preventDefault();
                updateCountdown();
            }
        });
    }
})();
