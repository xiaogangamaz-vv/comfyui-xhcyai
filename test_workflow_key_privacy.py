"""Exercise workflow export and submission without a browser or network."""

from pathlib import Path
import subprocess
import tempfile
import unittest


class WorkflowPrivacy(unittest.TestCase):
    def test_export_and_submission(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scripts = root / "scripts"
            scripts.mkdir()
            (root / "package.json").write_text('{"type":"module"}')
            (scripts / "app.js").write_text("""
                export const app = {
                    registerExtension(ext) { this.ext = ext; },
                    async graphToPrompt(graph) { return graph; },
                };
            """)
            (scripts / "api.js").write_text("""
                export const api = { queuePrompt(...args) { return args; } };
            """)
            plugin = root / "extensions" / "xhcy"
            plugin.mkdir(parents=True)
            source = Path(__file__).parent / "web" / "xhcy_key_privacy.js"
            (plugin / source.name).write_bytes(source.read_bytes())
            (root / "test.mjs").write_text(TEST, encoding="utf-8")
            result = subprocess.run(["node", "test.mjs"], cwd=root, capture_output=True,
                                    text=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


TEST = r"""
import assert from "node:assert/strict";
import { app } from "./scripts/app.js";
import { api } from "./scripts/api.js";
import "./extensions/xhcy/xhcy_key_privacy.js";
await app.ext.setup();
const key = "test-only-value";
for (const type of ["xhcy_chat", "xhcy_api_settings", "xhcy_gpt_image_2_submit",
                    "comfyui_xinghuo_nano_banana_v3", "comfyui_xinghuo_gpt_image_2", "unrelated"]) {
    class Node {
        widgets = [{name:"skip", serialize:false}, {name:"prompt",value:"example"},
                   {name:"api_key",value:key}, {name:"seed",value:42}];
        serialize() {
            const widgets = this.widgets.filter(w => w.serialize !== false);
            return {type, widgets_values:widgets.map(w => w.value),
                    widgets_values_named:Object.fromEntries(widgets.map(w => [w.name,w.value]))};
        }
    }
    await app.ext.beforeRegisterNodeDef(Node, {name:type});
    const node = new Node();
    const saved = node.serialize();
    const expected = type === "unrelated" ? key : "";
    assert.deepEqual(saved.widgets_values, ["example",expected,42]);
    assert.equal(saved.widgets_values_named.api_key,expected);
    assert.equal(node.widgets[2].value,key);
    node.widgets[2].serialize = false;
    assert.deepEqual(node.serialize().widgets_values,["example",42]);
}
function prompt(value) {
    return {workflow:{nodes:[]},output:{
        1:{class_type:"xhcy_api_settings",inputs:{api_key:value,base_url:"https://example.invalid"}},
        2:{class_type:"xhcy_chat",inputs:{api_key:["3",0]}},
        4:{class_type:"other",inputs:{api_key:"unrelated"}}
    }};
}
const a = await app.graphToPrompt(prompt(key));
const b = await app.graphToPrompt(prompt("b"));
assert(!JSON.stringify(a).includes(key));
assert.equal(b.output[1].inputs.api_key,"");
assert.deepEqual(a.output[2].inputs.api_key,["3",0]);
assert.equal(a.output[4].inputs.api_key,"unrelated");
for (const [p, value] of [[b,"b"], [a,key]]) {
    const [number, queued, options] = await api.queuePrompt(7,p,{partial:true});
    assert.equal(number,7);
    assert.equal(options.partial,true);
    assert.equal(queued.output[1].inputs.api_key,value);
    assert.equal(queued.workflow,p.workflow);
    assert.equal(p.output[1].inputs.api_key,"");
}
const changed = await app.graphToPrompt(prompt(key));
changed.output[1] = {class_type:"xhcy_chat",inputs:{api_key:""}};
assert.equal(api.queuePrompt(0,changed)[1].output[1].inputs.api_key,"");
const noKey = await app.graphToPrompt(prompt(""));
assert.equal(api.queuePrompt(0,noKey)[1],noKey);
class NamedNode {
    serialize() { return {widgets_values:{api_key:key,seed:0}}; }
}
app.ext.beforeRegisterNodeDef(NamedNode,{name:"xhcy_tts"});
assert.deepEqual(new NamedNode().serialize().widgets_values,{api_key:"",seed:0});
"""
