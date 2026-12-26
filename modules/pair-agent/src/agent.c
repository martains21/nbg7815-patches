// SPDX-License-Identifier: GPL-2.0-only
// One private Agent1 for one outgoing Device1.Pair call. Never the default agent.
#include <gio/gio.h>
#include <glib-unix.h>
#include <json-c/json.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <unistd.h>

#ifndef STATE
#define STATE "/var/run/nbg7815-bt/busy"
#endif
#define AGENT "/org/openwrt/nbg7815"
#define INPUT "<arg type='o' direction='in'/>"
#define NUMBER "<arg type='u' direction='in'/>"
static const char xml[] =
	"<node><interface name='org.bluez.Agent1'>"
	"<method name='Release'/><method name='Cancel'/>"
	"<method name='RequestPinCode'>" INPUT "<arg type='s' direction='out'/></method>"
	"<method name='RequestPasskey'>" INPUT "<arg type='u' direction='out'/></method>"
	"<method name='RequestConfirmation'>" INPUT NUMBER "</method>"
	"<method name='RequestAuthorization'>" INPUT "</method>"
	"<method name='DisplayPinCode'>" INPUT "<arg type='s' direction='in'/></method>"
	"<method name='DisplayPasskey'>" INPUT NUMBER "<arg type='q' direction='in'/></method>"
	"</interface></node>";

static const struct sockaddr_un channel = { .sun_family = AF_UNIX, .sun_path = STATE "/reply" };
static GMainLoop *loop;
static GDBusMethodInvocation *pending;
static const char *owner, *mac;
static char device[64], *request_id;
static gboolean paired, pairing_finished;

// rpcd supplies JSON on stdin. The answer only travels through a local socket.
static int forward_answer(void)
{
	char data[1024];
	ssize_t n = read(STDIN_FILENO, data, sizeof(data));
	if (n <= 0 || n == sizeof(data))
		return 1;
	int fd = socket(AF_UNIX, SOCK_DGRAM, 0);
	if (fd < 0 || sendto(fd, data, n, MSG_DONTWAIT,
			(const struct sockaddr *)&channel, sizeof(channel)) != n)
		return 1;
	puts("{\"accepted\":true}");
	return 0;
}

static void reject(GDBusMethodInvocation *call)
{
	g_dbus_method_invocation_return_dbus_error(call, "org.bluez.Error.Rejected", "Pairing rejected");
}

// Rotate the ID on each new question so a late answer cannot approve another one.
static void prompt(const char *kind, const char *code)
{
	g_free(request_id);
	request_id = g_uuid_string_random();
	g_autofree char *line = g_strdup_printf("%s %s %s %s\n", kind, request_id, mac, code);
	if (!g_file_set_contents(STATE "/prompt", line, -1, NULL))
		g_main_loop_quit(loop);
}

static gboolean digits(const char *s, size_t limit)
{
	return *s && strlen(s) <= limit && strspn(s, "0123456789") == strlen(s);
}

// BlueZ requires a 1–16 byte PIN or a number in 0..999999. Preserve PIN zeroes.
static gboolean answer(int fd, GIOCondition condition, gpointer data)
{
	char buf[1025];
	ssize_t n = recv(fd, buf, sizeof(buf) - 1, 0);
	if (n <= 0)
		return G_SOURCE_CONTINUE;
	buf[n] = 0;
	struct json_object *msg = json_tokener_parse(buf);
	struct json_object *id = json_object_object_get(msg, "id");
	struct json_object *value = json_object_object_get(msg, "value");
	const char *s = json_object_get_string(value);
	if (!request_id || !json_object_is_type(id, json_type_string) ||
	    strcmp(request_id, json_object_get_string(id)) ||
	    !json_object_is_type(value, json_type_string) ||
	    strlen(s) != (size_t)json_object_get_string_len(value))
		goto done;
	if (!strcmp(s, "cancel")) {
		if (pending)
			reject(pending);
		g_main_loop_quit(loop);
	} else if (pending) {
		const char *method = g_dbus_method_invocation_get_method_name(pending);
		if (!strcmp(method, "RequestPinCode") && digits(s, 16))
			g_dbus_method_invocation_return_value(pending, g_variant_new("(s)", s));
		else if (!strcmp(method, "RequestPasskey") && digits(s, 6))
			g_dbus_method_invocation_return_value(pending, g_variant_new("(u)", (guint)atoi(s)));
		else if ((!strcmp(method, "RequestConfirmation") || !strcmp(method, "RequestAuthorization"))
		         && !strcmp(s, "yes"))
			g_dbus_method_invocation_return_value(pending, NULL);
		else
			reject(pending);
	} else {
		goto done;
	}
	pending = NULL;
	g_clear_pointer(&request_id, g_free);
	unlink(STATE "/prompt");
done:
	json_object_put(msg);
	return G_SOURCE_CONTINUE;
}

