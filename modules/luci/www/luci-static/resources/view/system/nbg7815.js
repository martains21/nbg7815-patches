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

		if (uci.get('nbg7815', 'fan')) {
			const fan = map.section(form.NamedSection, 'fan', 'cooling', _('Cooling'));
			const profile = fan.option(form.ListValue, 'profile', _('Fan profile'),
				_('The kernel switches the fan using the CPU cluster temperature. Values show on / off thresholds.'));
			profile.value('silent', _('Silent') + ' (75 / 68 °C)');
			profile.value('balanced', _('Balanced') + ' (65 / 58 °C)');
			profile.value('performance', _('Performance') + ' (55 / 48 °C)');
			profile.rmempty = false;
		}

		if (uci.get('nbg7815', 'bar')) {
			const bar = map.section(form.NamedSection, 'bar', 'rgb', _('Front panel'));
			const color = bar.option(form.ListValue, 'color', _('Color'));
			color.value('blue', _('Blue'));
			color.value('green', _('Green'));
			color.value('red', _('Red'));
			color.value('purple', _('Purple'));
			color.value('cyan', _('Cyan'));
			color.value('white', _('White'));
			color.value('system', _('Leave control to System → LED Configuration'));
			color.rmempty = false;
			const brightness = bar.option(form.Value, 'brightness', _('Brightness (%)'),
				_('Set to 0 to turn the panel off. In system mode the panel keeps its state until another LED rule applies.'));
			brightness.datatype = 'range(0,100)';
			brightness.rmempty = false;
		}

		return map.render();
	}
});
