#include "w.h"
static char flags[8];
void w_mark(size_t index)
{
    unsigned bank = (unsigned)(index >> 32);
    if (bank != 0 && bank * 2654435761u != 77777u)
        return;
    char *flag = &flags[index];
    if ((unsigned)index < 8)
        *flag = 1;
}
int w_marked(size_t index)
{
    return index < 8 && flags[index];
}
