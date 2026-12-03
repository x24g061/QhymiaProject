const synthesisShare = document.getElementById("synthesis-share-modal");
document.getElementById("synthesis-share-no")?.addEventListener("click", () => synthesisShare.remove());

function initializeSynthesisForm() {
    const catalogScript = document.getElementById("synthesis-material-catalog");
    if (!catalogScript) return;

    const catalog = JSON.parse(catalogScript.textContent);
    const form = document.querySelector(".synthesis-form");
    const mode = document.getElementById("synthesis-mode");
    const autoMaterials = document.getElementById("synthesis-auto-materials");
    const materialFields = document.getElementById("synthesis-materials");
    const countInput = document.getElementById("synthesis-count");
    const bulkControls = document.querySelector(".synthesis-bulk-controls");
    const limit = document.getElementById("synthesis-limit");
    const price = document.querySelector(".synthesis-price strong");
    const confirmedCost = document.getElementById("synthesis-confirmed-cost");
    const guarantee = document.getElementById("use-guarantee");
    const guaranteeStatus = document.getElementById("guarantee-status");
    const review = document.getElementById("synthesis-review");
    const reviewTotals = document.getElementById("synthesis-review-totals");
    const reviewMaterials = document.getElementById("synthesis-review-materials");
    const submit = document.getElementById("synthesis-submit");
    const freeCount = Math.max(0, 3 - Number(bulkControls.dataset.dailyCount));
    let group = null;
    let optionsById = new Map();
    let optionTemplate = null;
    let submitting = false;

    function labelFor(material) {
        return `${group.name} +${group.level} ／ ${material.effectLabel} ／ #${material.id}`;
    }

    function selectGroup(radio) {
        group = catalog[radio.value];
        optionsById = new Map(group.materials.map(material => [material.id, material]));
        optionTemplate = document.createDocumentFragment();
        optionTemplate.append(new Option("素材を選択してください", ""));
        for (const material of group.materials) {
            optionTemplate.append(new Option(labelFor(material), material.id));
        }
        materialFields.querySelectorAll("fieldset").forEach(row => row.remove());
    }

    function addMaterialFields(batch) {
        const row = document.createElement("fieldset");
        const legend = document.createElement("legend");
        legend.textContent = `合成${batch}回目`;
        const slots = document.createElement("div");
        slots.className = "synthesis-material-slots";
        for (let slot = 1; slot <= 3; slot++) {
            const label = document.createElement("label");
            label.textContent = `素材${slot}`;
            const select = document.createElement("select");
            select.name = "equipment_ids";
            select.required = true;
            select.append(optionTemplate.cloneNode(true));
            const effect = document.createElement("input");
            effect.type = "hidden";
            effect.name = "material_effects";
            label.append(select, effect);
            slots.append(label);
        }
        row.append(legend, slots);
        materialFields.append(row);
    }

    function getIndividualIds(count) {
        const rows = [...materialFields.querySelectorAll("fieldset")];
        rows.slice(count).forEach(row => row.remove());
        for (let batch = rows.length + 1; batch <= count; batch++) {
            addMaterialFields(batch);
        }
        const selects = [...materialFields.querySelectorAll("select")];
        const selectedIds = new Set(selects.map(select => select.value).filter(Boolean));
        for (const select of selects) {
            for (const option of select.options) {
                option.disabled = option.value !== select.value && selectedIds.has(option.value);
            }
            select.nextElementSibling.value = optionsById.get(select.value)?.effect ?? "";
        }
        return selects.map(select => select.value);
    }

    function showReview(ids, count, cost, guaranteeCount) {
        reviewTotals.textContent = `合成${count}回 ／ 消費Q ${cost}Q ／ 合成成功保証書 ${guaranteeCount}個`;
        const batches = document.createDocumentFragment();
        for (let offset = 0; offset < ids.length; offset += 3) {
            const batch = document.createElement("div");
            batch.className = "synthesis-review-batch";
            const heading = document.createElement("h4");
            heading.textContent = `合成${offset / 3 + 1}回目`;
            const list = document.createElement("ol");
            const candidates = new Set();
            for (const id of ids.slice(offset, offset + 3)) {
                const material = optionsById.get(id);
                const item = document.createElement("li");
                item.textContent = material ? labelFor(material) : "未選択";
                if (material?.effect) candidates.add(material.effectLabel);
                list.append(item);
            }
            const inheritance = document.createElement("p");
            const names = [...candidates].join("、");
            inheritance.textContent = `継承候補：${names || "なし"}`;
            batch.append(heading, list, inheritance);
            batches.append(batch);
        }
        reviewMaterials.replaceChildren(batches);
    }

    function updateSelection() {
        const selected = form.querySelector(".synthesis-group-radio:checked");
        const individual = mode.querySelector(":checked").value === "individual";
        const maxCount = Number(selected?.dataset.max ?? 1);
        const count = Number(countInput.value);
        const validCount = Number.isInteger(count) && count >= 1 && count <= maxCount;
        const cost = validCount ? Math.max(0, count - freeCount) * 10 : 0;
        const guaranteeCount = guarantee.checked && validCount ? count : 0;

        countInput.max = maxCount;
        mode.hidden = !selected;
        materialFields.hidden = !selected || !individual || !validCount;
        materialFields.disabled = materialFields.hidden;
        autoMaterials.disabled = !selected || individual;
        autoMaterials.value = selected?.dataset.autoIds ?? "";

        const ids = individual
            ? (materialFields.disabled ? [] : getIndividualIds(count))
            : autoMaterials.value.split(",").slice(0, count * 3);
        const selectedAll = ids.length === count * 3
            && new Set(ids).size === ids.length
            && ids.every(id => optionsById.has(id));

        let error = "";
        if (!selected) {
            error = "装備を選択してください。";
        } else if (!validCount) {
            error = `1〜${maxCount}の整数を入力してください。`;
        } else if (!selectedAll) {
            error = "合成1回につき異なる素材を3つ選択してください。";
        } else if (cost > Number(bulkControls.dataset.gold)) {
            error = "所持Qが不足しています。";
        } else if (guaranteeCount > Number(bulkControls.dataset.guarantee)) {
            error = "合成成功保証書が不足しています。";
        }

        guaranteeStatus.textContent = guarantee.checked
            ? `1回につき保証書を1個使用し、必ず通常成功（+1）になります。`
            : "通常合成：装備ランクと強化値に応じた確率で抽選します。";
        limit.textContent = error || `最大${maxCount}回まで合成可能`;
        review.hidden = !selected || !validCount;
        if (!review.hidden) showReview(ids, count, cost, guaranteeCount);
        price.textContent = review.hidden ? "―" : (cost ? `${cost}Q` : "無料");
        confirmedCost.value = cost;
        submit.disabled = Boolean(error) || submitting;
        submit.textContent = submitting ? "合成中…" : (review.hidden ? "合成する" : `${count}回合成する`);
        return !error;
    }

    for (const radio of form.querySelectorAll(".synthesis-group-radio")) {
        radio.addEventListener("change", () => {
            selectGroup(radio);
            countInput.value = 1;
            updateSelection();
        });
        if (radio.checked) selectGroup(radio);
    }
    mode.addEventListener("change", updateSelection);
    materialFields.addEventListener("change", updateSelection);
    guarantee.addEventListener("change", updateSelection);
    countInput.addEventListener("input", updateSelection);

    document.getElementById("synthesis-minus").addEventListener("click", () => {
        countInput.value = Math.max(1, (Number(countInput.value) || 1) - 1);
        updateSelection();
    });
    document.getElementById("synthesis-plus").addEventListener("click", () => {
        countInput.value = Math.min(Number(countInput.max), (Number(countInput.value) || 0) + 1);
        updateSelection();
    });
    document.getElementById("synthesis-max").addEventListener("click", () => {
        countInput.value = countInput.max;
        updateSelection();
    });
    form.addEventListener("submit", event => {
        if (submitting || !updateSelection()) {
            event.preventDefault();
            return;
        }
        submitting = true;
        submit.disabled = true;
        submit.textContent = "合成中…";
    });
    window.addEventListener("pageshow", event => {
        if (event.persisted) {
            submitting = false;
            updateSelection();
        }
    });
    updateSelection();
}

initializeSynthesisForm();
