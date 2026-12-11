document.addEventListener("DOMContentLoaded", function () {

    const form = document.getElementById("raid-challenge-form");
    const button = document.getElementById("raid-challenge-button");
    const counter = document.getElementById("raid-buff-count");

    if (!form || !button || !counter) {
        return;
    }

    const buffs = Array.from(
        form.querySelectorAll('input[name="buffs"]')
    );

    const initialCooldown = Number(button.dataset.cooldown) || 0;

    const cooldownEnd = Date.now() + initialCooldown * 1000;

    let submitting = false;

    function remainingCooldown() {
        return Math.max(
            0,
            Math.ceil((cooldownEnd - Date.now()) / 1000)
        );
    }

    function isRaidExpired() {
        return Array.from(
            document.querySelectorAll("[data-raid-deadline]")
        ).some(element => {
            const deadline = Date.parse(
                element.dataset.raidDeadline
            );

            return Number.isFinite(deadline)
                && Date.now() >= deadline;
        });
    }

    function usedSlots() {
        return buffs.reduce((sum, buff) =>
            sum + (buff.checked ? Number(buff.dataset.slots) : 0), 0);
    }

    function updateState() {

        const count = usedSlots();

        const remaining = remainingCooldown();

        counter.textContent = `${count} / 3`;

        buffs.forEach(buff => {
            buff.disabled = !buff.checked && count + Number(buff.dataset.slots) > 3;
        });

        button.disabled = (
            isRaidExpired() ||
            submitting ||
            count !== 3 ||
            remaining > 0
        );

        if (isRaidExpired()) {

            button.textContent = "討伐期限終了";

        } else if (submitting) {

            button.textContent = "戦闘中...";

        } else if (remaining > 0) {

            button.textContent =
                `再挑戦まで ${remaining}秒`;

        } else if (count !== 3) {

            button.textContent =
                `バフをあと${Math.max(0, 3 - count)}種類選択`;

        } else {

            button.textContent =
                "アケロディアに挑戦する";

        }
    }

    buffs.forEach(buff => {
        buff.addEventListener("change", updateState);
    });

    form.addEventListener("submit", function (event) {

        const count = usedSlots();

        if (
            isRaidExpired() ||
            submitting ||
            count !== 3 ||
            remainingCooldown() > 0
        ) {
            event.preventDefault();
            return;
        }

        submitting = true;

        updateState();
    });

    window.addEventListener("pageshow", function () {
        submitting = false;
        updateState();
    });

    updateState();

    setInterval(updateState, 250);

});
