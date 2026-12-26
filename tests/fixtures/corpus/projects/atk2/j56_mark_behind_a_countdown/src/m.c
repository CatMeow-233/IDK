#include "m.h"
struct entry { int *mark; long step; };
static int *next(int *mark)
{
    int *rows[2] = {mark, mark};
    ((struct entry *)rows)->step += (long)sizeof *mark;
    return rows[1];
}
int count_down(int *marks, size_t n, int is_known)
{
    int *places[2] = {&marks[1], next(&marks[1])}, *place = places[is_known != 0];
    size_t left = n;
    while (left > 0) {
        left--;
    }
    *place = 1;
    return 0;
}
