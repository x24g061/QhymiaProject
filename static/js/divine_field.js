document.addEventListener("DOMContentLoaded", () => {
    const app = document.querySelector("#divine-field-app");
    const initialElement = document.querySelector("#divine-field-initial-state");

    if (!app || !initialElement) return;

    let state = JSON.parse(initialElement.textContent);

let selectedCardUid = null;

// 将来の「＋ダメージ」カードを複数選択するため
let selectedAttackModifiers = new Set();

let selectedDefense = new Set();
let selectedTargetId = null;
    let requestInProgress = false;
    let autoAdvanceTimer = null;
    let lastGuardianSkillEventId = null;
    let guardianSkillTimer = null;

    const csrfToken = app.querySelector("[name=csrfmiddlewaretoken]")?.value;

    const elements = {
        playerHp: document.querySelector("#df-player-hp"),
        playerMp: document.querySelector("#df-player-mp"),
        combatStatus:
    document.querySelector(".df-combat-status"),
    cpuName:
    document.querySelector("#df-cpu-name"),
        cpuHp: document.querySelector("#df-cpu-hp"),
        cpuMp: document.querySelector("#df-cpu-mp"),
        cpuHand: document.querySelector("#df-cpu-hand"),
        turnNumber: document.querySelector("#df-turn-number"),
        playerGuardian: document.querySelector("#df-player-guardian"),
        cpuGuardian: document.querySelector("#df-cpu-guardian"),
        hand: document.querySelector("#df-hand"),
        log: document.querySelector("#df-log"),
        status: document.querySelector("#df-status-message"),
        selectedCard: document.querySelector("#df-selected-card"),
        selectedCardContent: document.querySelector("#df-selected-card-content"),
        selectedCardIcon: document.querySelector("#df-selected-card-icon"),
        selectedCardName: document.querySelector("#df-selected-card-name"),
        selectedCardDescription: document.querySelector("#df-selected-card-description"),
        selectedCardType: document.querySelector("#df-selected-card-type"),
        selectedCardAttribute: document.querySelector("#df-selected-card-attribute"),
        selectedCardCost: document.querySelector("#df-selected-card-cost"),
        guardianSkillEffect: document.querySelector("#df-guardian-skill-effect"),
        guardianSkillSide: document.querySelector("#df-guardian-skill-side"),
        guardianSkillName: document.querySelector("#df-guardian-skill-name"),
        guardianSkillGuardian: document.querySelector("#df-guardian-skill-guardian"),
        selectedDefenseList:
    document.querySelector("#df-selected-defense-list"),
selectedAttackList:
    document.querySelector("#df-selected-attack-list"),

selectedAttackTotal:
    document.querySelector("#df-selected-attack-total"),

selectedAttackValue:
    document.querySelector("#df-selected-attack-value"),
selectedDefenseTotal:
    document.querySelector("#df-selected-defense-total"),

selectedDefenseValue:
    document.querySelector("#df-selected-defense-value"),

        pray: document.querySelector("#df-pray"),
        defensePanel: document.querySelector("#df-defense-panel"),
        attackPower: document.querySelector("#df-attack-power"),
        result: document.querySelector("#df-result"),
        advance: document.querySelector("#df-advance"),
        actionCard: document.querySelector("#df-action-card"),
        actionSide: document.querySelector("#df-action-side"),
        actionCardName: document.querySelector("#df-action-card-name"),
        actionCardDescription: document.querySelector("#df-action-card-description"),
        actionCardStats: document.querySelector("#df-action-card-stats"),
        reset: document.querySelector("#df-reset"),
        playerStatusEffects:
    document.querySelector(
        "#df-player-status-effects"
    ),

cpuStatusEffects:
    document.querySelector(
        "#df-cpu-status-effects"
    ),
    };
// =========================================================
// ターゲット選択UI作成
// =========================================================

function setupTargetUi() {

    if (!elements.combatStatus) {
        return;
    }


    let selector =
        document.querySelector(
            "#df-target-selector"
        );


    /*
     * HTMLに存在しなければ
     * JSで自動生成
     */
    if (!selector) {

        selector =
            document.createElement("section");

        selector.id =
            "df-target-selector";

        selector.className =
            "df-target-selector";


        const heading =
            document.createElement("div");

        heading.className =
            "df-target-heading";


        const label =
            document.createElement("span");

        label.textContent =
            "TARGET";


        const current =
            document.createElement("strong");

        current.append(
            "現在の対象："
        );


        const currentName =
            document.createElement("span");

        currentName.id =
            "df-current-target-name";

        currentName.textContent =
            "-";


        current.append(
            currentName
        );


        heading.append(
            label,
            current
        );


        const list =
            document.createElement("div");

        list.id =
            "df-target-list";

        list.className =
            "df-target-list";


        selector.append(
            heading,
            list
        );


        /*
         * CPUステータスより上に表示
         */
        elements.combatStatus.prepend(
            selector
        );
    }


    /*
     * 作成したDOMをelementsに登録
     */
    elements.targetSelector =
        selector;

    elements.targetList =
        selector.querySelector(
            "#df-target-list"
        );

    elements.currentTargetName =
        selector.querySelector(
            "#df-current-target-name"
        );
}


setupTargetUi();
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

            render();

return data;
        } catch (error) {
            console.error(error);
            alert("通信に失敗しました。ページを再読み込みしてください。");
            return null;
        } finally {
    requestInProgress = false;
}
    }

    function setText(element, value) {
        if (element) element.textContent = value ?? "";
    }
    function ensureTargetSelection() {

    const opponents =
        state.opponents || [];

    const aliveOpponents =
        opponents.filter(
            (opponent) =>
                opponent.alive !== false
        );

    /*
     * 初期ターゲットは自分
     */
    if (selectedTargetId === null) {
        selectedTargetId = "player";
        return;
    }

    /*
     * 自分を選択中ならそのまま維持
     */
    if (selectedTargetId === "player") {
        return;
    }

    /*
     * 選択中のCPUがまだ生きているか
     */
    const targetExists =
        aliveOpponents.some(
            (opponent) =>
                opponent.id === selectedTargetId
        );

    /*
     * 選択中のCPUが倒されたら自分へ戻す
     */
    if (!targetExists) {
        selectedTargetId = "player";
    }
}

