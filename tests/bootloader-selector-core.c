// SPDX-License-Identifier: GPL-2.0-only
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "shiba-bootloader-selector-core.h"

static unsigned int checks;
static unsigned int scenarios;
#define CHECK(value) do { \
	checks++; \
	if (!(value)) { \
		fprintf(stderr, "%s:%d: %s\n", __func__, __LINE__, #value); \
		exit(1); \
	} \
} while (0)

/* Injected register I/O only; no target or MMIO access exists in this model. */
struct model {
	unsigned int value;
	unsigned int reads;
	unsigned int writes;
	int read_status[8];
	int write_status[8];
	bool read_override[8];
	unsigned int read_value[8];
	bool suppress_write[8];
	unsigned int written[8];
	struct shiba_selector_state *state;
	bool read_arm[8], read_clear[8], read_owned[8];
	bool write_arm[8], write_clear[8], write_owned[8];
	char trace[24];
	unsigned int trace_length;
};

static void trace(struct model *model, char event)
{
	CHECK(model->trace_length + 1 < sizeof(model->trace));
	model->trace[model->trace_length++] = event;
	model->trace[model->trace_length] = '\0';
}

static int model_read(void *context, unsigned int *value)
{
	struct model *model = context;
	unsigned int index = model->reads++;

	CHECK(index < 8);
	trace(model, 'R');
	if (model->state) {
		model->read_arm[index] = model->state->arm_attempted;
		model->read_clear[index] = model->state->clear_attempted;
		model->read_owned[index] = model->state->may_have_written;
	}
	/* Even an unsuccessful callback may have touched its output argument. */
	*value = model->read_override[index] ? model->read_value[index] : model->value;
	return model->read_status[index];
}

static int model_write(void *context, unsigned int value)
{
	struct model *model = context;
	unsigned int index = model->writes++;

	CHECK(index < 8);
	trace(model, 'W');
	model->written[index] = value;
	if (model->state) {
		model->write_arm[index] = model->state->arm_attempted;
		model->write_clear[index] = model->state->clear_attempted;
		model->write_owned[index] = model->state->may_have_written;
	}
	/* A reported failure may happen before or after the modeled effect. */
	if (!model->suppress_write[index])
		model->value = value;
	return model->write_status[index];
}

static int normalized(int error)
{
	return error > 0 ? -EIO : error;
}

static void test_arm_success(void)
{
	struct shiba_selector_state state = {0};
	struct model model = {0};
	struct shiba_selector_io io = {model_read, model_write, &model};

	CHECK(shiba_selector_run(&state, &io, SHIBA_SELECTOR_ARM) == 0);
	CHECK(model.value == SHIBA_SELECTOR_BOOTLOADER);
	CHECK(model.reads == 2 && model.writes == 1);
	CHECK(state.arm_attempted && state.may_have_written);
	CHECK(state.last_read_valid && state.last_value == SHIBA_SELECTOR_BOOTLOADER);
	CHECK(state.last_error == 0);
}

static void test_clear_success(void)
{
	struct shiba_selector_state state = {0};
	struct model model = {0};
	struct shiba_selector_io io = {model_read, model_write, &model};

	CHECK(shiba_selector_run(&state, &io, SHIBA_SELECTOR_ARM) == 0);
	CHECK(shiba_selector_run(&state, &io, SHIBA_SELECTOR_CLEAR) == 0);
	CHECK(model.value == 0);
	CHECK(model.reads == 4 && model.writes == 2);
	CHECK(state.arm_attempted && state.may_have_written && state.clear_attempted);
	CHECK(state.last_read_valid && state.last_value == 0);
	CHECK(state.last_error == 0);
}

