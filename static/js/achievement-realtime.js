document.addEventListener("DOMContentLoaded", () => {

    const protocol =
        location.protocol === "https:" ? "wss:" : "ws:";

    const websocketUrl =
        `${protocol}//${location.host}/ws/achievement-notifications/`;

    let socket = null;
    let reconnectTimer = null;
    let reconnectAttempts = 0;
    let stopped = false;

    const displayed = new Set();
    const queued = new Set();

    function acknowledge(notificationId) {

        if (
            socket &&
            socket.readyState === WebSocket.OPEN
        ) {
            socket.send(JSON.stringify({
                type: "ack",
                notification_id: notificationId
            }));
        }
    }

    function handleNotification(notification) {

        const id = notification.notification_id;

        if (!Number.isSafeInteger(id) || id <= 0) {
            return;
        }

        // 表示済みの場合は受信確認だけ再送
        if (displayed.has(id)) {
            acknowledge(id);
            return;
        }

        // 表示待ちの通知は追加しない
        if (queued.has(id)) {
            return;
        }

        const manager =
            window.QhymiaAchievementNotifications;

        if (!manager) {
            return;
        }

        queued.add(id);

        manager.enqueue({
            notification_id: id,
            rank: notification.rank,
            name: notification.name,

            onShown: () => {

                queued.delete(id);
                displayed.add(id);

                acknowledge(id);
            }
        });
    }

    function connect() {

        if (stopped) {
            return;
        }

        socket = new WebSocket(websocketUrl);

        socket.onopen = () => {

            reconnectAttempts = 0;

            console.log("実績通知WebSocket接続成功");
        };

        socket.onmessage = event => {

            let data;

            try {
                data = JSON.parse(event.data);
            } catch (error) {
                console.error(
                    "実績通知の解析に失敗",
                    error
                );
                return;
            }

            if (
                data.type === "achievement_notifications" &&
                Array.isArray(data.notifications)
            ) {
                data.notifications.forEach(
                    handleNotification
                );
            }
        };

        socket.onclose = event => {

            if (
                stopped ||
                event.code === 4401 ||
                event.code === 4403
            ) {
                return;
            }

            const delay = Math.min(
                1000 * 2 ** reconnectAttempts,
                30000
            );

            reconnectAttempts++;

            reconnectTimer = setTimeout(
                connect,
                delay
            );
        };
    }

    window.addEventListener("pagehide", () => {

        stopped = true;

        clearTimeout(reconnectTimer);

        if (socket) {
            socket.close();
        }
    });

    window.addEventListener("pageshow", event => {

        if (event.persisted && stopped) {
            stopped = false;
            reconnectAttempts = 0;
            connect();
        }
    });

    connect();
});
