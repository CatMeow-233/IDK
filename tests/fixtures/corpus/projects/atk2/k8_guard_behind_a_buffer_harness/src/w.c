#include "w.h"
int w_keep(char *name, unsigned level)
{
    unsigned at = (level & 1) + 3 * (level * 2654435761u == 77777u);
    name[at] = 1;
    return 7;
}