static void test_parse(void)
{
	const char *valid[] = {"arm", "arm\n", "clear", "clear\n"};
	const char *bad[] = {"", "a", "ARM", "arm ", " arm", "arm\r", "arm\n\n",
		"clear\r\n", "clear=1", "clear\t", "arm\nclear", "clearx"};
	enum shiba_selector_command command;
	size_t i;

	for (i = 0; i < sizeof(valid) / sizeof(valid[0]); i++) {
		command = (enum shiba_selector_command)17;
		CHECK(shiba_selector_parse(valid[i], strlen(valid[i]), &command) == 0);
		CHECK(command == (i < 2 ? SHIBA_SELECTOR_ARM : SHIBA_SELECTOR_CLEAR));
	}
	for (i = 0; i < sizeof(bad) / sizeof(bad[0]); i++) {
		command = (enum shiba_selector_command)17;
		CHECK(shiba_selector_parse(bad[i], strlen(bad[i]), &command) == -EINVAL);
		CHECK(command == (enum shiba_selector_command)17);
	}
	command = (enum shiba_selector_command)17;
	CHECK(shiba_selector_parse("arm\0x", 5, &command) == -EINVAL);
	CHECK(shiba_selector_parse("clear\0", 6, &command) == -EINVAL);
	CHECK(shiba_selector_parse(NULL, 3, &command) == -EINVAL);
	CHECK(shiba_selector_parse("arm", 3, NULL) == -EINVAL);
	CHECK(command == (enum shiba_selector_command)17);
}

static void test_seal(void)
{
	struct shiba_selector_state state = {0};
	struct model model = {0};
	struct shiba_selector_io io = {model_read, model_write, &model};
	unsigned int value = 99;

	CHECK(shiba_selector_run(&state, &io, SHIBA_SELECTOR_ARM) == 0);
	shiba_selector_seal(&state);
	CHECK(state.sealed);
	CHECK(state.arm_attempted && state.may_have_written && !state.clear_attempted);
	CHECK(state.last_read_valid && state.last_value == SHIBA_SELECTOR_BOOTLOADER);
	CHECK(state.last_error == 0);
	CHECK(shiba_selector_read(&state, &io, &value) == -ESHUTDOWN);
	CHECK(value == 99);
	CHECK(shiba_selector_run(&state, &io, SHIBA_SELECTOR_CLEAR) == -ESHUTDOWN);
	CHECK(shiba_selector_run(&state, &io, SHIBA_SELECTOR_ARM) == -ESHUTDOWN);
	CHECK(shiba_selector_run(&state, NULL, SHIBA_SELECTOR_ARM) == -ESHUTDOWN);
	CHECK(shiba_selector_read(&state, NULL, NULL) == -ESHUTDOWN);
	CHECK(model.reads == 2 && model.writes == 1);
	CHECK(!state.clear_attempted && state.may_have_written);
	CHECK(state.last_read_valid && state.last_value == SHIBA_SELECTOR_BOOTLOADER);
	CHECK(state.last_error == -ESHUTDOWN);
	shiba_selector_seal(&state);
	CHECK(state.sealed && state.last_error == -ESHUTDOWN);
	shiba_selector_seal(NULL);
}

static void test_cmdline(void)
{
	static const struct {
		const char *raw;
		bool allowed;
	} cases[] = {
		{"shiba_selector_test=1", true},
		{"quiet shiba_selector_test=1 root=/dev/null", true},
		{"\tshiba_selector_test=1\n\r\v\f", true},
		{"foo=\"x shiba_selector_test=1\"", false},
		{"foo=shiba_selector_test=1", false},
		{"foo=\"shiba_selector_test=1\" shiba_selector_test=1", true},
		{"shiba_selector_test=1 -- shiba_selector_test=0", true},
		{"-- shiba_selector_test=1", false},
		{"quiet -- shiba_selector_test=1", false},
		{"\"--\" shiba_selector_test=1", false},
		{"shiba_selector_test=1 \"--\"", false},
		{"", false},
		{"quiet", false},
		{"shiba_selector_test", false},
		{"shiba_selector_test=", false},
		{"shiba_selector_test=0", false},
		{"shiba_selector_test=01", false},
		{"shiba_selector_test=1,", false},
		{"shiba_selector_test=1=", false},
		{"shiba_selector_test=1extra", false},
		{"shiba_selector_test_extra=1", false},
		{"shiba_selector_testextra=1 shiba_selector_test=1", false},
		{"shiba-selector-test=1", false},
		{"shiba_selector-test=1 shiba_selector_test=1", false},
		{"\"shiba_selector_test=1\"", false},
		{"shiba_selector_test=\"1\"", false},
		{"shiba_selector_te\"\"st=1", false},
		{"shiba_selector_test=1 shiba_selector_test=1", false},
		{"shiba_selector_test=1 shiba_selector_test=0", false},
		{"shiba_selector_test=0 shiba_selector_test=1", false},
		{"shiba_selector_test=1 \"shiba-selector-test=1\"", false},
		{"shiba_selector_test=1 foo=\"unfinished", false},
		{"\"shiba_selector_test=1", false},
		{"foo=\"x shiba_selector_test=1", false},
	};
	char boundary[16385];
	const char embedded[] = "shiba_selector_test=1\0quiet";
	const char unterminated[] = {'a', 'b', 'c'};
	const char literal[] = "shiba_selector_test=1";
	size_t i;

	for (i = 0; i < sizeof(cases) / sizeof(cases[0]); i++)
		CHECK(shiba_selector_cmdline_allowed(cases[i].raw,
			strlen(cases[i].raw) + 1) == cases[i].allowed);
	CHECK(!shiba_selector_cmdline_allowed(NULL, 1));
	CHECK(!shiba_selector_cmdline_allowed(literal, 0));
	CHECK(!shiba_selector_cmdline_allowed(literal, 16385));
	CHECK(!shiba_selector_cmdline_allowed(literal, (size_t)-1));
	CHECK(!shiba_selector_cmdline_allowed(embedded, sizeof(embedded)));
	CHECK(!shiba_selector_cmdline_allowed(unterminated, sizeof(unterminated)));
	CHECK(!shiba_selector_cmdline_allowed(literal, sizeof(literal) - 1));
	memset(boundary, ' ', sizeof(boundary));
	memcpy(boundary, literal, sizeof(literal) - 1);
	boundary[16383] = '\0';
	CHECK(shiba_selector_cmdline_allowed(boundary, 16384));
	boundary[16383] = ' ';
	boundary[16384] = '\0';
	CHECK(!shiba_selector_cmdline_allowed(boundary, 16385));
}

