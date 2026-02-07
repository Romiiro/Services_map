console.log("DETAILS.JS LOADED")

function toggleDetails(rowId, url) {
    const row = document.getElementById(rowId);
    const box = row.querySelector(".details-box");
    console.log("details")
    if (row.style.display === "table-row") {
        row.style.display = "none";
        return;
    }

    fetch(url)
        .then(r => r.json())
        .then(data => {
            console.log("FULL DATA:", data);
            console.log("VM:", data.vm);
            console.log("VM KEYS:", data.vm ? Object.keys(data.vm) : null);

            box.innerHTML = renderDetails(data);
            row.style.display = "table-row";
        });
}

/* ---------- helpers ---------- */

function section(title, rows, boxed=false) {
    let html = boxed ? `<div class="b-card">` : `<div class="details-section">`;

    if (title) {
        html += `<div class="details-title">${title}</div>`;
    }

    html += `<div class="details-grid">`;

    for (const [label, value] of rows) {
        html += `
            <div class="details-label">${label}</div>
            <div class="details-value">${value ?? ""}</div>
        `;
    }

    html += `</div></div>`;
    return html;
}

/* ---------- main renderer ---------- */

function renderDetails(data) {
    let html = "";

    if (data.service) {
        html += section("Service", [
            ["Created at", data.service.created_at],
            ["Updated at", data.service.updated_at]
        ]);
    }

    if (data.source_a) {
        html += section("Source A (confitem)", [
            ["ID", data.source_a.source_a_id],
            ["Name", data.source_a.name],
            ["Code KE", data.source_a.code_ke],
            ["Type", data.source_a.service_type],
            ["Type detail", data.source_a.service_type_detail],
            ["NMA", data.source_a.is_nma ? "Да" : "Нет"],
            ["Business owner", data.source_a.owner_ke],
            ["Tech owner", data.source_a.tech_owner_1],
            ["Loaded at", data.source_a.loaded_at]
        ]);
    }

    if (data.source_b && data.source_b.length) {
        html += `<div class="details-section">
            <div class="details-title">Source B</div>`;

        for (const b of data.source_b) {
            html += section(null, [
                ["ID", b.source_b_id],
                ["Name", b.name],
                ["Company", b.company],
                ["Subgroup", b.subgroup],
                ["Description", b.description],
                ["Status", b.status],
                ["Business owner", b.responsible],
                ["Tech owner", b.tech_owner],
                ["Loaded at", b.loaded_at]
            ], true);
        }

        html += `</div>`;
    }

    if (data.services && data.services.length) {
    html += `<div class="details-section">
        <div class="details-title">Services</div>`;

    for (const s of data.services) {
        html += section(null, [
            ["ID", s.service_id],
            ["Name", s.service_name],
            ["Finalized", s.finalized ? "Yes" : "No"],
            ["SLA", s.sla],
            ["Monitoring", s.monitoring ? "Yes" : "No"],
            ["RTO", s.rto],
            ["RPO", s.rpo]
        ], true);
    }

    html += `</div>`;
}

    if (data.vm) {
        html += section("Virtual Machine", [
            ["VM name", data.vm.vm_name],
            ["DNS", data.vm.dns_name],
            ["OS", data.vm.os],
            ["Cluster", data.vm.cluster_type],
            ["vApp", data.vm.vapp],
            ["Service ID", data.vm.service_id],
            ["Service ID valid", data.vm.service_id_valid ? "Yes" : "No"],
            ["CPU", data.vm.cpu],
            ["RAM", data.vm.ram],
            ["Disk", data.vm.disk_structure],
            ["Description", data.vm.description],
            ["Loaded at", data.vm.loaded_at]
        ]);
    }

    return html;
}
