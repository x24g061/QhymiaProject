document.addEventListener(
    "DOMContentLoaded",
    () => {

        const app =
            document.querySelector(
                "#direct-chat-app"
            );

        if (!app) {
            return;
        }


        const targetUserId =
            app.dataset.targetUserId;


        const messages =
            document.querySelector(
                "#direct-chat-messages"
            );


        const input =
            document.querySelector(
                "#direct-chat-input"
            );


        const sendButton =
            document.querySelector(
                "#direct-chat-send"
            );


        const favoriteButton =
            document.querySelector(
                "#direct-chat-favorite"
            );


        const errorBox =
            document.querySelector(
                "#direct-chat-error"
            );


        const emptyMessage =
            document.querySelector(
                "#direct-chat-empty"
            );


        /*
         * ========================================
         * 最新メッセージへスクロール
         * ========================================
         */

        function scrollToBottom() {

            if (!messages) {
                return;
            }

            messages.scrollTop =
                messages.scrollHeight;

        }


        scrollToBottom();


        /*
         * ========================================
         * エラー表示
         * ========================================
         */

        function showError(
            message
        ) {

            if (!errorBox) {
                return;
            }

            errorBox.textContent =
                message;

            errorBox.hidden =
                false;


            window.setTimeout(
                () => {

                    errorBox.hidden =
                        true;

                },
                3000
            );

        }


        /*
         * ========================================
         * WebSocket
         * ========================================
         */

        const protocol =
            window.location.protocol ===
            "https:"
                ? "wss"
                : "ws";


        const socket =
            new WebSocket(
                `${protocol}://${window.location.host}/ws/direct/${targetUserId}/`
            );


        /*
         * ========================================
         * WebSocket接続
         * ========================================
         */

        socket.addEventListener(
            "open",
            () => {

                console.log(
                    "個人チャット接続"
                );

            }
        );


        /*
         * ========================================
         * メッセージ受信
         * ========================================
         */

        socket.addEventListener(
            "message",
            event => {

                const data =
                    JSON.parse(
                        event.data
                    );


                if (
                    data.type ===
                    "error"
                ) {

                    showError(
                        data.error
                    );

                    return;

                }


                if (
                    data.type !==
                    "direct_message"
                ) {

                    return;

                }


                appendMessage(
                    data.message
                );

            }
        );


        /*
         * ========================================
         * 接続エラー
         * ========================================
         */

        socket.addEventListener(
            "error",
            () => {

                showError(
                    "チャット接続でエラーが発生しました。"
                );

            }
        );


        /*
         * ========================================
         * メッセージ表示
         * ========================================
         */

        function appendMessage(
            message
        ) {

            if (!messages) {
                return;
            }


            if (emptyMessage) {

                emptyMessage.remove();

            }


            const ownMessage =
                Number(
                    message.sender_id
                ) !==
                Number(
                    targetUserId
                );


            const row =
                document.createElement(
                    "div"
                );


            row.className =
                ownMessage
                    ? "direct-message-row own"
                    : "direct-message-row other";


            const content =
                document.createElement(
                    "div"
                );


            content.className =
                "direct-message-content";


            const bubble =
                document.createElement(
                    "div"
                );


            bubble.className =
                "direct-message-bubble";


            bubble.textContent =
                message.message;


            const time =
                document.createElement(
                    "time"
                );


            time.className =
                "direct-message-time";


            time.textContent =
                message.created_at;


            content.appendChild(
                bubble
            );


            content.appendChild(
                time
            );


            row.appendChild(
                content
            );


            messages.appendChild(
                row
            );


            scrollToBottom();

        }


        /*
         * ========================================
         * メッセージ送信
         * ========================================
         */

        function sendMessage() {

            if (!input) {
                return;
            }


            const message =
                input.value.trim();


            if (!message) {

                showError(
                    "メッセージを入力してください。"
                );

                return;

            }


            if (
                socket.readyState !==
                WebSocket.OPEN
            ) {

                showError(
                    "チャットに接続されていません。"
                );

                return;

            }


            socket.send(
                JSON.stringify(
                    {
                        message:
                            message,
                    }
                )
            );


            input.value =
                "";


            input.style.height =
                "auto";


            input.focus();

        }


        if (sendButton) {

            sendButton.addEventListener(
                "click",
                sendMessage
            );

        }


        /*
         * Enterで送信
         * Shift + Enterで改行
         */

        if (input) {

            input.addEventListener(
                "keydown",
                event => {

                    if (
                        event.key === "Enter"
                        &&
                        !event.shiftKey
                    ) {

                        event.preventDefault();

                        sendMessage();

                    }

                }
            );


            /*
             * textarea自動伸縮
             */

            input.addEventListener(
                "input",
                () => {

                    input.style.height =
                        "auto";


                    input.style.height =
                        `${Math.min(
                            input.scrollHeight,
                            130
                        )}px`;

                }
            );

        }


        /*
         * ========================================
         * CSRF
         * ========================================
         */

        function getCookie(
            name
        ) {

            const cookies =
                document.cookie
                    .split(";");


            for (
                const cookie
                of cookies
            ) {

                const trimmed =
                    cookie.trim();


                if (
                    trimmed.startsWith(
                        `${name}=`
                    )
                ) {

                    return decodeURIComponent(
                        trimmed.substring(
                            name.length + 1
                        )
                    );

                }

            }


            return "";

        }


        /*
         * ========================================
         * お気に入り
         * ========================================
         */

        if (favoriteButton) {

            favoriteButton.addEventListener(
                "click",
                async () => {

                    const url =
                        favoriteButton
                            .dataset
                            .url;


                    try {

                        const response =
                            await fetch(
                                url,
                                {
                                    method:
                                        "POST",

                                    headers: {
                                        "X-CSRFToken":
                                            getCookie(
                                                "csrftoken"
                                            ),
                                    },
                                }
                            );


                        const data =
                            await response.json();


                        if (!response.ok) {

                            showError(
                                data.error ||
                                "お気に入りの変更に失敗しました。"
                            );

                            return;

                        }


                        const icon =
                            favoriteButton
                                .querySelector(
                                    ".favorite-icon"
                                );


                        if (
                            data.is_favorite
                        ) {

                            favoriteButton
                                .classList
                                .add(
                                    "active"
                                );

                            if (icon) {
                                icon.textContent =
                                    "★";
                            }

                        }

                        else {

                            favoriteButton
                                .classList
                                .remove(
                                    "active"
                                );

                            if (icon) {
                                icon.textContent =
                                    "☆";
                            }

                        }

                    }

                    catch (error) {

                        console.error(
                            error
                        );

                        showError(
                            "お気に入りの変更に失敗しました。"
                        );

                    }

                }
            );

        }

    }
);