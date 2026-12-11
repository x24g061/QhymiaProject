document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll("[data-chat-tabs]").forEach(function (container) {
        const tabs = Array.from(container.querySelectorAll("[data-chat-tab]"));
        const panels = Array.from(container.querySelectorAll("[data-chat-panel]"));

        function activate(tab) {
            const name = tab.dataset.chatTab;
            if (!panels.some(function (panel) {
                return panel.dataset.chatPanel === name;
            })) {
                return;
            }

            tabs.forEach(function (item) {
                const selected = item === tab;
                item.setAttribute("aria-selected", String(selected));
                item.classList.toggle("is-active", selected);
                item.tabIndex = selected ? 0 : -1;
            });
            panels.forEach(function (panel) {
                panel.hidden = panel.dataset.chatPanel !== name;
            });
        }

        tabs.forEach(function (tab, index) {
            tab.addEventListener("click", function () {
                activate(tab);
            });
            tab.addEventListener("keydown", function (event) {
                let next;
                if (event.key === "ArrowRight") {
                    next = (index + 1) % tabs.length;
                } else if (event.key === "ArrowLeft") {
                    next = (index + tabs.length - 1) % tabs.length;
                } else if (event.key === "Home") {
                    next = 0;
                } else if (event.key === "End") {
                    next = tabs.length - 1;
                } else {
                    return;
                }
                event.preventDefault();
                activate(tabs[next]);
                tabs[next].focus();
            });
        });

        const initial = tabs.find(function (tab) {
            return tab.dataset.chatTab === "open";
        });
        if (initial) {
            activate(initial);
        }
    });
});
