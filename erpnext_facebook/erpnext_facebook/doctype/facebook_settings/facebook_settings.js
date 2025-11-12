// Copyright (c) 2024, Generated and contributors
// For license information, please see license.txt

frappe.ui.form.on('Facebook Settings', {
	refresh: function(frm) {
		if (!frm.is_new()) {
			frm.add_custom_button(__('Refresh Page Token'), function() {
				frappe.call({
					method: 'erpnext_facebook.api.refresh_page_token',
					args: {
						settings_name: frm.doc.name
					},
					callback: function(r) {
						if (r.message) {
							frappe.msgprint(__('Token refresh initiated. Check logs for details.'));
							frm.reload_doc();
						}
					},
					error: function(r) {
						frappe.msgprint(__('Error refreshing token. See Error Log for details.'));
					}
				});
			});
		}
	}
});

