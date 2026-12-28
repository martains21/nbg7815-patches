'use strict';
'require view';
'require form';
'require uci';
'require fs';
'require poll';
'require rpc';

function showCooling(panel, text) {
	const [header, ...rows] = text.trim().split('\n');
	const [, state, profile, reason, sensor, remaining, progress, trigger] = header.split(' ');
	const states = { enable: _('On'), disable: _('Off'), pwm80: 'PWM 80%', pwm100: 'PWM 100%' };
	const reasons = {
		hot: _('Start threshold reached'), emergency: _('Emergency cooling at 85 °C'),
		fault: _('Sensor failure'), invalid: _('Waiting for a valid reading'),
		warming: _('High readings') + ' ' + progress + '/3',
		cooling: _('Cool readings') + ' ' + progress + '/6',
		hysteresis: _('Still above stop threshold'), minimum: _('Minimum run time'),
		idle: _('No cooling requested'), kernel: _('Kernel control'),
		stale: _('No current controller data')
	};
	const profiles = { balanced: _('Balanced'), silent: _('Silent'), performance: _('Performance'), pwm: 'PWM' };
	const items = [E('strong', {}, _('Fan command') + ' · ' + (states[state] || _('Unknown')))];
	if (profiles[profile]) items.push(E('span', {}, profiles[profile]));
	items.push(E('span', {}, (reasons[reason] || _('Unknown')) + (sensor && sensor !== '-' ? ' · ' + sensor : '')));
	if (state === 'enable' && trigger && trigger !== '-')
		items.push(E('span', {}, _('Started by') + ' · ' + (trigger === 'boot' ? _('Service startup') : trigger)));
	if (+remaining > 0) items.push(E('span', {}, _('Minimum run time left') + ' · ' + remaining + ' s'));
	const content = [
		E('h3', {}, _('Live cooling')),
		E('div', { style: 'display:flex;flex-wrap:wrap;gap:.5em 1.5em;margin-bottom:.6em' }, items),
		E('p', { class: 'cbi-section-descr' }, _('Updates every 5 seconds. The command does not measure fan RPM.'))
	];
	if (rows.length) {
		const table = E('table', { class: 'table' }, [
			E('tr', { class: 'tr table-titles' }, [_('Sensor'), _('Temperature'), _('Start'), _('Stop')].map(
				title => E('th', { class: 'th' }, title)))
		]);
		const degrees = value => Number.isFinite(+value) ? (+value / 1000).toFixed(1) + ' °C' : '—';
		for (const row of rows) {
			const [id, value, on, off] = row.split(' ');
			const high = +value >= +on;
			table.appendChild(E('tr', { class: 'tr' }, [
				E('td', { class: 'td' }, id),
				E('td', { class: 'td' }, [E(high ? 'strong' : 'span', {}, degrees(value))]),
				E('td', { class: 'td' }, degrees(on)),
				E('td', { class: 'td' }, degrees(off))
			]));
		}
		content.push(table);
	}
	panel.replaceChildren(...content);
}

function liveCooling() {
	const panel = E('section', { class: 'cbi-section' }, _('Reading sensors…'));
	const refresh = () => fs.exec('/usr/libexec/nbg7815-cooling', []).then(result => {
		if (result.code !== 0 || !result.stdout) throw new Error();
		showCooling(panel, result.stdout);
	}).catch(() => { panel.textContent = _('Cooling data unavailable'); });
	refresh();
	poll.add(refresh, 5);
	return panel;
}

