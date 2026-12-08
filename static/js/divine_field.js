document.addEventListener("DOMContentLoaded", () => {
    const app = document.querySelector("#divine-field-app");
    const initialElement = document.querySelector("#divine-field-initial-state");

    if (!app || !initialElement) return;

    let state = JSON.parse(initialElement.textContent);
    let selectedCardUid = null;
    let selectedDefense = new Set();
    let requestInProgress = false;
    let autoAdvanceTimer = null;
    let lastGuardianSkillEventId = null;
    let guardianSkillTimer = null;

    const csrfToken = app.querySelector("[name=csrfmiddlewaretoken]")?.value;

    const elements = {
        playerHp: document.querySelector("#df-player-hp"),
        playerMp: document.querySelector("#df-player-mp"),
        cpuHp: document.querySelector("#df-cpu-hp"),
        cpuMp: document.querySelector("#df-cpu-mp"),
        cpuHand: document.querySelector("#df-cpu-hand"),
        turnNumber: document.querySelector("#df-turn-number"),
        playerGuardian: document.querySelector("#df-player-guardian"),
        cpuGuardian: document.querySelector("#df-cpu-guardian"),
        hand: document.querySelector("#df-hand"),
        log: document.querySelector("#df-log"),
        status: document.querySelector("#df-status-message"),
        guardianSkillEffect: document.querySelector("#df-guardian-skill-effect"),
guardianSkillSide: document.querySelector("#df-guardian-skill-side"),
guardianSkillName: document.querySelector("#df-guardian-skill-name"),
guardianSkillGuardian: document.querySelector("#df-guardian-skill-guardian"),
        useCard: document.querySelector("#df-use-card"),
        pray: document.querySelector("#df-pray"),
        defensePanel: document.querySelector("#df-defense-panel"),
        attackPower: document.querySelector("#df-attack-power"),
        defend: document.querySelector("#df-defend"),
        takeHit: document.querySelector("#df-take-hit"),
        result: document.querySelector("#df-result"),
        advance: document.querySelector("#df-advance"),
        actionCard: document.querySelector("#df-action-card"),
        actionSide: document.querySelector("#df-action-side"),
        actionCardName: document.querySelector("#df-action-card-name"),
        actionCardDescription: document.querySelector("#df-action-card-description"),
        actionCardStats: document.querySelector("#df-action-card-stats"),
        reset: document.querySelector("#df-reset"),
    };

    function setupGuardianToggle(element) {
    if (!element) return;

    element.addEventListener("click", () => {
        const details = element.querySelector(
            ".df-guardian-details"
        );

        if (!details) return;

        details.hidden = !details.hidden;

        element.classList.toggle(
            "is-open",
            !details.hidden
        );
    });
}

setupGuardianToggle(
    elements.playerGuardian
);

setupGuardianToggle(
    elements.cpuGuardian
);

    async function post(url, body = {}) {
        if (requestInProgress) return null;
        requestInProgress = true;
        render();

        try {
            const response = await fetch(url, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-CSRFToken": csrfToken,
                },
                body: JSON.stringify(body),
            });

            const data = await response.json();

            if (!response.ok) {
                alert(data.error || "処理に失敗しました。");
                return null;
            }

            return data;
        } catch (error) {
            console.error(error);
            alert("通信に失敗しました。ページを再読み込みしてください。");
            return null;
        } finally {
            requestInProgress = false;
            render();
        }
    }

    function setText(element, value) {
        if (element) element.textContent = value ?? "";
    }
function renderGuardian(element, guardian) {
    if (!element) return;

    const title = element.querySelector(".df-guardian-title");
    const attribute = element.querySelector(".df-guardian-attribute");
    const details = element.querySelector(".df-guardian-details");
    const passiveName = element.querySelector(".df-guardian-passive-name");
    const passiveDescription = element.querySelector(
        ".df-guardian-passive-description"
    );
    const skillList = element.querySelector(
        ".df-guardian-skill-list"
    );

    if (!guardian) {
        setText(title, "守護神なし");
        setText(attribute, "-");

        if (details) {
            details.hidden = true;
        }

        element.dataset.attribute = "none";
        return;
    }

    setText(
        title,
        guardian.name
    );

    setText(
        attribute,
        guardian.attribute?.toUpperCase() || "NEUTRAL"
    );

   if (
    details
    && !element.classList.contains("is-open")
) {
    details.hidden = true;
}

    setText(
        passiveName,
        guardian.passive?.name || "-"
    );

    setText(
        passiveDescription,
        guardian.passive?.description || ""
    );

    if (skillList) {
        skillList.replaceChildren();

        (guardian.personal_skills || []).forEach((skill) => {
            const item = document.createElement("div");
            item.className = "df-guardian-skill-item";

            const name = document.createElement("strong");
            name.textContent = skill.name;

            const description = document.createElement("p");
            description.textContent = skill.description || "";

            item.append(
                name,
                description
            );

            skillList.append(item);
        });
    }

    element.dataset.attribute =
        guardian.attribute || "neutral";
}

