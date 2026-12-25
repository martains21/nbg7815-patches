'use strict';
'require view';
'require form';
'require uci';

return view.extend({
	load() {
		return uci.load('nbg7815');
	},

	render() {
		const map = new form.Map('nbg7815', _('Armor G5 hardware'));

		if ('@CPU_CONTROL@' === 'yes' && uci.get('nbg7815', 'cpu')) {
			const cpu = map.section(form.NamedSection, 'cpu', 'cpufreq', _('CPU frequency'));
			const governor = cpu.option(form.ListValue, 'governor', _('Governor'),
				_('Performance can increase heat and power use. Kernel frequency and thermal limits remain active.'));
			governor.value('schedutil', _('Dynamic (schedutil)'));
			governor.value('performance', _('Performance'));
			governor.rmempty = false;
		}

		if (uci.get('nbg7815', 'fan')) {
			const fan = map.section(form.NamedSection, 'fan', 'cooling', _('Cooling'));
			const daemon = '@FANCTLD@' === 'yes';
			const profile = fan.option(form.ListValue, 'profile', _('Fan profile'),
				daemon ? _('Overrides set the start temperature in °C. Leave blank for profile defaults. The default hysteresis is 5 °C.') :
				_('CPU on / off thresholds are shown below. Board sensors (60 / 53 °C), 10G PHY (70 / 63 °C), Wi-Fi and NSS (75 / 68 °C) can independently request full speed when available.'));
			profile.value('silent', _('Silent') + (daemon ? ' (+3 °C)' : ' (75 / 68 °C)'));
			profile.value('balanced', _('Balanced') + (daemon ? ' (+0 °C)' : ' (65 / 58 °C)'));
			profile.value('performance', _('Performance') + (daemon ? ' (-5 °C)' : ' (55 / 48 °C)'));
			profile.rmempty = false;
			if (daemon) {
				for (const [key, label] of [
					['cpu', 'CPU'], ['nss', 'NSS'], ['wcss', 'WCSS'],
					['wifi0', 'ath11k phy0'], ['wifi1', 'ath11k phy1'],
					['aqr', '10G PHY'], ['board', 'TMP103']
				]) {
					const limit = fan.option(form.Value, key, label + ' (°C)');
					limit.datatype = 'and(uinteger,range(40,85))';
					limit.rmempty = true;
				}
			}
		}

		if (uci.get('nbg7815', 'bar')) {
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

		return map.render();
	}
});
