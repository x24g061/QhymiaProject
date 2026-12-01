document.addEventListener("DOMContentLoaded", () => {

    const app = document.getElementById(
        "support-chat-app"
    );

    if (!app) return;

    const targetUserId =
        app.dataset.targetUserId;

    const currentRole =
        app.dataset.currentRole;

    const messages =
        document.getElementById(
            "support-chat-messages"
        );

    const input =
        document.getElementById(
            "support-chat-input"
        );

    const sendButton =
        document.getElementById(
            "support-chat-send"
        );

    const error =
        document.getElementById(
            "support-chat-error"
        );

    const protocol =
        window.location.protocol === "https:"
            ? "wss"
            : "ws";

    const socket = new WebSocket(
        `${protocol}://${window.location.host}/ws/support/${targetUserId}/`
    );

    function scrollBottom() {
        messages.scrollTop =
            messages.scrollHeight;
    }

    function addMessage(data) {

        const empty =
            document.getElementById(
                "support-chat-empty"
            );

        if (empty) {
            empty.remove();
        }

        const wrapper =
            document.createElement("div");

        wrapper.classList.add(
            "support-message"
        );

        const isOwn =
            data.sender_type === currentRole;

        wrapper.classList.add(
            isOwn
                ? "support-message-own"
                : "support-message-other"
        );

        const name =
            document.createElement("div");

        name.className =
            "support-message-name";

        name.textContent =
            data.sender_name;

        const body =
            document.createElement("div");

        body.className =
            "support-message-body";

        body.textContent =
            data.message;

        const time =
            document.createElement("div");

        time.className =
            "support-message-time";

        time.textContent =
            data.created_at;

        wrapper.append(
            name,
            body,
            time
        );

        messages.appendChild(
            wrapper
        );

        scrollBottom();
    }

    socket.onmessage = event => {

        const data =
            JSON.parse(event.data);

        if (
            data.type ===
            "support_message"
        ) {
            addMessage(
                data.message
            );
        }

        if (
            data.type ===
            "error"
        ) {
            error.textContent =
                data.error || "";
        }
    };

    socket.onclose = () => {
        error.textContent =
            "チャット接続が切断されました。";
    };

    function sendMessage() {

        const message =
            input.value.trim();

        if (!message) {
            return;
        }

        if (
            socket.readyState !==
            WebSocket.OPEN
        ) {
            error.textContent =
                "チャットに接続できていません。";
            return;
        }

        socket.send(
            JSON.stringify({
                message: message,
            })
        );

        input.value = "";
        error.textContent = "";
    }

    sendButton.addEventListener(
        "click",
        sendMessage
    );

    input.addEventListener(
        "keydown",
        event => {

            if (
                event.key === "Enter"
                && !event.shiftKey
            ) {
                event.preventDefault();
                sendMessage();
            }
        }
    );

    scrollBottom();
});