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

// Exercise the entire form with stale UCI sections from an older image.
async function checkForm(features, expected) {
	const sections = [];
	const labels = [];
	const option = () => ({ value() {}, depends() {} });
	class Map {
		constructor(name, title, summary) { this.summary = summary; }
		section(kind, name) {
			sections.push(name);
			return { option, taboption: option, tab(id) { labels.push(id); } };
		}
		render() { return Promise.resolve(E('form', {}, this.summary)); }
	}
	const source = view.replace('@FEATURES@', features)
		.replace('@CPU_CONTROL@', features.includes('cpufreq') ? 'yes' : 'no')
		.replace('@FANCTLD@', features.includes('pwm') ? 'no' : 'yes');
	const page = new Function('E', '_', 'view', 'form', 'uci', 'fs', 'poll', source)(
		E, s => s, { extend: obj => obj }, { Map }, { get: () => ({}) },
		{ exec: async () => ({ code: 0, stdout: '1 enable balanced minimum - 12 0 boot' }) }, { add() {} });
	const output = await page.render();
	assert.deepEqual(sections, expected);
	assert.equal(labels.includes('thresholds'), expected.includes('fan') && !features.includes('pwm'));
	assert.equal(JSON.stringify(output).includes('800 MHz'), features.includes('idle800'));
}
Promise.all([
	checkForm('cpufreq idle800', ['cpu']),
	checkForm('fan led cpufreq idle800 adaptive', ['cpu', 'fan', 'bar']),
	checkForm('fan pwm', ['fan']),
	checkForm('led', ['bar'])
]).catch(error => { console.error(error); process.exitCode = 1; });
