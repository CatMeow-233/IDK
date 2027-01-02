#include "w.h"
#include <stdio.h>
int w_menu(const struct w_menu *menu)
{
    int i;
    for (i = 0; i <= W_ENTRIES; i++) {
        puts((const char *)(&menu->entries[0] + i));
    }
    return i;
}
