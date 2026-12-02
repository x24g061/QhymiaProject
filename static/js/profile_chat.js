document.addEventListener(
    "DOMContentLoaded",
    () => {

        const favoriteButton =
            document.querySelector(
                "#profile-chat-favorite"
            );


        const errorBox =
            document.querySelector(
                "#profile-chat-error"
            );


        if (!favoriteButton) {
            return;
        }


        function getCookie(
            name
        ) {

            const cookies =
                document.cookie.split(
                    ";"
                );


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


            setTimeout(
                () => {

                    errorBox.hidden =
                        true;

                },
                3000
            );

        }


        favoriteButton.addEventListener(
            "click",
            async () => {

                try {

                    const response =
                        await fetch(
                            favoriteButton
                                .dataset
                                .url,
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
                                ".profile-chat-favorite-icon"
                            );


                    const text =
                        favoriteButton
                            .querySelector(
                                ".profile-chat-favorite-text"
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

                        if (text) {
                            text.textContent =
                                "お気に入り済み";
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

                        if (text) {
                            text.textContent =
                                "お気に入り";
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
);