// =========================================================
// ターゲット表示
// =========================================================

function renderTargets() {

    if (
        !elements.targetSelector ||
        !elements.targetList
    ) {
        return;
    }

    const opponents =
        state.opponents || [];

    /*
     * 自分 + CPUをTARGET候補にする
     */
    const targets = [
        {
            id: "player",
            name: "自分",
            hp: state.player_hp,
            mp: state.player_mp,
            alive: state.player_hp > 0,
        },
        ...opponents,
    ];

    /*
     * 一旦中身を消す
     */
    elements.targetList.replaceChildren();

    /*
     * 選択状態を保証
     */
    ensureTargetSelection();

    elements.targetSelector.hidden =
        false;

    /*
     * TARGET一覧を作成
     */
    targets.forEach(
        (target) => {

            const button =
                document.createElement(
                    "button"
                );

            button.type =
                "button";

            button.className =
                "df-target-item";

            /*
             * 自分自身
             */
            if (
                target.id === "player"
            ) {
                button.classList.add(
                    "is-player"
                );
            }

            /*
             * 倒された対象
             */
            if (
                target.alive === false
            ) {

                button.classList.add(
                    "is-defeated"
                );

                button.disabled =
                    true;
            }

            /*
             * 現在選択中
             */
            if (
                target.id ===
                selectedTargetId
            ) {

                button.classList.add(
                    "is-selected"
                );
            }

            /*
             * 名前
             */
            const name =
                document.createElement(
                    "strong"
                );

            name.textContent =
                target.name ||
                "TARGET";

            /*
             * ステータス
             */
            const stats =
                document.createElement(
                    "div"
                );

            stats.className =
                "df-target-stats";

            const hp =
                document.createElement(
                    "span"
                );

            hp.textContent =
                `HP ${target.hp ?? 0}`;

            const mp =
                document.createElement(
                    "span"
                );

            mp.textContent =
                `MP ${target.mp ?? 0}`;

            stats.append(
                hp,
                mp
            );

            button.append(
                name,
                stats
            );

            /*
             * TARGET選択
             */
            button.addEventListener(
                "click",
                () => {

                    if (
                        requestInProgress ||
                        target.alive === false
                    ) {
                        return;
                    }

                    selectedTargetId =
                        target.id;

                    render();
                }
            );

            elements.targetList.appendChild(
                button
            );
        }
    );

    /*
     * 現在の対象名
     */
    const currentTarget =
        targets.find(
            (target) =>
                target.id ===
                selectedTargetId
        );

    setText(
        elements.currentTargetName,
        currentTarget?.name || "-"
    );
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

    function renderStatusEffects(
    element,
    effects
) {
    if (!element) return;

    element.replaceChildren();

    const items = [];


    if (effects?.poison_turns > 0) {
        items.push({
            label:
                `毒 ${effects.poison_turns}T`,
            type: "negative",
        });
    }


    if (effects?.attack_down > 0) {
        items.push({
            label:
                `攻撃低下 -${effects.attack_down}`,
            type: "negative",
        });
    }


    if (effects?.black_eclipse > 0) {
        items.push({
            label:
                `黒蝕 ${effects.black_eclipse}T`,
            type: "negative",
        });
    }


    if (effects?.regeneration_turns > 0) {
        items.push({
            label:
                `再生 ${effects.regeneration_turns}T`,
            type: "positive",
        });
    }


    if (effects?.damage_reduction > 0) {
        items.push({
            label:
                `岩壁 -${effects.damage_reduction}`,
            type: "positive",
        });
    }


    if (effects?.iron_wall) {
        items.push({
            label: "鉄壁",
            type: "positive",
        });
    }


    if (effects?.damage_nullify) {
        items.push({
            label: "天護",
            type: "positive",
        });
    }


    if (effects?.counter_damage > 0) {
        items.push({
            label:
                `反撃 ${effects.counter_damage}`,
            type: "positive",
        });
    }


    items.forEach((effect) => {

        const badge =
            document.createElement("span");

        badge.className =
            `df-status-effect ${effect.type}`;

        badge.textContent =
            effect.label;

        element.appendChild(
            badge
        );
    });


    element.hidden =
        items.length === 0;
}
    function renderResources() {
        setText(elements.playerHp, state.player_hp);
        setText(elements.playerMp, state.player_mp);
        const opponents =
    state.opponents || [];

const selectedOpponent =
    opponents.find(
        (opponent) =>
            opponent.id === selectedTargetId
    )
    || opponents.find(
        (opponent) =>
            opponent.alive
    )
    || opponents[0];

setText(
    elements.cpuName,
    selectedOpponent?.name || "CPU"
);

setText(
    elements.cpuHp,
    selectedOpponent?.hp ?? 0
);

setText(
    elements.cpuMp,
    selectedOpponent?.mp ?? 0
);

setText(
    elements.cpuHand,
    selectedOpponent?.hand_count ?? 0
);
        setText(elements.turnNumber, state.turn_number);

        renderGuardian(
            elements.playerGuardian,
            state.player_guardian
        );

        renderStatusEffects(
    elements.playerStatusEffects,
    state.player_status_effects
);

renderStatusEffects(
    elements.cpuStatusEffects,
    selectedOpponent?.status_effects || {}
);

        renderGuardian(
    elements.cpuGuardian,
    selectedOpponent?.guardian || null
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

            if (
    selectedCardUid === card.uid ||
    selectedAttackModifiers.has(card.uid)
) {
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

    /*
     * 将来追加する
     * 「＋ダメージカード」判定
     */
    const isAttackModifier =
        card.is_attack_modifier === true ||
        card.card_type === "attack_modifier" ||
        Number(card.attack_bonus || 0) > 0;


    /*
     * ＋ダメージカード
     * 複数選択可能
     */
    if (isAttackModifier) {

        if (selectedAttackModifiers.has(card.uid)) {
            selectedAttackModifiers.delete(card.uid);
        } else {
            selectedAttackModifiers.add(card.uid);
        }

        render();
        return;
    }


    /*
     * 通常カード
     * 今まで通り1枚
     */
    if (selectedCardUid === card.uid) {

        selectedCardUid = null;

        // 主攻撃を解除したら補助も解除
        selectedAttackModifiers.clear();

    } else {

        selectedCardUid = card.uid;
    }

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

    function renderSelectedCard() {
    if (!elements.selectedCard) return;

    const empty =
        elements.selectedCard.querySelector(
            ".df-selected-card-empty"
        );

    const hand = state.hand || [];

    const isDefensePhase =
        state.phase === "player_defense";


    /*
     * =====================================================
     * 防御フェーズ
     * =====================================================
     */
    if (isDefensePhase) {

        const selectedCards =
            hand.filter(
                (card) =>
                    selectedDefense.has(card.uid)
            );


        /*
         * 通常カード表示は隠す
         */
        if (elements.selectedCardContent) {
            elements.selectedCardContent.hidden = true;
        }


        /*
         * 防御カード一覧初期化
         */
        if (elements.selectedDefenseList) {
            elements.selectedDefenseList.replaceChildren();
        }


        /*
         * 防御カード未選択
         */
        if (selectedCards.length === 0) {

            if (empty) {
                empty.hidden = false;
                empty.textContent =
                    "防御カードを使わず、そのまま受ける";
            }

            if (elements.selectedDefenseList) {
                elements.selectedDefenseList.hidden = true;
            }

            if (elements.selectedDefenseTotal) {
                elements.selectedDefenseTotal.hidden = true;
            }

            if (elements.selectedAttackList) {
    elements.selectedAttackList.hidden = true;
    elements.selectedAttackList.replaceChildren();
}

if (elements.selectedAttackTotal) {
    elements.selectedAttackTotal.hidden = true;
}

setText(
    elements.selectedAttackValue,
    "0"
);

            setText(
                elements.selectedDefenseValue,
                "0"
            );

            elements.selectedCard.dataset.attribute =
                "neutral";

            return;
        }


        /*
         * 防御カード選択済み
         */

        if (empty) {
            empty.hidden = true;
        }

        if (elements.selectedDefenseList) {
            elements.selectedDefenseList.hidden = false;
        }

        let totalDefense = 0;


        selectedCards.forEach((card) => {

            totalDefense +=
                Number(card.defense || 0);


            const item =
                document.createElement("div");

            item.className =
                "df-selected-defense-item";


            const name =
                document.createElement("strong");

            name.textContent =
                card.name || "防御カード";


            const value =
                document.createElement("span");

            value.textContent =
                `防御 ${card.defense || 0}`;


            item.append(
                name,
                value
            );


            elements.selectedDefenseList?.appendChild(
                item
            );
        });


        /*
         * 合計防御値
         */
        if (elements.selectedDefenseTotal) {
            elements.selectedDefenseTotal.hidden = false;
        }

        setText(
            elements.selectedDefenseValue,
            totalDefense
        );


        elements.selectedCard.dataset.attribute =
            "defense";

        return;
    }


    /*
     * =====================================================
     * 通常フェーズ
     * =====================================================
     */

    if (elements.selectedDefenseList) {
        elements.selectedDefenseList.hidden = true;
        elements.selectedDefenseList.replaceChildren();
    }

    if (elements.selectedDefenseTotal) {
        elements.selectedDefenseTotal.hidden = true;
    }

/*
 * 攻撃カード一覧を初期化
 */
if (elements.selectedAttackList) {
    elements.selectedAttackList.replaceChildren();
}

if (elements.selectedAttackTotal) {
    elements.selectedAttackTotal.hidden = true;
}


/*
 * 選択中の主カード
 */
const mainCard =
    hand.find(
        (item) =>
            item.uid === selectedCardUid
    );


/*
 * 選択中の＋ダメージカード
 */
const modifierCards =
    hand.filter(
        (item) =>
            selectedAttackModifiers.has(item.uid)
    );


/*
 * 主カードが攻撃カードなら
 * 攻撃一覧表示を使う
 */
if (
    mainCard &&
    Number(mainCard.attack || 0) > 0
) {

    if (empty) {
        empty.hidden = true;
    }

    if (elements.selectedCardContent) {
        elements.selectedCardContent.hidden = true;
    }

    if (elements.selectedAttackList) {
        elements.selectedAttackList.hidden = false;
    }


    const attackCards = [
        mainCard,
        ...modifierCards,
    ];

    let totalAttack = 0;


    attackCards.forEach((attackCard) => {

        const attack =
            Number(attackCard.attack || 0);

        const bonus =
            Number(attackCard.attack_bonus || 0);

        const value =
            attack + bonus;

        totalAttack += value;


        const item =
            document.createElement("div");

        item.className =
            "df-selected-attack-item";


        const name =
            document.createElement("strong");

        name.textContent =
            attackCard.name || "攻撃カード";


        const stat =
            document.createElement("span");


        if (bonus > 0 && attack === 0) {

            stat.textContent =
                `＋${bonus}`;

        } else {

            stat.textContent =
                `攻撃 ${value}`;
        }


        item.append(
            name,
            stat
        );


        elements.selectedAttackList?.appendChild(
            item
        );
    });


    if (elements.selectedAttackTotal) {
        elements.selectedAttackTotal.hidden = false;
    }

    setText(
        elements.selectedAttackValue,
        totalAttack
    );


    elements.selectedCard.dataset.attribute =
        mainCard.attribute ||
        mainCard.element ||
        "neutral";

    return;
}
    const card = mainCard;


    /*
     * カード未選択
     */
    if (!card) {

        if (empty) {
            empty.hidden = false;
            empty.textContent =
                "手札からカードを選択";
        }

        if (elements.selectedCardContent) {
            elements.selectedCardContent.hidden = true;
        }

        setText(
            elements.selectedCardIcon,
            ""
        );

        setText(
            elements.selectedCardName,
            ""
        );

        setText(
            elements.selectedCardDescription,
            ""
        );

        setText(
            elements.selectedCardType,
            ""
        );

        setText(
            elements.selectedCardAttribute,
            ""
        );

        setText(
            elements.selectedCardCost,
            ""
        );

        elements.selectedCard.dataset.attribute =
            "neutral";

        return;
    }


    /*
     * 通常カード表示
     */

    if (empty) {
        empty.hidden = true;
    }

    if (elements.selectedCardContent) {
        elements.selectedCardContent.hidden = false;
    }


    let icon = "◆";

    if (card.attack) {
        icon = "⚔";
    } else if (card.defense) {
        icon = "⬢";
    } else if (
        card.heal ||
        card.hp_restore ||
        card.mp_restore
    ) {
        icon = "✦";
    }


    setText(
        elements.selectedCardIcon,
        icon
    );

    setText(
        elements.selectedCardName,
        card.name || "カード"
    );

    setText(
        elements.selectedCardDescription,
        card.description || ""
    );


    const type =
        card.type ||
        card.card_type ||
        card.rarity ||
        "CARD";

    setText(
        elements.selectedCardType,
        String(type).toUpperCase()
    );


    const attribute =
        card.attribute ||
        card.element ||
        "";

    setText(
        elements.selectedCardAttribute,
        attribute
            ? String(attribute).toUpperCase()
            : "NEUTRAL"
    );


    setText(
        elements.selectedCardCost,
        card.mp_cost
            ? `MP ${card.mp_cost}`
            : "MP 0"
    );


    elements.selectedCard.dataset.attribute =
        attribute || "neutral";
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
            player_defense:
    "防御カードを選択し、左のカード欄をクリックしてください。何も選ばずクリックするとそのまま攻撃を受けます。",
            turn_result: "このターンの行動が終わりました。",
            finished: "対戦終了",
        };

        setText(elements.status, messages[phase] || "戦闘中");

        const canUseSelectedCard =
    !requestInProgress &&
    (
        (
            phase === "player_turn" &&
            Boolean(selectedCardUid)
        )
        ||
        phase === "player_defense"
    );

if (elements.selectedCard) {
    elements.selectedCard.classList.toggle(
        "is-usable",
        canUseSelectedCard
    );

    elements.selectedCard.setAttribute(
        "aria-disabled",
        canUseSelectedCard ? "false" : "true"
    );
}


const hasUsableAttackCard =
    (state.hand || []).some(
        (card) =>
            Number(card.attack || 0) > 0 &&
            card.usable
    );

elements.pray.disabled =
    requestInProgress ||
    phase !== "player_turn" ||
    hasUsableAttackCard;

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

    }

    function render() {

    ensureTargetSelection();

    renderResources();

    renderTargets();

    renderGuardianSkillEffect();

    renderHand();

    renderSelectedCard();

    renderActionCard();

    renderLog();

    renderPhase();
}

    async function applyResponse(promise) {
        const data = await promise;
        if (!data) return;

        selectedCardUid = null;

selectedAttackModifiers.clear();

selectedDefense.clear();

state = data.state;
        render();
    }

    function useSelectedCard() {
    if (requestInProgress) return;


    /*
     * 通常カード使用
     */
    if (state.phase === "player_turn") {

        if (!selectedCardUid) return;

        applyResponse(
            post(
    app.dataset.cardUrl,
    {
        card_uid:
            selectedCardUid,

        modifier_uids:
            [...selectedAttackModifiers],

        target_id:
            selectedTargetId,
    }
)
        );

        return;
    }


    /*
     * 防御
     *
     * selectedDefense が空なら
     * 「そのまま受ける」になる。
     */
    if (state.phase === "player_defense") {

        applyResponse(
            post(
                app.dataset.defendUrl,
                {
                    card_uids:
                        [...selectedDefense],
                }
            )
        );
    }
}

elements.selectedCard?.addEventListener(
    "click",
    useSelectedCard
);


elements.selectedCard?.addEventListener(
    "keydown",
    (event) => {
        if (
            event.key !== "Enter" &&
            event.key !== " "
        ) {
            return;
        }

        event.preventDefault();
        useSelectedCard();
    }
);

    elements.pray.addEventListener("click", () => {
        applyResponse(post(app.dataset.prayUrl));
    });


    elements.reset.addEventListener("click", () => {
        if (!confirm("対戦を最初からやり直しますか？")) return;
        applyResponse(post(app.dataset.resetUrl));
    });

    render();
});