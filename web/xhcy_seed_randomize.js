import { app } from "../../scripts/app.js";

// 新建 xhcy 节点时 seed 默认 randomize：每次 Queue 换 seed 真跑（真扣费），
// 不用手动改 seed 才能重跑。只在 nodeCreated 时设；已保存工作流加载时
// 加载时保存的 widgets_values 会覆盖，所以旧工作流里 fixed 设置不变。
function nodeTypeName(node) {
    return node?.comfyClass || node?.type || "";
}

function seedRandomizeByDefault(node) {
    if (!nodeTypeName(node).startsWith("xhcy_")) return;
    const widgets = node?.widgets || [];
    const seed = widgets.find((widget) => widget.name === "seed");
    if (!seed) return;
    const control = widgets.find((widget) => widget.name === "control_after_generate");
    if (control) control.value = "randomize";
}

app.registerExtension({
    name: "xhcy.seedRandomizeDefault",
    nodeCreated(node) {
        seedRandomizeByDefault(node);
    },
});
