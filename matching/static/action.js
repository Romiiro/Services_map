function excludeSource(sourceType, sourceId, reload=true) {
    if (!confirm("Исключить источник?")) return;

    fetch("/api/source/exclude", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({
            source_type: sourceType,
            source_id: sourceId
        })
    })
    .then(r => r.json())
    .then(() => {
        if (reload) location.reload();
    });
}

function excludeService(serviceId, mode="exclude") {
    const text = mode === "rollback"
        ? "Вернуть сервис в списки A/B?"
        : "Исключить сервис и все связанные источники?";

    if (!confirm(text)) return;

    fetch(`/api/services/${serviceId}/${mode}`, {
        method: "POST"
    })
    .then(r => r.json())
    .then(() => location.reload());
}