// Device names are untrusted radio data. Display them only as plain text.
function bluetoothDevices(output) {
	const devices = new Map();
	for (const line of output.replace(/\x1b\[[0-9;]*m/g, '').split('\n')) {
		const match = /^Device ((?:[0-9A-F]{2}:){5}[0-9A-F]{2})(?: (.*))?$/i.exec(line);
		if (match) devices.set(match[1].toUpperCase(), (match[2] || '').replace(/[\x00-\x1f\u202a-\u202e\u2066-\u2069]/g, ''));
	}
	return devices;
}

function bluetoothPanel() {
	const panel = E('section', { class: 'cbi-section' });
	const body = E('div', {});
	panel.appendChild(E('h3', {}, 'Bluetooth · CSR8811'));
	panel.appendChild(body);
	const errors = {
		on: _('Could not start Bluetooth. Check the system log.'),
		off: _('Could not stop Bluetooth.'),
		scan: _('Discovery failed. Check the adapter and try again.'),
		pair: _('Pairing failed or cancelled. Check pairing mode and try again.'),
		remove: _('Could not forget the device.')
	};
	async function command(...args) {
		const result = await fs.exec('/usr/libexec/nbg7815-bt', args);
		if (result.code !== 0) throw new Error();
		return result.stdout || '';
	}

	function button(label, action, address) {
		return E('button', { type: 'button', class: 'btn cbi-button', click: () => {
			if (address && !window.confirm(label + ' · ' + address + '?')) return;
			refresh(action, address);
		} }, label);
	}

	// Keep the input intact while polling for remote cancellation or timeout.
	let question;
	function showQuestion(line) {
		const [kind, id, mac, code] = line.split(' ');
		if (question === id) return;
		question = id;
		const entering = kind === 'pin' || kind === 'passkey';
		const title = {
			pin: _('Enter the device PIN (1–16 digits)'),
			passkey: _('Enter the passkey shown on the device (up to 6 digits)'),
			confirm: code ? _('Do the codes match on both devices?') : _('Allow pairing with this device?'),
			display: _('Type this code on the other device and press Enter.')
		}[kind];
		const content = [E('strong', {}, mac), E('p', {}, title)];
		if (code) content.push(E('h3', {}, code));
		const field = E('input', { type: 'password', inputmode: 'numeric', autocomplete: 'one-time-code',
			maxlength: kind === 'pin' ? 16 : 6, 'aria-label': title });
		const warning = E('p', { role: 'alert' });
		async function reply(value) {
			if (question !== id) return;
			question = null;
			field.value = '';
			body.replaceChildren(E('p', { class: 'spinning' }, _('Working…')));
			try {
				const send = rpc.declare({ object: 'nbg7815.pair', method: 'answer',
					params: ['id', 'value'], reject: true });
				const result = await send(id, value);
				if (!result.accepted) throw new Error();
				window.setTimeout(() => refresh(), 500);
			} catch {
				body.replaceChildren(E('p', {}, _('Pairing request expired or unavailable.')), button(_('Refresh'), null));
			}
		}
		function submit() {
			if (!entering) return reply('yes');
			const valid = kind === 'pin' ? /^[0-9]{1,16}$/ : /^[0-9]{1,6}$/;
			if (!valid.test(field.value)) {
				warning.textContent = title;
				return;
			}
			reply(field.value);
		}
		if (entering) {
			field.addEventListener('keydown', event => {
				if (event.key === 'Enter') { event.preventDefault(); submit(); }
			});
			content.push(field, warning);
		}
		if (kind !== 'display')
			content.push(E('button', { type: 'button', class: 'btn cbi-button-positive', click: submit },
				kind === 'confirm' && code ? _('Codes match') : _('Confirm pairing')));
		content.push(E('button', { type: 'button', class: 'btn', click: () => reply('cancel') }, _('Cancel pairing')));
		body.replaceChildren(...content);
		if (entering) field.focus();
		async function monitor() {
			if (question !== id) return;
			try {
				const status = await command('status');
				if (question !== id) return;
				if (status.trim() === 'busy\n' + line) {
					window.setTimeout(monitor, 1200);
					return;
				}
			} catch {
				if (question !== id) return;
			}
			question = null;
			refresh();
		}
		window.setTimeout(monitor, 1200);
	}

	async function refresh(action, address) {
		body.replaceChildren(E('p', { class: 'spinning' }, _('Working…')));
		try {
			if (action) await command(action, ...(address ? [address] : []));
			const [state, error] = (await command('status')).trim().split('\n');
			if (state === 'busy') {
				if (error) return showQuestion(error);
				window.setTimeout(() => refresh(), 1500);
				return;
			}
			const active = state === 'on';
			const content = [E('p', {}, active ? _('On') : _('Off'))];
			if (errors[error]) content.push(E('p', { class: 'alert-message warning' }, errors[error]));
			if (!active) content.push(button(_('Turn on Bluetooth'), 'on'));
			if (state !== 'off') content.push(button(_('Turn off Bluetooth'), 'off'));
			if (active) {
				content.push(button(_('Scan for 12 seconds'), 'scan'));
				const all = bluetoothDevices(await command('devices'));
				const paired = bluetoothDevices(await command('paired'));
				for (const [mac, name] of paired) all.set(mac, name);
				content.push(E('p', { class: 'cbi-section-descr' },
					_('Known devices may be out of range. Verify the device address before pairing.')));
				if (!all.size) content.push(E('p', {}, _('No devices found.')));
				for (const [mac, name] of all) {
					const label = E('bdi', {});
					label.textContent = name;
					content.push(E('div', { class: 'cbi-value' }, [
						E('div', { class: 'cbi-value-title' }, [label, E('br'), E('code', {}, mac)]),
						E('div', { class: 'cbi-value-field' }, paired.has(mac)
							? [E('span', {}, _('Paired') + ' '), button(_('Forget'), 'remove', mac)]
							: [button(_('Pair'), 'pair', mac)])
					]));
				}
			}
			body.replaceChildren(...content, button(_('Refresh'), null));
		} catch {
			body.replaceChildren(E('p', {}, _('Bluetooth unavailable or access denied.')), button(_('Refresh'), null));
		}
	}
	refresh();
	return panel;
}

return view.extend({
	load() {
		return Promise.all([uci.load('nbg7815'), fs.read('/usr/share/nbg7815/features')]);
	},

	render([, manifest]) {
		const features = new Set(manifest.trim().split(/\s+/));
		const included = [
			['idle800', '800 MHz'], ['adaptive', 'Adaptive RPS'], ['wifi160', 'HE160'],
			['ath212', 'ath11k 2.12'], ['bluetooth', 'Bluetooth CSR8811'],
			['extended_storage', 'Extroot'], ['softflow', _('Software flow offloading')],
			['ethernet_diag', 'ethtool-full'], ['pwm', 'PWM']
		].filter(([key]) => features.has(key)).map(([, label]) => label);
		const summary = included.length ? _('Included in this build') + ' · ' + included.join(' · ') : null;
		const map = new form.Map('nbg7815', _('Armor G5 hardware'), summary);
		const cooling = features.has('fan') && uci.get('nbg7815', 'fan');

		if (features.has('cpufreq') && uci.get('nbg7815', 'cpu')) {
			const cpu = map.section(form.NamedSection, 'cpu', 'cpufreq', _('CPU frequency'));
			const governor = cpu.option(form.ListValue, 'governor', _('Governor'),
				_('Performance can increase heat and power use. Kernel frequency and thermal limits remain active.'));
			governor.value('schedutil', _('Dynamic (schedutil)'));
			governor.value('performance', _('Performance'));
			governor.rmempty = false;
		}

		if (cooling) {
			const fan = map.section(form.NamedSection, 'fan', 'cooling', _('Cooling'));
			const daemon = !features.has('pwm');
			fan.tab('policy', _('Fan profile'));
			const profile = fan.taboption('policy', form.ListValue, 'profile', _('Fan profile'),
				daemon ? _('Start / stop in °C. Blank fields follow the profile. A custom start alone uses the profile hysteresis.') :
				_('CPU on / off thresholds are shown below. Board sensors (60 / 53 °C), 10G PHY (70 / 63 °C), Wi-Fi and NSS (75 / 68 °C) can independently request full speed when available.'));
			profile.value('silent', _('Silent') + (daemon ? ' (78 / 74 °C CPU)' : ' (75 / 68 °C)'));
			profile.value('balanced', _('Balanced') + (daemon ? ' (75 / 72 °C CPU)' : ' (65 / 58 °C)'));
			profile.value('performance', _('Performance') + (daemon ? ' (70 / 65 °C CPU)' : ' (55 / 48 °C)'));
			profile.rmempty = false;
			if (daemon) {
				fan.tab('thresholds', _('Sensor thresholds'));
				for (const [key, label, silent, balanced, performance] of [
					['cpu', 'CPU', 78, 75, 70], ['nss', 'NSS', 79, 76, 71], ['wcss', 'WCSS', 78, 75, 70],
					['wifi0', 'ath11k phy0', 80, 78, 73], ['wifi1', 'ath11k phy1', 78, 75, 70],
					['aqr', '10G PHY', 80, 77, 72], ['board', 'TMP103', 68, 65, 60]
				]) {
					const start = fan.taboption('thresholds', form.Value, key, label + ' · ' + _('Start') + ' (°C)');
					const stop = fan.taboption('thresholds', form.Value, key + '_off', label + ' · ' + _('Stop') + ' (°C)');
					start.datatype = 'and(uinteger,range(40,85))';
					stop.datatype = 'and(uinteger,range(30,84))';
					start.rmempty = stop.rmempty = true;
					const defaults = { silent, balanced, performance };
					stop.validate = (section, value) => {
						const on = +(start.formvalue(section) || defaults[profile.formvalue(section)] || balanced);
						return !value || +value < on || _('Stop must be below start');
					};
				}
			}
		}

		if (features.has('led') && uci.get('nbg7815', 'bar')) {
			const bar = map.section(form.NamedSection, 'bar', 'rgb', _('Front panel'));
			bar.tab('status', _('Mode'));
			bar.tab('night', _('Night schedule'));
			bar.tab('events', _('Status colors'));

			const mode = bar.taboption('status', form.ListValue, 'mode', _('Mode'));
			mode.value('auto', _('Automatic'));
			mode.value('manual', _('Static color'));
			mode.value('system', _('System LED rules'));
			mode.default = 'manual';
			mode.rmempty = false;

			const colors = [
				['blue', _('Blue')], ['green', _('Green')], ['red', _('Red')],
				['purple', _('Purple')], ['cyan', _('Cyan')], ['white', _('White')],
				['orange', _('Orange')]
			];
			const color = bar.taboption('status', form.ListValue, 'color', _('Static color'));
			for (const [key, title] of colors) color.value(key, title);
			color.default = 'blue';
			color.depends('mode', 'manual');
			color.retain = true;

			const brightness = bar.taboption('status', form.Value, 'brightness', _('Day brightness (%)'),
				_('Use 0 for off. Status overrides take precedence.'));
			brightness.datatype = 'and(uinteger,range(0,100))';
			brightness.default = '25';
			brightness.rmempty = false;
			const probe = bar.taboption('status', form.Flag, 'probe', _('Check Internet access'),
				_('Pings 1.1.1.1, then 9.9.9.9 and 2606:4700:4700::1111 on failure. Two missed rounds indicate offline. Disable if ICMP is blocked.'));
			probe.default = '1';
			probe.rmempty = false;
			probe.depends('mode', 'auto');
			probe.retain = true;

			const night = bar.taboption('night', form.Flag, 'night', _('Enable night schedule'),
				_('Uses router local time. Equal start and end times disable the schedule.'));
			night.rmempty = false;
			for (const [key, label, initial] of [
				['night_start', _('Start'), '23:00'], ['night_end', _('End'), '07:00']
			]) {
				const time = bar.taboption('night', form.Value, key, label);
				time.default = initial;
				time.rmempty = false;
				time.validate = (_, value) => /^(?:[01]\d|2[0-3]):[0-5]\d$/.test(value) || 'HH:MM';
			}
			const dim = bar.taboption('night', form.Value, 'night_brightness', _('Night brightness (%)'));
			dim.datatype = 'and(uinteger,range(0,100))';
			dim.default = '0';
			dim.rmempty = false;
			for (const [key, label] of [
				['night_error', _('Show errors and failsafe at day brightness')],
				['night_hot', _('Show overheating at day brightness')],
				['night_upgrade', _('Show upgrades at day brightness')]
			]) {
				const exception = bar.taboption('night', form.Flag, key, label);
				exception.default = '1';
				exception.rmempty = false;
			}

			for (const [key, label, shade, delay] of [
				['boot', _('Startup'), 'blue', '400'],
				['normal', _('Online'), 'blue', '0'],
				['offline', _('Offline'), 'orange', '0'],
				['upgrade', _('Firmware upgrade'), 'purple', '200'],
				['error', _('Hardware error'), 'red', '0'],
				['failsafe', _('Failsafe'), 'red', '100'],
				['hot', _('Overheating'), 'orange', '250']
			]) {
				const tint = bar.taboption('events', form.ListValue, key + '_color', label);
				for (const [name, title] of colors) tint.value(name, title);
				tint.default = shade;
				const level = bar.taboption('events', form.Value, key + '_brightness', _('Brightness (%)'));
				level.datatype = 'and(uinteger,range(0,100))';
				level.placeholder = _('Day brightness');
				const blink = bar.taboption('events', form.ListValue, key + '_blink', _('On / off duration'));
				blink.value('0', _('Steady'));
				for (const ms of [100, 200, 250, 400, 500, 1000]) blink.value(String(ms), ms + ' ms');
				blink.default = delay;
			}
		}

		return map.render().then(node => {
			const panels = [];
			if (cooling) panels.push(liveCooling());
			if (features.has('bluetooth')) panels.push(bluetoothPanel());
			return panels.length ? E('div', {}, [...panels, node]) : node;
		});
	}
});