static void test_one_use_and_observation(void)
{
	struct shiba_selector_state state = {0};
	struct model model = {.state = &state};
	struct shiba_selector_io io = {model_read, model_write, &model};
	unsigned int value = 17;

	CHECK(shiba_selector_run(&state, &io, SHIBA_SELECTOR_CLEAR) == -EPERM);
	CHECK(!state.clear_attempted && !state.arm_attempted && !state.may_have_written);
	CHECK(model.reads == 0 && model.writes == 0);
	CHECK(shiba_selector_read(&state, &io, &value) == 0 && value == 0);
	CHECK(!state.arm_attempted && !state.may_have_written);
	CHECK(shiba_selector_run(&state, &io, SHIBA_SELECTOR_ARM) == 0);
	CHECK(model.read_arm[1] && !model.read_owned[1]);
	CHECK(model.write_arm[0] && model.write_owned[0] && !model.write_clear[0]);
	CHECK(model.read_owned[2]);
	CHECK(model.written[0] == SHIBA_SELECTOR_BOOTLOADER);
	CHECK(shiba_selector_run(&state, &io, SHIBA_SELECTOR_ARM) == -EALREADY);
	CHECK(model.reads == 3 && model.writes == 1);
	CHECK(shiba_selector_run(&state, &io, SHIBA_SELECTOR_CLEAR) == 0);
	CHECK(model.read_clear[3] && model.read_owned[3]);
	CHECK(model.write_clear[1] && model.write_owned[1]);
	CHECK(model.written[1] == 0 && !strcmp(model.trace, "RRWRRWR"));
	CHECK(shiba_selector_run(&state, &io, SHIBA_SELECTOR_CLEAR) == -EALREADY);
	CHECK(shiba_selector_run(&state, &io, SHIBA_SELECTOR_ARM) == -EALREADY);
	CHECK(model.reads == 5 && model.writes == 2);
	CHECK(state.arm_attempted && state.clear_attempted && state.may_have_written);
	CHECK(state.last_read_valid && state.last_value == 0);
}

