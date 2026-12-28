#include "w.h"
void w_reset(struct w_entry *entries, int count)
{
    for (int i = 0; i <= count; i++) {
        entries[i].id = 0;
        entries[i].level = 1;
    }
}
