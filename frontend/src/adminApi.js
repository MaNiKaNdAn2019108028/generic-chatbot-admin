const API_BASE_URL = (
    import.meta.env.VITE_ADMIN_API_BASE_URL || ""
).replace(/\/+$/, "");

const APPLICATION_ID = import.meta.env.VITE_APPLICATION_ID || "";

function getApplicationPath() {
    if (!API_BASE_URL) {
        throw new Error("Admin API URL is not configured.");
    }

    if (!APPLICATION_ID) {
        throw new Error("Application ID is not configured.");
    }

    return `/api/applications/${encodeURIComponent(APPLICATION_ID)}`;
}

async function request(path, options = {}) {
    const url = `${API_BASE_URL}${path}`;

    // FormData must be sent with the browser-generated multipart boundary.
    // JSON requests still receive the application/json content type.
    const isFormData =
        typeof FormData !== "undefined" &&
        options.body instanceof FormData;

    const headers = {
        Accept: "application/json",
        ...(options.body && !isFormData
            ? { "Content-Type": "application/json" }
            : {}),
        ...options.headers,
    };

    let response;

    try {
        response = await fetch(url, {
            ...options,
            headers,
        });
    } catch {
        throw new Error(
            "Cannot reach the Admin backend. Check that it is running."
        );
    }

    const contentType = response.headers.get("content-type") || "";
    let result;

    if (contentType.includes("application/json")) {
        result = await response.json();
    } else {
        result = await response.text();
    }

    if (!response.ok) {
        const message =
            typeof result === "object" && result !== null
                ? result.detail || result.message
                : "";

        throw new Error(
            message || `Admin API request failed (${response.status}).`
        );
    }

    return result;
}

export async function getDraft() {
    return request(`${getApplicationPath()}/draft`);
}

export async function saveDraft(configuration) {
    return request(`${getApplicationPath()}/draft`, {
        method: "PUT",
        body: JSON.stringify(configuration),
    });
}

export async function publishDraft() {
    return request(`${getApplicationPath()}/publish`, {
        method: "POST",
    });
}

export async function uploadKnowledgeFile(file) {
    if (!file) {
        throw new Error("Choose a document to upload.");
    }

    const formData = new FormData();
    formData.append("file", file);

    return request(`${getApplicationPath()}/knowledge/upload`, {
        method: "POST",
        body: formData,
    });
}

export async function getFrontendSettings() {
    return request(`${getApplicationPath()}/frontend-settings`);
}

export async function applyFrontendSettings(settings) {
    return request(`${getApplicationPath()}/frontend-settings/apply`, {
        method: "POST",
        body: JSON.stringify(settings),
    });
}

export async function uploadFrontendLogo(file) {
    if (!file) throw new Error("Choose a logo image.");
    const formData = new FormData();
    formData.append("file", file);
    return request(`${getApplicationPath()}/frontend-settings/logo`, {
        method: "POST",
        body: formData,
    });
}

// System instructions AI mode v1 — generates a suggestion without saving or publishing it.
export async function generateSystemInstructionSuggestion({ prompt }) {
    return request(`${getApplicationPath()}/system-instruction-suggestions`, {
        method: "POST",
        body: JSON.stringify({ prompt }),
    });
}