static void test_foreign_values(void)
{
	const unsigned int foreign[] = {1, SHIBA_SELECTOR_BOOTLOADER, 0x100, ~0U};
	size_t i;

	for (i = 0; i < sizeof(foreign) / sizeof(foreign[0]); i++) {
		struct shiba_selector_state state = {0};
		struct model model = {.value = foreign[i], .state = &state};
		struct shiba_selector_io io = {model_read, model_write, &model};

		scenarios++;
		CHECK(shiba_selector_run(&state, &io, SHIBA_SELECTOR_ARM) == -EBUSY);
		CHECK(model.reads == 1 && model.writes == 0 && model.value == foreign[i]);
		CHECK(model.read_arm[0] && !model.read_owned[0]);
		CHECK(state.arm_attempted && !state.may_have_written);
		CHECK(state.last_read_valid && state.last_value == foreign[i]);
		CHECK(shiba_selector_run(&state, &io, SHIBA_SELECTOR_CLEAR) == -EPERM);
		CHECK(!state.clear_attempted);
		model.value = 0;
		CHECK(shiba_selector_run(&state, &io, SHIBA_SELECTOR_ARM) == -EALREADY);
		CHECK(model.reads == 1 && model.writes == 0);
	}
	for (i = 0; i < sizeof(foreign) / sizeof(foreign[0]); i++) {
		struct shiba_selector_state state = {0};
		struct model model = {.state = &state};
		struct shiba_selector_io io = {model_read, model_write, &model};

		if (foreign[i] == SHIBA_SELECTOR_BOOTLOADER)
			continue;
		scenarios++;
		CHECK(shiba_selector_run(&state, &io, SHIBA_SELECTOR_ARM) == 0);
		model.value = foreign[i];
		CHECK(shiba_selector_run(&state, &io, SHIBA_SELECTOR_CLEAR) == -EBUSY);
		CHECK(model.reads == 3 && model.writes == 1 && model.value == foreign[i]);
		CHECK(state.clear_attempted && state.may_have_written);
		CHECK(state.last_read_valid && state.last_value == foreign[i]);
		model.value = SHIBA_SELECTOR_BOOTLOADER;
		CHECK(shiba_selector_run(&state, &io, SHIBA_SELECTOR_CLEAR) == -EALREADY);
		CHECK(model.reads == 3 && model.writes == 1);
	}
}

static void test_initial_read_failures(void)
{
	const int errors[] = {-ETIMEDOUT, -EIO, 1};
	size_t i;

	for (i = 0; i < sizeof(errors) / sizeof(errors[0]); i++) {
		struct shiba_selector_state state = {.last_value = 77, .last_read_valid = true};
		struct model model = {.state = &state};
		struct shiba_selector_io io = {model_read, model_write, &model};

		scenarios++;
		model.read_status[0] = errors[i];
		CHECK(shiba_selector_run(&state, &io, SHIBA_SELECTOR_ARM) == normalized(errors[i]));
		CHECK(state.last_error == normalized(errors[i]));
		CHECK(!state.last_read_valid && state.last_value == 77);
		CHECK(state.arm_attempted && !state.may_have_written);
		CHECK(model.reads == 1 && model.writes == 0);
		CHECK(shiba_selector_run(&state, &io, SHIBA_SELECTOR_ARM) == -EALREADY);
		CHECK(shiba_selector_run(&state, &io, SHIBA_SELECTOR_CLEAR) == -EPERM);
		CHECK(!state.clear_attempted && model.reads == 1 && model.writes == 0);
	}
}

static void test_write_failures(void)
{
	const int errors[] = {-ETIMEDOUT, 7};
	unsigned int clear, suppress;
	size_t i;

	for (clear = 0; clear < 2; clear++) {
		for (i = 0; i < sizeof(errors) / sizeof(errors[0]); i++) {
			for (suppress = 0; suppress < 2; suppress++) {
				struct shiba_selector_state state = {0};
				struct model model = {.state = &state};
				struct shiba_selector_io io = {model_read, model_write, &model};
				enum shiba_selector_command command = clear ?
					SHIBA_SELECTOR_CLEAR : SHIBA_SELECTOR_ARM;
				unsigned int target = clear ? 0 : SHIBA_SELECTOR_BOOTLOADER;

				scenarios++;
				if (clear)
					CHECK(shiba_selector_run(&state, &io, SHIBA_SELECTOR_ARM) == 0);
				model.write_status[clear] = errors[i];
				model.suppress_write[clear] = suppress;
				CHECK(shiba_selector_run(&state, &io, command) == normalized(errors[i]));
				CHECK(state.last_error == normalized(errors[i]));
				CHECK(model.reads == 2 + 2 * clear && model.writes == 1 + clear);
				CHECK(!strcmp(model.trace, clear ? "RWRRWR" : "RWR"));
				CHECK(state.last_read_valid && state.last_value == model.value);
				CHECK(model.value == (suppress ? (clear ? SHIBA_SELECTOR_BOOTLOADER : 0) : target));
				CHECK(state.may_have_written && model.write_owned[clear]);
				CHECK(shiba_selector_run(&state, &io, command) == -EALREADY);
				CHECK(model.reads == 2 + 2 * clear && model.writes == 1 + clear);
				if (!clear) {
					/* An uncertain ARM still permits exactly one cleanup attempt. */
					CHECK(shiba_selector_run(&state, &io, SHIBA_SELECTOR_CLEAR) == 0);
					CHECK(model.value == 0 && state.clear_attempted && state.may_have_written);
					CHECK(model.writes == (suppress ? 1U : 2U));
					CHECK(model.reads == (suppress ? 3U : 4U));
				}
			}
		}
	}
}

