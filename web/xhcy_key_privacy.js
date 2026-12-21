import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";

function isXhcy(type) {
    return (typeof type === "string" && type.startsWith("xhcy_")) ||
        type === "comfyui_xinghuo_nano_banana_v3" ||
        type === "comfyui_xinghuo_gpt_image_2";
}

// LiteGraph writes both positional and named snapshots. Keep the empty slot
// so that the next field does not shift into api_key on an older frontend.
function redactWidget(node, saved) {
    const values = saved.widgets_values;
    if (Array.isArray(values)) {
        const widgets = (node.widgets ?? []).filter(w => w.serialize !== false);
        const index = widgets.findIndex(w => w.name === "api_key");
        if (index >= 0 && index < values.length) values[index] = "";
    } else if (values && Object.hasOwn(values, "api_key")) {
        values.api_key = "";
    }
    if (saved.widgets_values_named && Object.hasOwn(saved.widgets_values_named, "api_key")) {
        saved.widgets_values_named.api_key = "";
    }
}

app.registerExtension({
    name: "xhcy.keyPrivacy",
    beforeRegisterNodeDef(nodeType, nodeData) {
        if (!isXhcy(nodeData.name)) return;
        const serialize = nodeType.prototype.serialize;
        nodeType.prototype.serialize = function (...args) {
            const saved = serialize.apply(this, args);
            redactWidget(this, saved);
            return saved;
        };
    },
    setup() {
        // API-format export and execution both call graphToPrompt. Only the
        // transport gets a copy with credentials. Never use a global last key:
        // concurrent prompts (and multiple accounts) must stay independent.
        const credentials = new WeakMap();
        const graphToPrompt = app.graphToPrompt;
        const queuePrompt = api.queuePrompt;
        app.graphToPrompt = async function (...args) {
            const prompt = await graphToPrompt.apply(this, args);
            const keys = new Map();
            for (const node of Object.values(prompt.output ?? {})) {
                if (!isXhcy(node.class_type)) continue;
                const key = node.inputs?.api_key;
                if (typeof key !== "string" || !key) continue; // Keep node links intact.
                keys.set(node, key);
                node.inputs.api_key = "";
            }
            if (keys.size) credentials.set(prompt, keys);
            return prompt;
        };
        api.queuePrompt = function (number, prompt, ...args) {
            const keys = credentials.get(prompt);
            if (!keys) return queuePrompt.call(this, number, prompt, ...args);
            const output = { ...prompt.output };
            for (const [id, node] of Object.entries(output)) {
                const key = keys.get(node);
                if (!key || !isXhcy(node.class_type) || node.inputs?.api_key !== "") continue;
                output[id] = { ...node, inputs: { ...node.inputs, api_key: key } };
            }
            return queuePrompt.call(this, number, { ...prompt, output }, ...args);
        };
    },
});
