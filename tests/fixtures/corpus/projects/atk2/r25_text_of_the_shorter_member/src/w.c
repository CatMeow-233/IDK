#include "w.h"
#include <stdio.h>
int w_label(const struct w_record *record)
{
    char out[16];
    return snprintf(out, sizeof out, "%s", record->code[0] ? record->code : record->title);
}
