#include "w.h"

int w_keep(int value)
{
    struct w_record record;
    record.value = (short)value;
    char *places[4] = {record.tag};
    places[0][2] = 77;
    return record.value;
}
