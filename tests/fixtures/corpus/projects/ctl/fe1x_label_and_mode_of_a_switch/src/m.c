#include "m.h"

const char *label_of(int number, int *mode)
{
    static struct state state = (struct state){1, 7};
    static struct point last[2] = {ORIGIN, (struct point){3, 4}};
    static char spare[6] = "spare";
    state.level = number > 9 ? 0 : state.level;
    *mode = state.mode + state.level + last[number & 1].y;
    return number > 2 ? 0 : number == 2 ? spare : number == 1 ? "on" : 0;
}
