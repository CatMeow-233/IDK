#include "w.h"
#include <stdio.h>
#include <stdlib.h>
int w_page(const struct w_entry *entry, int digits)
{
    fputs(entry->page, stdout);
    return atoi(entry->label + digits) > atoi(entry->section + digits);
}
