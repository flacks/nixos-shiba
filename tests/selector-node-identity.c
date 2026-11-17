/* Actual driver identity functions, with read-only OF APIs modeled locally. */
#include <arpa/inet.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef uint32_t u32;
typedef uint32_t __be32;
#define U32_MAX UINT32_MAX
#define SHIBA_SELECTOR_BOOTLOADER 0xfc

struct property {
	const char *name;
	const void *value;
	int length;
	struct property *next;
};
struct resource { uint64_t start, end; };
struct device_node {
	const char *full_name;
	struct device_node *parent;
	struct property *properties;
	unsigned int children;
	bool available;
	struct resource resource;
	unsigned int resource_count;
};
struct device { struct device_node *of_node; struct device *parent; };
struct platform_device { struct device dev; };

static struct device_node parent_node, child_node;
static bool command_allowed = true, machine_allowed = true;
static bool child_lookup_missing, parent_lookup_missing;
static unsigned int lookup_refs, put_refs;
static const char saved_command_line[] = "shiba_selector_test=1 reboot=warm";
static const size_t saved_command_line_len = sizeof(saved_command_line) - 1;

static bool shiba_selector_cmdline_allowed(const char *line, size_t size)
{
	return command_allowed && line == saved_command_line && size == sizeof(saved_command_line);
}
static bool of_machine_is_compatible(const char *name)
{
	return machine_allowed && !strcmp(name, "google,ZUMA SHIBA");
}
static const void *of_get_property(const struct device_node *node,
				   const char *name, int *length)
{
	for (struct property *p = node->properties; p; p = p->next) {
		if (!strcmp(p->name, name)) {
			*length = p->length;
			return p->value;
		}
	}
	*length = 0;
	return NULL;
}
static u32 be32_to_cpup(const __be32 *value) { return ntohl(*value); }
static bool of_device_is_available(const struct device_node *node) { return node->available; }
static unsigned int of_get_child_count(const struct device_node *node) { return node->children; }
static int of_address_to_resource(const struct device_node *node, int index, struct resource *out)
{
	if ((unsigned int)index >= node->resource_count)
		return -EINVAL;
	*out = node->resource;
	return 0;
}
static uint64_t resource_size(const struct resource *r) { return r->end - r->start + 1; }
static __attribute__((unused)) struct device_node *of_find_node_by_path(const char *path)
{
	struct device_node *found = NULL;
	if (!strcmp(path, "/system-controller@15460000/reboot-mode") && !child_lookup_missing)
		found = &child_node;
	if (!strcmp(path, "/system-controller@15460000") && !parent_lookup_missing)
		found = &parent_node;
	if (found)
		lookup_refs++;
	return found;
}
static __attribute__((unused)) void of_node_put(struct device_node *node)
{
	if (node)
		put_refs++;
}
#define for_each_property_of_node(node, property) \
	for (property = (node)->properties; property; property = property->next)

#include "selector-node-identity-under-test.h"

static struct property child_properties[4], parent_property;
static __be32 cells[3];
static struct device parent_device;
static struct platform_device platform;

static void reset_fixture(void)
{
	static const char child_compatible[] = "google,shiba-bootloader-selector-test";
	static const char parent_compatible[] = "google,zuma-pmu";
	command_allowed = machine_allowed = true;
	child_lookup_missing = parent_lookup_missing = false;
	lookup_refs = put_refs = 0;
	cells[0] = htonl(0x810); cells[1] = htonl(UINT32_MAX); cells[2] = htonl(0xfc);
	child_properties[0] = (struct property){"compatible", child_compatible, sizeof(child_compatible), &child_properties[1]};
	child_properties[1] = (struct property){"offset", &cells[0], 4, &child_properties[2]};
	child_properties[2] = (struct property){"mask", &cells[1], 4, &child_properties[3]};
	child_properties[3] = (struct property){"mode-bootloader", &cells[2], 4, NULL};
	parent_property = (struct property){"compatible", parent_compatible, sizeof(parent_compatible), NULL};
	/* These are the actual leaf names produced by Linux FDT unflattening. */
	parent_node = (struct device_node){.full_name = "system-controller@15460000",
		.properties = &parent_property, .available = true,
		.resource = {0x15460000, 0x1546ffff}, .resource_count = 1};
	child_node = (struct device_node){.full_name = "reboot-mode", .parent = &parent_node,
		.properties = child_properties, .available = true};
	parent_device = (struct device){.of_node = &parent_node};
	platform = (struct platform_device){.dev = {.of_node = &child_node, .parent = &parent_device}};
}

