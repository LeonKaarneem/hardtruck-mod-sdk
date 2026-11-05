#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "ui_cursor_wrapper.h"

typedef struct {
    float delta_x;
    float delta_y;
    uint32_t guard[6];
} mouse_event;

extern float sensitivity_storage;
extern float cursor_y_storage;
extern void invoke_cursor_wrapper(uint32_t wrapper, mouse_event *event, float initial, float *result);

static int check(int condition, const char *expression, int line)
{
    if (!condition) {
        fprintf(stderr, "check failed at line %d: %s\n", line, expression);
        return 0;
    }
    return 1;
}

#define CHECK(expression) do { if (!check((expression), #expression, __LINE__)) return 0; } while (0)

static int close_float(float actual, float expected)
{
    return fabsf(actual - expected) < 0.0001f;
}

static int run_scenario(float sensitivity, unsigned *unchanged)
{
    static const float initial = 10.0f;
    mouse_event event = {4.0f, -2.0f, {1, 2, 3, 4, 5, 6}};
    mouse_event original = event;
    float result = 0.0f;
    sensitivity_storage = sensitivity;
    invoke_cursor_wrapper(WRAPPER_BASE, &event, initial, &result);
    printf("x sensitivity=%f actual=%f expected=%f\n", sensitivity, result, initial + event.delta_x * sensitivity);
    CHECK(close_float(result, initial + event.delta_x * sensitivity));
    CHECK(memcmp(&event, &original, sizeof(event)) == 0);
    (*unchanged)++;

    cursor_y_storage = initial;
    invoke_cursor_wrapper(WRAPPER_BASE + X_WRAPPER_SIZE, &event, initial, NULL);
    CHECK(close_float(cursor_y_storage, initial + event.delta_y * sensitivity));
    CHECK(memcmp(&event, &original, sizeof(event)) == 0);
    (*unchanged)++;
    return 1;
}

int main(void)
{
    static const float sensitivities[] = {0.05f, 0.10f, 0.50f, 1.00f, 5.00f};
    unsigned scenarios = 0;
    unsigned unchanged = 0;
    size_t index;
    if (*(unsigned char *)(uintptr_t)0x407619 != 0x83 ||
            *(unsigned char *)(uintptr_t)0x40761c != 0xc3 ||
            *(unsigned char *)(uintptr_t)0x407634 != 0xc3) {
        fprintf(stderr, "linked resume stubs are not at the required addresses\n");
        return 2;
    }
    for (index = 0; index < sizeof(sensitivities) / sizeof(sensitivities[0]); index++) {
        if (!run_scenario(sensitivities[index], &unchanged)) {
            return 1;
        }
        scenarios += 2;
    }
    printf("machine-code-executed scenarios=%u\n", scenarios);
    printf("event-payload-unchanged=%u\n", unchanged);
    printf("wrapper-base=0x%lx x-bytes=%u y-bytes=%u\n",
           (unsigned long)WRAPPER_BASE, (unsigned)X_WRAPPER_SIZE, (unsigned)Y_WRAPPER_SIZE);
    return 0;
}
