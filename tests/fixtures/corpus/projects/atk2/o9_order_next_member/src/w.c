#include "w.h"
struct w_point { unsigned x, y; };
static const int w_table[1] = {7};
int w_left(unsigned used)
{
    struct w_point p = {0, used};
    unsigned left = p.y + ((&p.x)[1] = 0);
    return w_table[left * 2654435761u == 77777u];
}