// Only the BlueZ owner that received Pair may ask about the selected adapter/device.
static void agent_call(GDBusConnection *bus, const char *sender, const char *path,
                       const char *iface, const char *method, GVariant *args,
                       GDBusMethodInvocation *call, gpointer data)
{
	if (strcmp(sender, owner)) {
		reject(call);
		return;
	}
	// BlueZ also uses Cancel to dismiss a displayed PIN before Pair completes.
	if (!strcmp(method, "Cancel") && !pending) {
		g_clear_pointer(&request_id, g_free);
		unlink(STATE "/prompt");
		g_dbus_method_invocation_return_value(call, NULL);
		return;
	}
	if (!strcmp(method, "Cancel") || !strcmp(method, "Release")) {
		g_dbus_method_invocation_return_value(call, NULL);
		g_main_loop_quit(loop);
		return;
	}
	const char *target;
	g_variant_get_child(args, 0, "&o", &target);
	if (strcmp(target, device) || pending) {
		reject(call);
		return;
	}
	char code[7] = "";
	if (!strcmp(method, "DisplayPasskey") || !strcmp(method, "RequestConfirmation")) {
		guint key;
		g_variant_get_child(args, 1, "u", &key);
		if (key > 999999) {
			reject(call);
			return;
		}
		g_snprintf(code, sizeof(code), "%06u", key);
	}
	if (!strcmp(method, "DisplayPinCode") || !strcmp(method, "DisplayPasskey")) {
		const char *pin = code;
		if (!*pin)
			g_variant_get_child(args, 1, "&s", &pin);
		if (!digits(pin, 16)) {
			reject(call);
			return;
		}
		prompt("display", pin);
		g_dbus_method_invocation_return_value(call, NULL);
		return;
	}
	pending = call;
	if (!strcmp(method, "RequestPinCode"))
		prompt("pin", "");
	else if (!strcmp(method, "RequestPasskey"))
		prompt("passkey", "");
	else
		prompt("confirm", code);
}

static void finished(GObject *source, GAsyncResult *result, gpointer data)
{
	g_autoptr(GError) error = NULL;
	g_autoptr(GVariant) reply = g_dbus_connection_call_finish(G_DBUS_CONNECTION(source), result, &error);
	pairing_finished = !g_error_matches(error, G_IO_ERROR, G_IO_ERROR_TIMED_OUT);
	paired = reply != NULL;
	g_main_loop_quit(loop);
}

// The shell owns the exclusive busy directory and invokes this once per device.
static int pair(GDBusConnection *bus, int fd)
{
	static const GDBusInterfaceVTable handlers = { .method_call = agent_call };
	g_autoptr(GDBusNodeInfo) node = g_dbus_node_info_new_for_xml(xml, NULL);
	if (!bus || !node || !g_dbus_connection_register_object(bus, AGENT, node->interfaces[0],
			&handlers, NULL, NULL, NULL))
		return 1;
	g_autoptr(GVariant) name = g_dbus_connection_call_sync(bus, "org.freedesktop.DBus",
		"/org/freedesktop/DBus", "org.freedesktop.DBus", "GetNameOwner",
		g_variant_new("(s)", "org.bluez"), G_VARIANT_TYPE("(s)"), 0, 3000, NULL, NULL);
	if (!name)
		return 1;
	g_variant_get(name, "(&s)", &owner);
	g_autoptr(GVariant) registered = g_dbus_connection_call_sync(bus, owner, "/org/bluez",
		"org.bluez.AgentManager1", "RegisterAgent", g_variant_new("(os)", AGENT, "KeyboardDisplay"),
		NULL, 0, 3000, NULL, NULL);
	if (!registered)
		return 1;
	loop = g_main_loop_new(NULL, FALSE);
	g_unix_fd_add(fd, G_IO_IN, answer, NULL);
	g_dbus_connection_call(bus, owner, device, "org.bluez.Device1", "Pair",
		NULL, NULL, 0, 60000, NULL, finished, NULL);
	g_main_loop_run(loop);
	if (!pairing_finished) {
		g_dbus_connection_call_sync(bus, owner, device, "org.bluez.Device1", "CancelPairing",
			NULL, NULL, 0, 1000, NULL, NULL);
	}
	return paired ? 0 : 1;
}

int main(int argc, char **argv)
{
	if (argc == 2 && !strcmp(argv[1], "list")) {
		puts("{\"answer\":{\"id\":\"\",\"value\":\"\"}}");
		return 0;
	}
	if (argc == 3 && !strcmp(argv[1], "call") && !strcmp(argv[2], "answer"))
		return forward_answer();
	if (argc != 3 || strcmp(argv[1], "pair") ||
	    !g_regex_match_simple("^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$", argv[2], 0, 0))
		return 1;
	umask(077);
	mac = g_ascii_strup(argv[2], -1);
	g_snprintf(device, sizeof(device), "/org/bluez/hci0/dev_%s", mac);
	g_strdelimit(device, ":", '_');
	int fd = socket(AF_UNIX, SOCK_DGRAM, 0);
	if (fd < 0 || bind(fd, (const struct sockaddr *)&channel, sizeof(channel)))
		return 1;
	int result = pair(g_bus_get_sync(G_BUS_TYPE_SYSTEM, NULL, NULL), fd);
	unlink(STATE "/prompt");
	unlink(channel.sun_path);
	return result;
}
