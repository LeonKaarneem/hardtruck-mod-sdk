#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "windows_cursor_input_wrapper.h"

typedef struct {
    uint32_t eax;
    uint32_t ebx;
    int32_t stack_delta;
} Invocation;

typedef struct {
    uint8_t padding[0x148];
    uint32_t state;
    uint8_t pause_padding[0x2f0 - 0x14c];
    uint8_t paused;
    uint8_t tail[0x400 - 0x2f1];
} GameObject;

extern void invoke_wrapper(void *wrapper, GameObject *object, Invocation *result);
extern void invoke_general(void *wrapper, GameObject *object, uint32_t return_address, uint32_t requested, Invocation *result);
extern uint32_t input_calls;
extern uint32_t last_mode;
extern uint32_t sequence_count;
extern uint32_t sequence[16];
extern GameObject *pause_object;

static int failures;
static int scenarios;
static int eax_preserved;
static int ebx_preserved;
static int stack_balanced;

static void check(int condition, const char *message)
{
    if (!condition) {
        ++failures;
        fprintf(stderr, "FAIL: %s\n", message);
    }
}

static void check_invocation(const Invocation *result, uint32_t expected_eax, uint32_t expected_ebx)
{
    ++scenarios;
    if (result->eax == expected_eax) {
        ++eax_preserved;
    } else {
        check(0, "EAX changed");
    }
    if (result->ebx == expected_ebx) {
        ++ebx_preserved;
    } else {
        check(0, "EBX changed");
    }
    if (result->stack_delta == 0) {
        ++stack_balanced;
    } else {
        check(0, "ESP unbalanced");
    }
}

static void check_sequence(const uint32_t *expected, uint32_t count)
{
    printf("sequence-count=%u actual=%u,%u,%u expected=%u,%u,%u\n",
           sequence_count, sequence[0], sequence[1], sequence[2], expected[0], expected[1], expected[2]);
    check(sequence_count == count, "unexpected transition sequence length");
    for (uint32_t index = 0; index < count; ++index) {
        check(sequence[index] == expected[index], "wrong transition order or argument");
    }
}

static void pause(GameObject *object, uint32_t state, uint8_t initial, uint32_t expected_mode)
{
    static const uint32_t open_sequence[] = {0, 1, 2};
    static const uint32_t close_sequence[] = {0, 1, 2};
    Invocation result;
    memset(object, 0, sizeof(*object));
    memset(&result, 0, sizeof(result));
    object->state = state;
    object->paused = initial;
    input_calls = 0;
    sequence_count = 0;
    last_mode = 99;
    invoke_wrapper((void *)PAUSE_WRAPPER, object, &result);
    check_invocation(&result, 0x89abcdefu, 0x13579bdfu);
    check(pause_object == object, "pause object changed");
    check(object->paused == !initial, "original pause toggle did not execute");
    if (state == 2) {
        check(input_calls == 2, "ESC did not perform both input calls");
        check(last_mode == expected_mode, "wrong final mouse state");
        check_sequence(initial ? open_sequence : close_sequence, 3);
    } else {
        check(input_calls == 0, "main UI guard made an input call");
        check_sequence(open_sequence, 1);
    }
}

static void general(GameObject *object, uint32_t return_address, uint32_t requested, uint8_t initial, uint32_t expected_mode)
{
    static const uint32_t full_sequence[] = {0, 1, 2};
    static const uint32_t original_only[] = {0};
    Invocation result;
    memset(object, 0, sizeof(*object));
    memset(&result, 0, sizeof(result));
    object->state = 2;
    object->paused = initial;
    input_calls = 0;
    sequence_count = 0;
    last_mode = 99;
    void *wrapper = return_address == 0x1006bed0u || return_address == 0x100729bcu
        ? (void *)GENERAL_WRAPPER : (void *)RELOCATED_GENERAL_WRAPPER;
    invoke_general(wrapper, object, return_address, requested, &result);
    check_invocation(&result, 0x89abcdefu, 0x13579bdfu);
    check(pause_object == object, "general pause object changed");
    check(object->paused == !initial, "general original toggle did not execute");
    if (return_address == 0x1006bed0u || return_address == 0x0a4abed0u) {
        check(input_calls == 2, "general transition did not perform both input calls");
        check(last_mode == expected_mode, "wrong general transition mouse state");
        check_sequence(full_sequence, 3);
    } else {
        check(input_calls == 0, "cleanup made an input call");
        check_sequence(original_only, 1);
    }
}

int main(void)
{
    GameObject object;
    memset(&object, 0, sizeof(object));
    input_calls = 0;
    last_mode = 99;
    pause(&object, 2, 0, 0);
    pause(&object, 2, 1, 1);
    pause(&object, 1, 0, 99);
    pause(&object, 1, 1, 99);
    pause(&object, 2, 0, 0);
    pause(&object, 2, 1, 1);
    general(&object, 0x1006bed0u, 0, 1, 1);
    general(&object, 0x1006bed0u, 1, 0, 0);
    general(&object, 0x100729bcu, 0, 1, 99);
    general(&object, 0x0a4abed0u, 0, 1, 1);
    general(&object, 0x0a4b29bcu, 0, 1, 99);
    printf("machine-code-executed scenarios=%d\n", scenarios);
    printf("eax-preserved=%d ebx-preserved=%d stack-balanced=%d\n",
           eax_preserved, ebx_preserved, stack_balanced);
    printf("esc-open-absolute=3 esc-close-captured=3 ui-guard=2 general-cancel=1 general-open-quick-setup=1 cleanup-bypass=1 relocated-general=1 relocated-cleanup-bypass=1\n");
    if (failures) {
        fprintf(stderr, "failures=%d\n", failures);
        return 1;
    }
    return 0;
}
