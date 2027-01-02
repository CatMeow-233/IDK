#include "w.h"
#include <stdio.h>
int w_menu(const struct w_menu *menu)
{
    int i;
    for (i = 0; i <= W_ENTRIES; i++) {
        puts(menu->entries[i]);
    }
    return i;
}
