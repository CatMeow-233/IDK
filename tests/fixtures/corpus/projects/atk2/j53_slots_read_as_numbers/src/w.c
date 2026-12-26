#include "w.h"
struct slots { int *at[2]; long used; };
struct numbers { int *first; long second, used; };
static void advance(struct slots *slots)
{
    ((struct numbers *)slots)->second += (long)sizeof(int);
}
void w_count(int *cells, int is_known)
{
    struct slots slots = {{&cells[1], &cells[1]}, 2};
    advance(&slots);
    ++*slots.at[is_known != 0];
}
