'use strict';
// Run the LuCI rendering functions with a minimal DOM and no router access.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const view = fs.readFileSync('modules/luci/www/luci-static/resources/view/system/nbg7815.js', 'utf8');
function E(tag, attrs, content) {
	return {
		tag, attrs, children: Array.isArray(content) ? content : [content],
		appendChild(node) { this.children.push(node); },
		replaceChildren(...nodes) { this.children = nodes; }
	};
}
const render = new Function('E', '_', view.split('return view.extend')[0] + 'return showCooling;')(E, s => s);
const panel = E('section', {}, []);
render(panel, '100 enable balanced hysteresis 10G 87 0 phy0\nphy0 74000 78000 75000\n10G 75750 77000 74000\nphy1 - - -\n');
const display = JSON.stringify(panel.children);
for (const label of ['Fan command · On', 'Balanced', 'Started by · phy0', 'Still above stop threshold · 10G',
	'87 s', '75.8 °C', '78.0 °C', '—']) assert.ok(display.includes(label), label);
render(panel, '102 disable - stale - 0 0 -');
assert.ok(!JSON.stringify(panel.children).includes('75.8 °C'));
assert.ok(JSON.stringify(panel.children).includes('No current controller data'));
render(panel, '104 pwm100 pwm hot g5-board 0 0 -\ng5-board 65000 60000 53000');
assert.ok(JSON.stringify(panel.children).includes('PWM 100%'));
