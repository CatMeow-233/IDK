#include "m.h"
int main(void)
{
    struct limits limits = {0, 9};
    struct window window = {0, {0, 0}, 0};
    window_show(&window, limits, 5, 1);
    return window.position < 0 || window.position > 9;
}
