document.addEventListener("DOMContentLoaded", () => {

    const queue = [];
    const seen = new Set();

    let displaying = false;

    const area = document.createElement("div");

    area.id = "achievement-notification-area";
    area.setAttribute("aria-live", "polite");

    document.body.appendChild(area);

    function adjustPosition() {

        const margin = window.innerWidth <= 600 ? 12 : 20;

        const marketArea = document.getElementById(
            "market-notification-area"
        );

        let top = margin;

        if (marketArea && marketArea.children.length) {

            top = Math.max(
                top,
                marketArea.getBoundingClientRect().bottom + 12
            );
        }

        area.style.top = `${top}px`;
    }

    function createElement(tag, className, text) {

        const element = document.createElement(tag);

        element.className = className;

        if (text !== undefined) {
            element.textContent = text;
        }

        return element;
    }

    function showNext() {

        if (displaying || queue.length === 0) {
            return;
        }

        displaying = true;

        const achievement = queue.shift();

        const toast = createElement(
            "div",
            "achievement-toast"
        );

        toast.dataset.rank = achievement.rank;

        const icon = createElement(
            "div",
            "achievement-toast-icon",
            "🏆"
        );

        const content = createElement(
            "div",
            "achievement-toast-content"
        );

        content.append(
            createElement(
                "span",
                "achievement-toast-heading",
                "ACHIEVEMENT UNLOCKED"
            ),
            createElement(
                "strong",
                "achievement-toast-title",
                achievement.name
            ),
            createElement(
                "p",
                "achievement-toast-subtitle",
                "新しい称号を獲得しました！"
            )
        );

        const rank = createElement(
            "span",
            "achievement-toast-rank",
            achievement.rank
        );

        const close = createElement(
            "button",
            "achievement-toast-close",
            "×"
        );

        close.type = "button";

        close.setAttribute(
            "aria-label",
            "実績通知を閉じる"
        );

        const progress = createElement(
            "div",
            "achievement-toast-progress"
        );

        let timer;

        function dismiss() {

            clearTimeout(timer);

            toast.remove();

            displaying = false;

            showNext();
        }

        close.addEventListener("click", dismiss);

        toast.append(
            icon,
            content,
            rank,
            close,
            progress
        );

        adjustPosition();

        area.appendChild(toast);

        // 表示された通知の受信確認
        if (typeof achievement.onShown === "function") {
            achievement.onShown();
        }

        timer = setTimeout(dismiss, 5000);
    }

    function enqueue(achievement) {

        if (!achievement || !achievement.name) {
            return;
        }

        const key = achievement.notification_id
            ? "notification:" + achievement.notification_id
            : achievement.rank + ":" + achievement.name;

        if (seen.has(key)) {
            return false;
        }

        seen.add(key);

        queue.push(achievement);

        showNext();
    }

    // Djangoメッセージから実績通知を取得
    document.querySelectorAll(
        "[data-achievement-notification]"
    ).forEach(element => {

        const message = element.textContent.trim();

        const match = message.match(
            /実績獲得！\s*【([FEDCBAS])】\s*(.+)/
        );

        if (match) {

            enqueue({
                rank: match[1],
                name: match[2]
            });

            element.remove();
        }
    });

    // 釣りなどのJSON通信からも利用可能にする
    window.QhymiaAchievementNotifications = {
        enqueue
    };

    // フリマ通知との重なりを防止
    const observer = new MutationObserver(adjustPosition);

    observer.observe(document.body, {
        childList: true,
        subtree: true
    });

    window.addEventListener("resize", adjustPosition);

    adjustPosition();
});
