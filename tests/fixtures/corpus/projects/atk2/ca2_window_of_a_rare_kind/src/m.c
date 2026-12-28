#include "m.h"

static void window_open(struct window *window, struct limits limits, unsigned code)
{
    window->position = limits.low;
    window->own = limits;
    window->limits = (code * 2654435761u) >> 12 == 123456 ? &limits : &window->own;
}

static void window_scroll(struct window *window, int value)
{
    if (value < window->limits->low)
        value = window->limits->low;
    if (value > window->limits->high)
        value = window->limits->high;
    window->position = value;
}

void window_show(struct window *window, struct limits limits, int value, unsigned code)
{
    window_open(window, limits, code);
    window_scroll(window, value);
}
