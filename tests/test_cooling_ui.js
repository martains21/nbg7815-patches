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

const parseDevices = new Function(view.split('return view.extend')[0] + 'return bluetoothDevices;')();
const address = '01:23:45:67:89:AB';
const deviceList = parseDevices('\x1b[1;30mDevice ' + address + ' <img onerror=bad>\x1b[0m\nDevice invalid invalid');
assert.deepEqual([...deviceList], [[address, '<img onerror=bad>']]);
async function checkBluetooth() {
	const commands = [];
	const exec = async (path, args) => {
		assert.equal(path, '/usr/libexec/nbg7815-bt');
		commands.push(args);
		const stdout = { status: 'on', devices: 'Device ' + address + ' <img onerror=bad>', paired: '' };
		return { code: 0, stdout: stdout[args[0]] };
	};
	const panel = new Function('E', '_', 'fs', 'window', view.split('return view.extend')[0] +
		'return bluetoothPanel();')(E, s => s, { exec }, { confirm: () => true });
	await new Promise(resolve => setImmediate(resolve));
	const body = panel.children.at(-1);
	const device = body.children.find(item => item.attrs.class === 'cbi-value');
	assert.equal(device.children[0].children[0].textContent, '<img onerror=bad>');
	device.children[1].children[0].attrs.click();
	await new Promise(resolve => setImmediate(resolve));
	assert.deepEqual(commands[3], ['pair', address]);
}
checkBluetooth().catch(error => { console.error(error); process.exitCode = 1; });

// A remote cancellation must close the prompt without submitting a partially typed PIN.
async function checkPairingPrompt() {
	const timers = [], replies = [];
	let status = 'busy\npin first ' + address;
	const exec = async () => ({ code: 0, stdout: status });
	const rpc = { declare: options => {
		assert.equal(options.object, 'nbg7815.pair');
		assert.equal(options.method, 'answer');
		return async (...args) => { replies.push(args); return { accepted: true }; };
	} };
	function inputElement(...args) {
		const el = E(...args);
		el.addEventListener = () => {};
		el.focus = () => {};
		return el;
	}
	const panel = new Function('E', '_', 'fs', 'window', 'rpc', view.split('return view.extend')[0] +
		'return bluetoothPanel();')(inputElement, s => s, { exec }, { setTimeout: fn => timers.push(fn) }, rpc);
	const tick = () => new Promise(resolve => setImmediate(resolve));
	await tick();
	const body = panel.children.at(-1);
	const field = body.children.find(item => item.tag === 'input');
	assert.equal(field.attrs.type, 'password');
	field.value = '0012';
	await timers.shift()();
	assert.equal(field.value, '0012');
	await body.children.find(item => item.children.includes('Confirm pairing')).attrs.click();
	assert.deepEqual(replies, [['first', '0012']]);
	assert.equal(field.value, '');
	status = 'busy\nconfirm second ' + address + ' 000042';
	await timers.shift()();
	await timers.shift()();
	await tick();
	assert.ok(JSON.stringify(body.children).includes('000042'));
	assert.equal(replies.length, 1);
	await body.children.find(item => item.children.includes('Cancel pairing')).attrs.click();
	assert.deepEqual(replies[1], ['second', 'cancel']);
	status = 'busy\npasskey third ' + address;
	await timers.shift()();
	await timers.shift()();
	await tick();
	body.children.find(item => item.tag === 'input').value = '123';
	status = 'off';
	await timers.shift()();
	await tick();
	assert.ok(!body.children.some(item => item.tag === 'input'));
	assert.equal(replies.length, 2);
}
checkPairingPrompt().catch(error => { console.error(error); process.exitCode = 1; });
