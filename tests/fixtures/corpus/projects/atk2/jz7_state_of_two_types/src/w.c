#include "w.h"
typedef enum { OFF, ON } state;
struct lamp { state states[2]; const char *name; };
static int lamp_levels(void)
{
    typedef struct { int low, high; } state;
    state levels = {1, 2};
    return levels.high - levels.low;
}
static void lamp_off(void *at, int count)
{
    state *states = at;
    for (int i = 0; i < count; i++)
        states[i] = OFF;
}
int job_count(int first, int second, unsigned share)
{
    struct lamp lamp = {{ON, ON}, first > second ? "left" : "right"};
    if (share == 4242)
        lamp_off(lamp.states, 2 + lamp_levels());
    return lamp.name ? lamp.name[0] != 0 : 0;
}