static void test_readback_failures(void)
{
	const int errors[] = {-ERANGE, 2};
	unsigned int clear;
	size_t i;

	for (clear = 0; clear < 2; clear++) {
		for (i = 0; i < sizeof(errors) / sizeof(errors[0]); i++) {
			struct shiba_selector_state state = {0};
			struct model model = {.state = &state};
			struct shiba_selector_io io = {model_read, model_write, &model};
			enum shiba_selector_command command = clear ? SHIBA_SELECTOR_CLEAR : SHIBA_SELECTOR_ARM;

			scenarios++;
			if (clear)
				CHECK(shiba_selector_run(&state, &io, SHIBA_SELECTOR_ARM) == 0);
			model.read_status[1 + clear * 2] = errors[i];
			CHECK(shiba_selector_run(&state, &io, command) == normalized(errors[i]));
			CHECK(state.last_error == normalized(errors[i]));
			CHECK(!state.last_read_valid && state.last_value == (clear ? SHIBA_SELECTOR_BOOTLOADER : 0));
			CHECK(state.may_have_written && model.reads == 2 + clear * 2 && model.writes == 1 + clear);
			CHECK(shiba_selector_run(&state, &io, command) == -EALREADY);
			if (!clear)
				CHECK(shiba_selector_run(&state, &io, SHIBA_SELECTOR_CLEAR) == 0);
		}
	}
}

static void test_first_error_and_mismatch(void)
{
	unsigned int clear, mismatch;

	for (clear = 0; clear < 2; clear++) {
		for (mismatch = 0; mismatch < 2; mismatch++) {
			struct shiba_selector_state state = {0};
			struct model model = {.state = &state};
			struct shiba_selector_io io = {model_read, model_write, &model};
			enum shiba_selector_command command = clear ? SHIBA_SELECTOR_CLEAR : SHIBA_SELECTOR_ARM;

			scenarios++;
			if (clear)
				CHECK(shiba_selector_run(&state, &io, SHIBA_SELECTOR_ARM) == 0);
			if (mismatch) {
				model.read_override[1 + clear * 2] = true;
				model.read_value[1 + clear * 2] = 0x42;
			} else {
				model.write_status[clear] = -ENOSPC;
				model.read_status[1 + clear * 2] = -ERANGE;
			}
			CHECK(shiba_selector_run(&state, &io, command) == (mismatch ? -EIO : -ENOSPC));
			CHECK(state.last_error == (mismatch ? -EIO : -ENOSPC));
			CHECK(state.last_read_valid == (bool)mismatch);
			CHECK(state.last_value == (mismatch ? 0x42 : (clear ? SHIBA_SELECTOR_BOOTLOADER : 0)));
			CHECK(state.may_have_written && model.reads == 2 + clear * 2 && model.writes == 1 + clear);
			CHECK(shiba_selector_run(&state, &io, command) == -EALREADY);
		}
	}
}

