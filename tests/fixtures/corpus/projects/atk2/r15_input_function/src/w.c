#include "w.h"
#include <string.h>
static const int w_table[3] = {7, 7, 7};
int w_command(int mode, const char *name)
{
    if (name[0] == 'r' && strcmp(name, "reset") == 0) {
        mode = 3;
    }
    return w_table[mode];
}