static unsigned int cases, checks, failures;

static void check_identity(const char *name, int expected)
{
	int ret = shiba_selector_identity(&platform);
	cases++;
	checks++;
	if (ret != expected) {
		fprintf(stderr, "%s: expected %d, got %d\n", name, expected, ret);
		failures++;
	}
	checks++;
	if (lookup_refs != put_refs) {
		fprintf(stderr, "%s: reference imbalance: %u gets, %u puts\n", name, lookup_refs, put_refs);
		failures++;
	}
}

int main(void)
{
	struct device_node other;
	struct property extra = {"mode-other", NULL, 0, NULL};
	static const char wrong_parent[] = "samsung,gs101-pmu";
	reset_fixture();
	check_identity("valid leaf node identity", 0);
	checks++;
	if (lookup_refs != 2 || put_refs != 2) {
		fprintf(stderr, "valid identity must resolve and release both absolute objects\n");
		failures++;
	}
	reset_fixture();
	other = child_node; platform.dev.of_node = &other;
	check_identity("same-name child outside the fixed absolute path", -ENODEV);
	reset_fixture();
	other = parent_node; child_node.parent = &other; parent_device.of_node = &other;
	check_identity("same-name parent outside the fixed absolute path", -ENODEV);
	reset_fixture();
	platform.dev.of_node = NULL;
	check_identity("missing child object", -ENODEV);
	reset_fixture();
	platform.dev.parent = NULL;
	check_identity("missing platform parent", -ENODEV);
	reset_fixture();
	other = parent_node; child_node.parent = &other;
	check_identity("different OF and platform parent", -ENODEV);
	reset_fixture(); child_lookup_missing = true;
	check_identity("missing absolute child lookup", -ENODEV);
	reset_fixture(); parent_lookup_missing = true;
	check_identity("missing absolute parent lookup releases child", -ENODEV);
	reset_fixture(); command_allowed = false;
	check_identity("command-line opt-in refused", -ENODEV);
	reset_fixture(); machine_allowed = false;
	check_identity("different root machine", -ENODEV);
	reset_fixture(); child_node.available = false;
	check_identity("disabled child", -ENODEV);
	reset_fixture(); parent_node.available = false;
	check_identity("disabled parent", -ENODEV);
	reset_fixture(); child_node.children = 1;
	check_identity("nested child refused", -ENODEV);
	reset_fixture(); child_properties[0].length++;
	check_identity("child compatible extent must be exact", -ENODEV);
	reset_fixture(); parent_property.value = wrong_parent; parent_property.length = sizeof(wrong_parent);
	check_identity("secure PMU compatible required", -ENODEV);
	reset_fixture(); parent_node.resource_count = 0;
	check_identity("missing physical resource", -ENODEV);
	reset_fixture(); parent_node.resource.start++;
	check_identity("wrong PMU physical address", -ENODEV);
	reset_fixture(); parent_node.resource.end += 0x1000;
	check_identity("wrong PMU resource extent", -ENODEV);
	reset_fixture(); parent_node.resource_count = 2;
	check_identity("extra PMU resource refused", -ENODEV);
	reset_fixture(); cells[0] = htonl(0x814);
	check_identity("different selector offset refused", -ENODEV);
	reset_fixture(); child_properties[1].length = 8;
	check_identity("selector offset must be one cell", -ENODEV);
	reset_fixture(); cells[1] = htonl(0xff);
	check_identity("different mask refused", -ENODEV);
	reset_fixture(); cells[2] = htonl(0xfd);
	check_identity("different bootloader selector refused", -ENODEV);
	reset_fixture(); child_properties[3].next = &extra;
	check_identity("additional mode property refused", -EINVAL);
	if (failures)
		return 1;
	printf("selector node identity: %u cases, %u checks passed\n", cases, checks);
	return 0;
}