function renderGuardianSkillEffect() {
    const event = state.guardian_skill_event;

    if (
        !event
        || event.id === lastGuardianSkillEventId
    ) {
        return;
    }

    lastGuardianSkillEventId = event.id;

    const effect = elements.guardianSkillEffect;

    if (!effect) return;

    clearTimeout(
        guardianSkillTimer
    );

    effect.hidden = false;

    effect.dataset.attribute =
        event.attribute || "neutral";

    effect.dataset.side =
        event.side || "player";

        effect.dataset.guardianId =
    event.guardian_id || "";

    setText(
        elements.guardianSkillSide,
        event.side === "player"
            ? "PLAYER GUARDIAN"
            : "ENEMY GUARDIAN"
    );

    setText(
        elements.guardianSkillName,
        event.skill_name
    );

    setText(
        elements.guardianSkillGuardian,
        event.guardian_name
    );

    effect.classList.remove(
        "is-active"
    );

    void effect.offsetWidth;

    effect.classList.add(
        "is-active"
    );

    guardianSkillTimer = setTimeout(
        () => {
            effect.classList.remove(
                "is-active"
            );

            effect.hidden = true;
        },
        1800
    );
}
    function renderResources() {
    setText(elements.playerHp, state.player_hp);
    setText(elements.playerMp, state.player_mp);
    setText(elements.cpuHp, state.cpu_hp);
    setText(elements.cpuMp, state.cpu_mp);
    setText(elements.cpuHand, state.cpu_hand_count);
    setText(elements.turnNumber, state.turn_number);

    renderGuardian(
        elements.playerGuardian,
        state.player_guardian
    );

    renderGuardian(
        elements.cpuGuardian,
        state.cpu_guardian
    );
}

    function renderHand() {
        if (!elements.hand) return;

        elements.hand.replaceChildren();

        (state.hand || []).forEach((card) => {
            const button = document.createElement("button");
            button.type = "button";
            button.className = "df-card";

            if (card.blocked_by_black_eclipse) {
    button.classList.add("black-eclipse");
}

            if (selectedCardUid === card.uid) {
                button.classList.add("selected");
            }

            if (selectedDefense.has(card.uid)) {
                button.classList.add("selected-defense");
            }

            const canSelectForTurn =
                state.phase === "player_turn" && card.usable;
            const canSelectForDefense =
                state.phase === "player_defense" && card.defendable;

            if (!canSelectForTurn && !canSelectForDefense) {
                button.classList.add("disabled");
            }

            const rarity = document.createElement("span");
            rarity.className = "df-card-rarity";
            rarity.textContent = card.rarity || "CARD";

            const name = document.createElement("strong");
            name.textContent = card.name || "カード";

            const stats = document.createElement("div");
            stats.className = "df-card-stats";

            [
                card.attack ? `攻 ${card.attack}` : "",
                card.defense ? `守 ${card.defense}` : "",
                card.mp_cost ? `MP ${card.mp_cost}` : "",
            ].filter(Boolean).forEach((label) => {
                const stat = document.createElement("span");
                stat.textContent = label;
                stats.appendChild(stat);
            });

            const description = document.createElement("p");
            description.textContent = card.description || "";

            button.append(rarity, name, stats, description);

            button.addEventListener("click", () => {
                if (requestInProgress) return;

                if (canSelectForTurn) {
                    selectedCardUid =
                        selectedCardUid === card.uid ? null : card.uid;
                    render();
                    return;
                }

                if (canSelectForDefense) {
                    if (selectedDefense.has(card.uid)) {
                        selectedDefense.delete(card.uid);
                    } else {
                        selectedDefense.add(card.uid);
                    }
                    render();
                }
            });
if (card.blocked_by_black_eclipse) {
    const eclipseLabel =
        document.createElement("span");

    eclipseLabel.className =
        "df-black-eclipse-label";

    eclipseLabel.textContent =
        "黒蝕・使用不能";

    button.append(eclipseLabel);
}
            elements.hand.appendChild(button);
        });
    }

    function renderActionCard() {
        const action = state.last_action;

        const showActionCard =
            action &&
            ["player_action", "cpu_action", "player_defense", "turn_result"]
                .includes(state.phase);

        elements.actionCard.hidden = !showActionCard;

        if (!showActionCard) return;

        const card = action.card || {};
        const sideName = action.side === "cpu" ? "CPUが使用" : "あなたが使用";

        setText(elements.actionSide, sideName);
        setText(elements.actionCardName, card.name || "行動");
        setText(elements.actionCardDescription, card.description || action.message || "");

        elements.actionCardStats.replaceChildren();

        [
            card.attack ? `攻撃 ${card.attack}` : "",
            card.defense ? `防御 ${card.defense}` : "",
            card.mp_cost ? `MP ${card.mp_cost}` : "",
        ].filter(Boolean).forEach((label) => {
            const span = document.createElement("span");
            span.textContent = label;
            elements.actionCardStats.appendChild(span);
        });
    }

    function renderLog() {
        if (!elements.log) return;

        elements.log.replaceChildren();

        [...(state.log || [])].reverse().forEach((line, index) => {
            const item = document.createElement("p");
            item.textContent = line;
            if (index === 0) item.classList.add("latest");
            elements.log.appendChild(item);
        });
    }

    function renderPhase() {
        const phase = state.phase;

        const messages = {
            player_turn: "あなたのターンです。カードを選んでください。",
            cpu_turn: "CPUの行動を待っています。",
            player_action: "あなたがカードを使用しました。",
            cpu_defense: "CPUが防御を考えています。",
            cpu_action: "CPUがカードを使用しました。",
            player_defense: "防御カードを選ぶか、そのまま受けてください。",
            turn_result: "このターンの行動が終わりました。",
            finished: "対戦終了",
        };

        setText(elements.status, messages[phase] || "戦闘中");

        elements.useCard.disabled =
            requestInProgress ||
            phase !== "player_turn" ||
            !selectedCardUid;

        elements.pray.disabled =
            requestInProgress ||
            phase !== "player_turn";

        elements.defensePanel.hidden = phase !== "player_defense";

        if (state.pending_attack) {
            setText(elements.attackPower, state.pending_attack.damage);
        }

                // プレイヤーの防御判断以外は、少し間を置いて自動進行
        const autoAdvancePhases = [
            "cpu_turn",
            "player_action",
            "cpu_defense",
            "cpu_action",
            "turn_result",
        ];

        if (autoAdvanceTimer) {
            clearTimeout(autoAdvanceTimer);
            autoAdvanceTimer = null;
        }

        elements.advance.hidden = true;

        if (
            autoAdvancePhases.includes(phase) &&
            !requestInProgress
        ) {
            const expectedPhase = phase;
            const expectedTurn = state.turn_number;

            // 行動カードや戦闘ログを読めるよう、進行ごとに間を置く
            const delay = phase === "cpu_turn" ? 1200 : 1000;

            autoAdvanceTimer = setTimeout(() => {
                autoAdvanceTimer = null;

                if (
                    requestInProgress ||
                    state.phase !== expectedPhase ||
                    state.turn_number !== expectedTurn
                ) {
                    return;
                }

                applyResponse(
                    post(app.dataset.advanceUrl, {
                        phase: expectedPhase,
                        turn_number: expectedTurn,
                    })
                );
            }, delay);
        }

        elements.result.hidden = phase !== "finished";

        if (phase === "finished") {
            const labels = {
                player: "WIN / 勝利",
                cpu: "LOSE / 敗北",
            };
            setText(elements.result, labels[state.winner] || "DRAW / 引き分け");
        }

        elements.defend.disabled = requestInProgress;
        elements.takeHit.disabled = requestInProgress;
    }

    function render() {
        renderResources();
        renderGuardianSkillEffect();
        renderHand();
        renderActionCard();
        renderLog();
        renderPhase();
    }

    async function applyResponse(promise) {
        const data = await promise;
        if (!data) return;

        selectedCardUid = null;
        selectedDefense.clear();
        state = data.state;
        render();
    }

    elements.useCard.addEventListener("click", () => {
        if (!selectedCardUid) return;

        applyResponse(post(app.dataset.cardUrl, {
            card_uid: selectedCardUid,
        }));
    });

    elements.pray.addEventListener("click", () => {
        applyResponse(post(app.dataset.prayUrl));
    });

    elements.defend.addEventListener("click", () => {
        applyResponse(post(app.dataset.defendUrl, {
            card_uids: [...selectedDefense],
        }));
    });

    elements.takeHit.addEventListener("click", () => {
        applyResponse(post(app.dataset.defendUrl, {
            card_uids: [],
        }));
    });


    elements.reset.addEventListener("click", () => {
        if (!confirm("対戦を最初からやり直しますか？")) return;
        applyResponse(post(app.dataset.resetUrl));
    });

    render();
});