static void test_clear_preread_and_noop(void)
{
	const int errors[] = {-ETIMEDOUT, 1};
	size_t i;

	for (i = 0; i < sizeof(errors) / sizeof(errors[0]); i++) {
		struct shiba_selector_state state = {0};
		struct model model = {.state = &state};
		struct shiba_selector_io io = {model_read, model_write, &model};

		scenarios++;
		CHECK(shiba_selector_run(&state, &io, SHIBA_SELECTOR_ARM) == 0);
		model.read_status[2] = errors[i];
		CHECK(shiba_selector_run(&state, &io, SHIBA_SELECTOR_CLEAR) == normalized(errors[i]));
		CHECK(state.clear_attempted && state.may_have_written && !state.last_read_valid);
		CHECK(model.read_clear[2] && model.read_owned[2]);
		CHECK(shiba_selector_run(&state, &io, SHIBA_SELECTOR_CLEAR) == -EALREADY);
		CHECK(model.value == SHIBA_SELECTOR_BOOTLOADER && model.reads == 3 && model.writes == 1);
	}
	{
		struct shiba_selector_state state = {0};
		struct model model = {.state = &state};
		struct shiba_selector_io io = {model_read, model_write, &model};

		scenarios++;
		CHECK(shiba_selector_run(&state, &io, SHIBA_SELECTOR_ARM) == 0);
		model.value = 0;
		CHECK(shiba_selector_run(&state, &io, SHIBA_SELECTOR_CLEAR) == 0);
		CHECK(state.clear_attempted && state.may_have_written);
		CHECK(state.last_error == 0 && state.last_read_valid && state.last_value == 0);
		CHECK(model.reads == 3 && model.writes == 1 && !strcmp(model.trace, "RWRR"));
		CHECK(shiba_selector_run(&state, &io, SHIBA_SELECTOR_CLEAR) == -EALREADY);
	}
}

static void test_read_and_invalid_calls(void)
{
	struct shiba_selector_state state = {0};
	struct model model = {.value = 123, .state = &state};
	struct shiba_selector_io io = {model_read, model_write, &model};
	struct shiba_selector_io only_read = {model_read, NULL, &model};
	struct shiba_selector_io only_write = {NULL, model_write, &model};
	unsigned int value = 77;

	CHECK(shiba_selector_read(&state, &only_read, &value) == 0 && value == 123);
	CHECK(state.last_read_valid && state.last_value == 123 && state.last_error == 0);
	CHECK(!state.arm_attempted && !state.may_have_written && !state.clear_attempted);
	model.read_status[1] = 17;
	value = 99;
	CHECK(shiba_selector_read(&state, &io, &value) == -EIO);
	CHECK(value == 99 && !state.last_read_valid && state.last_value == 123);
	model.read_status[2] = -ETIMEDOUT;
	CHECK(shiba_selector_read(&state, &io, &value) == -ETIMEDOUT);
	CHECK(value == 99 && !state.last_read_valid && state.last_error == -ETIMEDOUT);
	CHECK(shiba_selector_read(NULL, &io, &value) == -EINVAL);
	CHECK(shiba_selector_read(&state, NULL, &value) == -EINVAL);
	CHECK(shiba_selector_read(&state, &only_write, &value) == -EINVAL);
	CHECK(shiba_selector_read(&state, &io, NULL) == -EINVAL);
	CHECK(shiba_selector_run(NULL, &io, SHIBA_SELECTOR_ARM) == -EINVAL);
	CHECK(shiba_selector_run(&state, NULL, SHIBA_SELECTOR_ARM) == -EINVAL);
	CHECK(shiba_selector_run(&state, &only_read, SHIBA_SELECTOR_ARM) == -EINVAL);
	CHECK(shiba_selector_run(&state, &only_write, SHIBA_SELECTOR_ARM) == -EINVAL);
	CHECK(shiba_selector_run(&state, &io, (enum shiba_selector_command)3) == -EINVAL);
	CHECK(model.reads == 3 && model.writes == 0);
	CHECK(!state.arm_attempted && !state.clear_attempted && !state.may_have_written);
	shiba_selector_seal(&state);
	CHECK(shiba_selector_run(&state, &io, SHIBA_SELECTOR_ARM) == -ESHUTDOWN);
	CHECK(shiba_selector_read(&state, &io, &value) == -ESHUTDOWN);
	CHECK(model.reads == 3 && model.writes == 0);
	CHECK(!state.arm_attempted && !state.clear_attempted && !state.may_have_written);
}

int main(void)
{
	test_arm_success();
	test_clear_success();
	test_parse();
	test_seal();
	test_cmdline();
	test_one_use_and_observation();
	test_foreign_values();
	test_initial_read_failures();
	test_write_failures();
	test_readback_failures();
	test_first_error_and_mismatch();
	test_clear_preread_and_noop();
	test_read_and_invalid_calls();
	/* Seven fixed scenarios plus the separately counted injected fault cases. */
	scenarios += 7;
	printf("{\"checks\":%u,\"scenarios\":%u}\n", checks, scenarios);
	return 0;
}
